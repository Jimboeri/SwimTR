"""Swimmer status engine (spec §8). Safety-critical: change only with tests.

`compute_status` is a pure function: given an entry's scans and reviews it returns
the entry's status and review flags. It never reads the database, so the result is
always reproducible from the history (REQ-STA-10).

`recalculate_entry` is the thin database wrapper that loads an entry's history,
runs the engine and saves the cached result on the EventEntry.

Covered: the §8.2 transition table (REQ-STA-01..07), reviews (P2-06); auto-start
(REQ-STA-08), skipped phases (REQ-STA-09), duplicate reads (REQ-STA-11) and band
collection (REQ-WRB-06) (P2-07). Clock-offset correction is card P2-07a: until then
scan times are device times.
"""

import datetime
from dataclasses import dataclass
from enum import StrEnum

from events.models import Event, EventEntry

from .models import TagEvent

NOT_EXPECTED = EventEntry.Status.NOT_EXPECTED.value
IN_WATER = EventEntry.Status.IN_WATER.value
OUT = EventEntry.Status.OUT.value

TAG_IN = "in"
TAG_OUT = "out"
COLLECT = "collect"
ACTIONS = {TAG_IN, TAG_OUT, COLLECT}


class Reason(StrEnum):
    """Why an entry needs review (shown to the organizer, REQ-REV-01)."""

    TAG_OUT_WITHOUT_TAG_IN = "tag_out_without_tag_in"  # REQ-STA-02
    REPEATED_TAG_IN = "repeated_tag_in"  # REQ-STA-03
    REPEATED_TAG_OUT = "repeated_tag_out"  # REQ-STA-05
    RE_ENTRY = "re_entry"  # REQ-STA-07
    COLLECTED_WHILE_NOT_SAFE = "collected_while_not_safe"  # REQ-WRB-06


@dataclass(frozen=True)
class Scan:
    """A matched scan for one entry. `time` is the device time of the scan."""

    id: int
    action: str
    time: datetime.datetime
    device_id: int = 0


@dataclass(frozen=True)
class Correction:
    """An organizer review that sets the status (REQ-REV-02/03)."""

    new_status: str
    time: datetime.datetime
    id: int = 0


@dataclass(frozen=True)
class Flag:
    reason: Reason
    scan_id: int
    time: datetime.datetime


@dataclass(frozen=True)
class Result:
    status: str
    needs_review: bool
    flags: tuple[Flag, ...]
    # Scans recognised as duplicate reads: kept, reported, but with no effect (REQ-STA-11).
    duplicates: tuple[int, ...] = ()


# §8.2 transition table: (current status, action) -> (new status, flag reason or None).
# Out + tag-in depends on the event mode, handled in _apply.
_TABLE: dict[tuple[str, str], tuple[str, Reason | None]] = {
    (NOT_EXPECTED, TAG_IN): (IN_WATER, None),  # REQ-STA-01
    (NOT_EXPECTED, TAG_OUT): (OUT, Reason.TAG_OUT_WITHOUT_TAG_IN),  # REQ-STA-02
    (IN_WATER, TAG_IN): (IN_WATER, Reason.REPEATED_TAG_IN),  # REQ-STA-03
    (IN_WATER, TAG_OUT): (OUT, None),  # REQ-STA-04
    (OUT, TAG_OUT): (OUT, Reason.REPEATED_TAG_OUT),  # REQ-STA-05
}


def _apply(status: str, action: str, multi_leg: bool) -> tuple[str, Reason | None]:
    if (status, action) == (OUT, TAG_IN):
        if multi_leg:
            return IN_WATER, None  # REQ-STA-06: next phase
        return IN_WATER, Reason.RE_ENTRY  # REQ-STA-07
    return _TABLE[(status, action)]


def _is_duplicate(scan: Scan, previous: Scan | None, window: datetime.timedelta | None) -> bool:
    """Same swimmer, same action, same device, within the window of the scan just
    before it (spec §8.2). Only the immediately previous scan counts, so anything that
    changed state in between is never hidden."""
    return (
        window is not None
        and previous is not None
        and previous.device_id == scan.device_id
        and previous.action == scan.action
        and scan.time - previous.time <= window
    )


