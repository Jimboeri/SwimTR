"""Time in the water per swimmer (REQ-TIM-01/02, P4-14).

Intervals come from the status engine's replay of the entry's history, so they are
always consistent with the status and can be recalculated at any time. Nothing is
stored: the append-only scans and reviews are the record.

- An interval still open (the swimmer is in the water) is not in the total.
- An end or start set by a review is when the organizer acted, not when the swimmer
  moved, so the total is marked approximate.
- Multi-leg: each interval counts for the phase it started in.
"""

import datetime
from dataclasses import dataclass

from events.models import EventEntry, Phase

from .status import Interval, Source, evaluate_entry


@dataclass(frozen=True)
class EntryTimes:
    intervals: tuple[Interval, ...]
    total: datetime.timedelta  # finished intervals only
    in_water_since: datetime.datetime | None  # an open interval, if any
    approximate: bool  # some time was set by a review, not a scan
    per_phase: dict[int, datetime.timedelta]  # phase number -> total (multi-leg)

    @property
    def total_text(self) -> str:
        return duration_text(self.total)


def duration_text(value: datetime.timedelta) -> str:
    """e.g. "1 h 05 min" or "42 min"; seconds are rounded down."""
    minutes = int(value.total_seconds() // 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes:02d} min" if hours else f"{minutes} min"


def phase_of(start: datetime.datetime, phases: list[Phase]) -> int | None:
    """The phase running when an interval started, or None if before phase 1."""
    found = None
    for phase in phases:  # in number order
        if phase.started_at <= start and (phase.ended_at is None or start < phase.ended_at):
            found = phase.number
    return found


def times_from(intervals: tuple[Interval, ...], phases: list[Phase] = ()) -> EntryTimes:
    total = datetime.timedelta()
    per_phase: dict[int, datetime.timedelta] = {}
    open_since = None
    approximate = False
    for interval in intervals:
        if interval.end is None:
            open_since = interval.start
            continue
        total += interval.duration
        if Source.REVIEW in (interval.start_source, interval.end_source):
            approximate = True
        number = phase_of(interval.start, phases)
        if number is not None:
            per_phase[number] = per_phase.get(number, datetime.timedelta()) + interval.duration
    return EntryTimes(intervals, total, open_since, approximate, per_phase)


def entry_times(entry: EventEntry, phases: list[Phase] | None = None) -> EntryTimes:
    """Times for one entry. Pass the event's phases when doing many entries."""
    if phases is None:
        phases = list(entry.event.phases.order_by("number")) if entry.event.is_multi_leg else []
    return times_from(evaluate_entry(entry).intervals, phases)
