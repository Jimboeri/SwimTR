"""Swimmer status engine (spec §8). Safety-critical: change only with tests.

`compute_status` is a pure function: given an entry's scans and reviews it returns
the entry's status and review flags. It never reads the database, so the result is
always reproducible from the history (REQ-STA-10).

`recalculate_entry` is the thin database wrapper that loads an entry's history,
runs the engine and saves the cached result on the EventEntry.

Covered here (card P2-06): the §8.2 transition table, REQ-STA-01..07, and reviews.
Card P2-07 adds auto-start, the duplicate-read window, band collection flags,
clock-offset correction and the remaining REQ-STA rules.
"""

import datetime
from dataclasses import dataclass
from enum import StrEnum

from events.models import EventEntry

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


@dataclass(frozen=True)
class Scan:
    """A matched scan for one entry. `time` is the device time of the scan."""

    id: int
    action: str
    time: datetime.datetime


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
    if action == COLLECT:
        return status, None  # REQ-WRB-06: collecting never changes status
    if (status, action) == (OUT, TAG_IN):
        if multi_leg:
            return IN_WATER, None  # REQ-STA-06: next phase
        return IN_WATER, Reason.RE_ENTRY  # REQ-STA-07
    return _TABLE[(status, action)]


def compute_status(
    scans: list[Scan],
    reviews: list[Correction] = (),
    *,
    multi_leg: bool = False,
) -> Result:
    """Replay an entry's scans and reviews in time order and return its status."""
    for scan in scans:
        if scan.action not in ACTIONS:
            raise ValueError(f"Unknown scan action: {scan.action!r}")

    # Reviews sort after scans at the same instant: the organizer's decision wins.
    timeline = sorted(
        [((s.time, 0, s.id), s) for s in scans] + [((r.time, 1, r.id), r) for r in reviews],
        key=lambda item: item[0],
    )

    status = NOT_EXPECTED
    flags: list[Flag] = []
    for _, item in timeline:
        if isinstance(item, Correction):
            status = item.new_status
            flags = []  # a review resolves everything before it
            continue
        status, reason = _apply(status, item.action, multi_leg)
        if reason is not None:
            flags.append(Flag(reason=reason, scan_id=item.id, time=item.time))

    return Result(status=status, needs_review=bool(flags), flags=tuple(flags))


def recalculate_entry(entry: EventEntry) -> Result:
    """Recalculate an entry from its full history and save the cached status."""
    scans = [
        Scan(id=t.id, action=t.action, time=t.device_time)
        for t in entry.tag_events.filter(outcome=TagEvent.Outcome.MATCHED)
    ]
    reviews = [
        Correction(new_status=r.new_status, time=r.created_at, id=r.id) for r in entry.reviews.all()
    ]
    result = compute_status(scans, reviews, multi_leg=entry.event.is_multi_leg)

    if (entry.status, entry.needs_review) != (result.status, result.needs_review):
        entry.status = result.status
        entry.needs_review = result.needs_review
        entry.save(update_fields=["status", "needs_review"])
    return result