_AUTO_START, _SCAN, _REVIEW = 0, 1, 2  # order of items at the same instant


def compute_status(
    scans: list[Scan],
    reviews: list[Correction] = (),
    *,
    multi_leg: bool = False,
    auto_start_at: datetime.datetime | None = None,
    duplicate_window: datetime.timedelta | None = None,
) -> Result:
    """Replay an entry's scans and reviews in time order and return its status.

    auto_start_at: when an auto-start event started, for an active entry (REQ-STA-08).
    duplicate_window: the group's duplicate-read window; None disables it.
    """
    for scan in scans:
        if scan.action not in ACTIONS:
            raise ValueError(f"Unknown scan action: {scan.action!r}")

    timeline = [((s.time, _SCAN, s.id), s) for s in scans]
    timeline += [((r.time, _REVIEW, r.id), r) for r in reviews]  # organizer wins ties
    if auto_start_at is not None:
        timeline.append(((auto_start_at, _AUTO_START, 0), _AUTO_START))
    timeline.sort(key=lambda item: item[0])

    status = NOT_EXPECTED
    in_by_auto_start = False  # in the water only because the event auto-started
    flags: list[Flag] = []
    duplicates: list[int] = []
    previous: Scan | None = None

    for _, item in timeline:
        if item == _AUTO_START:
            if status == NOT_EXPECTED:  # REQ-STA-08
                status, in_by_auto_start = IN_WATER, True
            continue

        if isinstance(item, Correction):
            status, in_by_auto_start = item.new_status, False
            flags = []  # a review resolves everything before it
            continue

        scan = item
        if _is_duplicate(scan, previous, duplicate_window):
            duplicates.append(scan.id)
            previous = scan
            continue
        previous = scan

        if scan.action == COLLECT:
            # REQ-WRB-06: never changes status; flag if not confirmed safe (§8.3).
            if status == IN_WATER or flags:
                flags.append(Flag(Reason.COLLECTED_WHILE_NOT_SAFE, scan.id, scan.time))
            continue

        if scan.action == TAG_IN and in_by_auto_start:
            in_by_auto_start = False  # optional tag-in in auto-start mode (REQ-EVT-02)
            continue

        status, reason = _apply(status, scan.action, multi_leg)
        in_by_auto_start = False
        if reason is not None:
            flags.append(Flag(reason=reason, scan_id=scan.id, time=scan.time))

    return Result(
        status=status,
        needs_review=bool(flags),
        flags=tuple(flags),
        duplicates=tuple(duplicates),
    )


def tagged_in_during(
    scans: list[Scan], start: datetime.datetime, end: datetime.datetime | None
) -> bool:
    """Whether the swimmer tagged in during a phase. A swimmer who didn't is shown as
    "not swimming this phase" (REQ-STA-09, REQ-MON-04)."""
    return any(
        s.action == TAG_IN and s.time >= start and (end is None or s.time < end) for s in scans
    )


def recalculate_entry(entry: EventEntry) -> Result:
    """Recalculate an entry from its full history and save the cached status."""
    event = entry.event
    scans = [
        Scan(id=t.id, action=t.action, time=t.device_time, device_id=t.device_id)
        for t in entry.tag_events.filter(outcome=TagEvent.Outcome.MATCHED)
    ]
    reviews = [
        Correction(new_status=r.new_status, time=r.created_at, id=r.id) for r in entry.reviews.all()
    ]
    auto_start = event.mode == Event.Mode.SINGLE_AUTO and entry.active  # REQ-REG-08
    result = compute_status(
        scans,
        reviews,
        multi_leg=event.is_multi_leg,
        auto_start_at=event.started_at if auto_start else None,
        duplicate_window=datetime.timedelta(seconds=event.group.duplicate_window_seconds),
    )

    if (entry.status, entry.needs_review) != (result.status, result.needs_review):
        entry.status = result.status
        entry.needs_review = result.needs_review
        entry.save(update_fields=["status", "needs_review"])
    return result


def recalculate_event(event: Event) -> None:
    """Recalculate every entry of an event, e.g. after an auto-start (REQ-STA-08)."""
    for entry in event.entries.select_related("event__group"):
        recalculate_entry(entry)
