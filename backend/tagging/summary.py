"""Event summary (spec §11, REQ-RPT-01/02, REQ-EVT-12, P4-15).

Built from the append-only history whenever it is viewed, like the times (P4-14), so
post-close corrections show up. What was acknowledged at close is the NotSafeAtClose
snapshot, which never changes. Until the event is closed the summary is provisional.
"""

import datetime
from dataclasses import dataclass

from django.utils import timezone

from events.models import Event, EventEntry, NotSafeAtClose, Phase
from events.pool_bands import uncollected
from registry.models import Wristband

from .counts import counted_entries
from .models import Review, TagEvent
from .review_list import REASON_TEXT
from .roster import band_owners
from .status import Flag, evaluate_entry
from .times import EntryTimes, duration_text, times_from


@dataclass(frozen=True)
class SwimmerRow:
    entry: EventEntry
    times: EntryTimes
    bands: list[str]  # labels: personal bands and the pool band handed out
    tagged_in: bool
    tagged_out: bool
    not_safe_at_close: NotSafeAtClose | None
    phase_times: list[str]  # one per phase, in order; "" if none (multi-leg)


@dataclass(frozen=True)
class Anomaly:
    entry: EventEntry
    reason: str
    time: datetime.datetime
    scan: TagEvent | None
    resolution: Review | None  # the next review of the entry, if any


@dataclass(frozen=True)
class Summary:
    event: Event
    final: bool  # closed: only post-close reviews can still change it
    phases: list[Phase]
    rows: list[SwimmerRow]
    registered: int  # counted entries (REQ-REG-08)
    did_not_start: int
    tagged_in: int
    tagged_out: int
    not_safe_now: int
    not_safe_at_close: list[NotSafeAtClose]
    anomalies: list[Anomaly]
    reviews: list[Review]
    unknown_scans: list[TagEvent]
    uncollected: list[EventEntry]


def _band_labels(event: Event) -> dict[int, list[str]]:
    labels: dict[int, list[str]] = {}
    for entry, band in band_owners(event).values():
        if band.kind == Wristband.Kind.PERSONAL:
            labels.setdefault(entry.pk, []).append(band.label or band.tag_uid)
    return labels


def _anomalies(entry: EventEntry, raised: tuple[Flag, ...], reviews, scans) -> list[Anomaly]:
    found = []
    for flag in raised:
        after = [r for r in reviews if r.created_at > flag.time]
        found.append(
            Anomaly(
                entry=entry,
                reason=REASON_TEXT[flag.reason],
                time=flag.time,
                scan=scans.get(flag.scan_id),
                resolution=after[0] if after else None,
            )
        )
    return found


def build(event: Event) -> Summary:
    phases = list(event.phases.order_by("number")) if event.is_multi_leg else []
    entries = list(
        counted_entries(event)
        .select_related("swimmer", "pool_band", "event__group")
        .prefetch_related("reviews__reviewer")
        .order_by("swimmer__last_name", "swimmer__first_name", "pk")
    )
    matched = event.tag_events.filter(outcome=TagEvent.Outcome.MATCHED)
    scans = matched.select_related("device").in_bulk()
    tagged_in = set(matched.filter(action=TagEvent.Action.TAG_IN).values_list("entry", flat=True))
    tagged_out = set(matched.filter(action=TagEvent.Action.TAG_OUT).values_list("entry", flat=True))
    at_close = {
        s.entry_id: s
        for s in NotSafeAtClose.objects.filter(entry__event=event).select_related("entry__swimmer")
    }
    personal = _band_labels(event)

    rows, anomalies = [], []
    for entry in entries:
        result = evaluate_entry(entry)
        bands = list(personal.get(entry.pk, []))
        if entry.pool_band is not None:
            bands.append(entry.pool_band.label or entry.pool_band.tag_uid)
        times = times_from(result.intervals, phases)
        rows.append(
            SwimmerRow(
                entry=entry,
                times=times,
                bands=bands,
                tagged_in=entry.pk in tagged_in,
                tagged_out=entry.pk in tagged_out,
                not_safe_at_close=at_close.get(entry.pk),
                phase_times=[
                    duration_text(times.per_phase[p.number]) if p.number in times.per_phase else ""
                    for p in phases
                ],
            )
        )
        reviews = sorted(entry.reviews.all(), key=lambda r: (r.created_at, r.pk))
        anomalies += _anomalies(entry, result.raised, reviews, scans)
    anomalies.sort(key=lambda a: a.time)

    return Summary(
        event=event,
        final=event.state == Event.State.CLOSED,
        phases=phases,
        rows=rows,
        registered=len(rows),
        did_not_start=event.entries.filter(active=False).count(),
        tagged_in=sum(r.tagged_in for r in rows),
        tagged_out=sum(r.tagged_out for r in rows),
        not_safe_now=sum(not r.entry.is_confirmed_safe for r in rows),
        not_safe_at_close=sorted(
            at_close.values(),
            key=lambda s: (s.entry.swimmer.last_name, s.entry.swimmer.first_name, s.pk),
        ),
        anomalies=anomalies,
        reviews=list(
            Review.objects.filter(entry__event=event)
            .select_related("entry__swimmer", "reviewer")
            .order_by("created_at", "pk")
        ),
        unknown_scans=list(
            event.tag_events.exclude(outcome=TagEvent.Outcome.MATCHED)
            .select_related("device")
            .order_by("device_time", "pk")
        ),
        uncollected=list(uncollected(event)),
    )


# --- CSV (REQ-RPT-02) ---------------------------------------------------------------

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _cell(value) -> str:
    """Text a spreadsheet won't run as a formula (CSV injection)."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(_FORMULA_START) else text


def _time(value: datetime.datetime | None) -> str:
    return "" if value is None else timezone.localtime(value).isoformat(timespec="seconds")


def _minutes(value: datetime.timedelta | None) -> str:
    return "" if value is None else str(int(value.total_seconds() // 60))


def csv_rows(summary: Summary):
    """One row per swimmer. No email, emergency contact or birth date (REQ-PRV-02)."""
    numbers = [p.number for p in summary.phases]
    yield [
        "Last name",
        "First name",
        "Swimmer ID",
        "Started",
        "Status",
        "Needs review",
        "Bands",
        "Tagged in",
        "Tagged out",
        "First in the water",
        "Last out of the water",
        "Still in the water since",
        "Total minutes",
        "Approximate",
        *[f"Phase {n} minutes" for n in numbers],
        "Not confirmed safe at close",
    ]
    for row in summary.rows:
        entry, times = row.entry, row.times
        finished = [i for i in times.intervals if i.end is not None]
        yield [
            _cell(entry.swimmer.last_name),
            _cell(entry.swimmer.first_name),
            entry.swimmer_id,
            "yes" if entry.active else "did not start",
            entry.get_status_display(),
            "yes" if entry.needs_review else "",
            _cell(" ".join(row.bands)),
            "yes" if row.tagged_in else "",
            "yes" if row.tagged_out else "",
            _time(times.intervals[0].start if times.intervals else None),
            _time(finished[-1].end if finished else None),
            _time(times.in_water_since),
            _minutes(times.total) if times.intervals else "",
            "yes" if times.approximate else "",
            *[_minutes(times.per_phase.get(n)) for n in numbers],
            row.not_safe_at_close.get_status_display() if row.not_safe_at_close else "",
        ]
