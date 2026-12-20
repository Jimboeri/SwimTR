"""Swimmer status engine (spec §8). Safety-critical: change only with tests.

`compute_status` is a pure function: given an entry's scans and reviews it returns
the entry's status and review flags. It never reads the database, so the result is
always reproducible from the history (REQ-STA-10).

`recalculate_entry` is the thin database wrapper that loads an entry's history,
runs the engine and saves the cached result on the EventEntry.

Covered: the §8.2 transition table (REQ-STA-01..07), reviews (P2-06); mass start
(REQ-STA-08), skipped phases (REQ-STA-09), duplicate reads (REQ-STA-11) and band
collection (REQ-WRB-06) (P2-07; a collect counts as out since P2-07c); clock-offset
correction (REQ-OFF-05) and scans that arrive after a review (REQ-REV-05) (P2-07a).

Clock: every time the engine sees is on the server clock. A scan's device time is
corrected by the clock offset recorded with it; reviews are already server times.
"""

import dataclasses
import datetime
from dataclasses import dataclass, field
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
    SCAN_AFTER_REVIEW = "scan_after_review"  # REQ-REV-05


@dataclass(frozen=True)
class Scan:
    """A matched scan for one entry.

    time: when the scan was made, corrected to the server clock (REQ-OFF-05).
    received: when the server received it; None if unknown (never counts as late).
    """

    id: int
    action: str
    time: datetime.datetime
    device_id: int = 0
    received: datetime.datetime | None = None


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


class Source(StrEnum):
    """What started or ended an in-water interval (REQ-TIM-01)."""

    SCAN = "scan"
    MASS_START = "mass_start"  # REQ-STA-08
    REVIEW = "review"  # when the organizer acted, not when the swimmer moved


@dataclass(frozen=True)
class Interval:
    """One stretch in the water (REQ-TIM-01). end is None while still in the water."""

    start: datetime.datetime
    start_source: Source
    end: datetime.datetime | None = None
    end_source: Source | None = None

    @property
    def duration(self) -> datetime.timedelta | None:
        return None if self.end is None else self.end - self.start


@dataclass(frozen=True)
class Result:
    status: str
    needs_review: bool
    flags: tuple[Flag, ...]
    # Scans recognised as duplicate reads: kept, reported, but with no effect (REQ-STA-11).
    duplicates: tuple[int, ...] = ()
    # When the swimmer last went into the water, if they are in it now (REQ-MON-02).
    in_water_since: datetime.datetime | None = None
    # Every stretch in the water, in order; the last is open while in the water.
    intervals: tuple[Interval, ...] = ()
    # Every flag ever raised, including those a review has since resolved (REQ-RPT-01).
    raised: tuple[Flag, ...] = ()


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

_Item = tuple[tuple[datetime.datetime, int, int], object]


@dataclass
class _State:
    status: str = NOT_EXPECTED
    in_by_auto_start: bool = False  # in the water only because of a mass start
    flags: list[Flag] = field(default_factory=list)
    duplicates: list[int] = field(default_factory=list)
    previous: Scan | None = None
    in_water_since: datetime.datetime | None = None
    intervals: list[Interval] = field(default_factory=list)
    raised: list[Flag] = field(default_factory=list)

    def flag(self, flag: Flag) -> None:
        self.flags.append(flag)
        self.raised.append(flag)

    def set_status(self, status: str, when: datetime.datetime, source: Source) -> None:
        """Change the status, keeping when the swimmer went into the water. Staying in
        the water (e.g. a repeated tag-in) keeps the earlier time. Leaving the water
        ends the open interval; going in starts a new one (REQ-TIM-01)."""
        if status != IN_WATER:
            if self.in_water_since is not None and self.intervals:
                self.intervals[-1] = dataclasses.replace(
                    self.intervals[-1], end=when, end_source=source
                )
            self.in_water_since = None
        elif self.status != IN_WATER or self.in_water_since is None:
            self.in_water_since = when
            self.intervals.append(Interval(start=when, start_source=source))
        self.status = status

    def view(self) -> tuple[str, tuple[tuple[Reason, int], ...]]:
        """What the organizer sees: the status and the flags."""
        return self.status, tuple((f.reason, f.scan_id) for f in self.flags)


def _late_scans(timeline: list[_Item], review_key: tuple, review: Correction) -> list[Scan]:
    """Scans made before the review but received by the server after it (REQ-REV-05)."""
    return [
        item
        for key, item in timeline
        if key < review_key
        and isinstance(item, Scan)
        and item.received is not None
        and item.received > review.time
    ]


def _replay(timeline: list[_Item], multi_leg: bool, window: datetime.timedelta | None) -> _State:
    state = _State()

    for key, item in timeline:
        if item == _AUTO_START:
            if state.status == NOT_EXPECTED:  # REQ-STA-08
                state.set_status(IN_WATER, key[0], Source.MASS_START)
                state.in_by_auto_start = True
            continue

        if isinstance(item, Correction):
            late = _late_scans(timeline, key, item)
            if late:
                # Replay what the organizer could see when they reviewed.
                known = [(k, i) for k, i in timeline if k < key and not any(i is s for s in late)]
                seen = _replay(known, multi_leg, window)
                # Late scans that agree with the review (they lead to the status the
                # organizer chose and add no flags) need no second look.
                agrees = state.status == item.new_status and state.flags == seen.flags
                stale = seen.view() != state.view() and not agrees
            else:
                stale = False
            state.set_status(item.new_status, item.time, Source.REVIEW)
            state.in_by_auto_start = False
            state.flags = []  # a review resolves everything before it
            if stale:  # REQ-REV-05: the review was made without seeing these scans
                state.flag(Flag(Reason.SCAN_AFTER_REVIEW, late[0].id, item.time))
            continue

        scan = item
        if _is_duplicate(scan, state.previous, window):
            state.duplicates.append(scan.id)
            state.previous = scan
            continue
        state.previous = scan

        if scan.action == COLLECT:
            # REQ-WRB-06: a band is only collected once the swimmer is out of the water,
            # so a collect counts as a tag-out (same flags) unless they are already Out:
            # tagging out at the exit and handing the band back later is the normal flow.
            if state.status == OUT:
                continue
            new_status, reason = _apply(state.status, TAG_OUT, multi_leg)
            state.set_status(new_status, scan.time, Source.SCAN)
            state.in_by_auto_start = False
            if reason is not None:
                state.flag(Flag(reason=reason, scan_id=scan.id, time=scan.time))
            continue

        if scan.action == TAG_IN and state.in_by_auto_start:
            state.in_by_auto_start = False  # optional tag-in in mass start mode (REQ-EVT-02)
            continue

        new_status, reason = _apply(state.status, scan.action, multi_leg)
        state.set_status(new_status, scan.time, Source.SCAN)
        state.in_by_auto_start = False
        if reason is not None:
            state.flag(Flag(reason=reason, scan_id=scan.id, time=scan.time))

    return state


def compute_status(
    scans: list[Scan],
    reviews: list[Correction] = (),
    *,
    multi_leg: bool = False,
    auto_start_at: datetime.datetime | None = None,
    duplicate_window: datetime.timedelta | None = None,
) -> Result:
    """Replay an entry's scans and reviews in time order and return its status.

    auto_start_at: when a mass start event started, for an active entry (REQ-STA-08).
    duplicate_window: the group's duplicate-read window; None disables it.
    """
    for scan in scans:
        if scan.action not in ACTIONS:
            raise ValueError(f"Unknown scan action: {scan.action!r}")

    timeline: list[_Item] = [((s.time, _SCAN, s.id), s) for s in scans]
    timeline += [((r.time, _REVIEW, r.id), r) for r in reviews]  # organizer wins ties
    if auto_start_at is not None:
        timeline.append(((auto_start_at, _AUTO_START, 0), _AUTO_START))
    timeline.sort(key=lambda item: item[0])

    state = _replay(timeline, multi_leg, duplicate_window)
    return Result(
        status=state.status,
        needs_review=bool(state.flags),
        flags=tuple(state.flags),
        duplicates=tuple(state.duplicates),
        in_water_since=state.in_water_since,
        intervals=tuple(state.intervals),
        raised=tuple(state.raised),
    )


def tagged_in_during(
    scans: list[Scan], start: datetime.datetime, end: datetime.datetime | None
) -> bool:
    """Whether the swimmer tagged in during a phase. A swimmer who didn't is shown as
    "not swimming this phase" (REQ-STA-09, REQ-MON-04)."""
    return any(
        s.action == TAG_IN and s.time >= start and (end is None or s.time < end) for s in scans
    )


def server_clock(tag: TagEvent) -> datetime.datetime:
    """When the scan was made, on the server clock (REQ-OFF-05)."""
    if tag.clock_offset_ms is None:
        return tag.device_time
    return tag.device_time + datetime.timedelta(milliseconds=tag.clock_offset_ms)


def evaluate_entry(entry: EventEntry) -> Result:
    """Run the engine on an entry's full history without saving anything, e.g. to
    show why it is flagged (REQ-REV-01)."""
    event = entry.event
    scans = [
        Scan(
            id=t.id,
            action=t.action,
            time=server_clock(t),
            device_id=t.device_id,
            received=t.server_time,
        )
        for t in entry.tag_events.filter(outcome=TagEvent.Outcome.MATCHED)
    ]
    reviews = [
        Correction(new_status=r.new_status, time=r.created_at, id=r.id) for r in entry.reviews.all()
    ]
    auto_start = event.mode == Event.Mode.SINGLE_AUTO and entry.active  # REQ-REG-08
    return compute_status(
        scans,
        reviews,
        multi_leg=event.is_multi_leg,
        auto_start_at=event.started_at if auto_start else None,
        duplicate_window=datetime.timedelta(seconds=event.group.duplicate_window_seconds),
    )


def recalculate_entry(entry: EventEntry) -> Result:
    """Recalculate an entry from its full history and save the cached status."""
    result = evaluate_entry(entry)
    cached = (entry.status, entry.needs_review, entry.in_water_since)
    if cached != (result.status, result.needs_review, result.in_water_since):
        entry.status = result.status
        entry.needs_review = result.needs_review
        entry.in_water_since = result.in_water_since
        entry.save(update_fields=["status", "needs_review", "in_water_since"])
    return result


def recalculate_event(event: Event) -> None:
    """Recalculate every entry of an event, e.g. after a mass start (REQ-STA-08)."""
    for entry in event.entries.select_related("event__group"):
        recalculate_entry(entry)
