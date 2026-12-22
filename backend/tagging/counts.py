"""Event counts for the dashboard and close check (spec §8.3, REQ-MON-01).

Safety bias: an inactive entry (did not start, REQ-REG-08) is left out of the counts
only while it is confirmed safe. If it is in the water or flagged, it is counted, so
it can never drop out of "not confirmed safe".
"""

from dataclasses import dataclass

from django.db.models import Case, Count, IntegerField, Q, QuerySet, Value, When

from events.models import Event, EventEntry

from .models import TagEvent

_NOT_SAFE = ~EventEntry.CONFIRMED_SAFE


@dataclass(frozen=True)
class EventCounts:
    not_confirmed_safe: int  # the number the dashboard leads with
    registered: int
    in_water: int
    out: int
    not_expected: int
    flagged: int
    unknown_band_scans: int  # unknown, lost or retired bands (REQ-TAG-04, REQ-WRB-08)


def counted_entries(event: Event) -> QuerySet[EventEntry]:
    """Entries that count: active ones, plus any inactive one that isn't confirmed safe."""
    return event.entries.filter(Q(active=True) | _NOT_SAFE)


def event_counts(event: Event) -> EventCounts:
    status = EventEntry.Status
    totals = counted_entries(event).aggregate(
        registered=Count("id"),
        not_confirmed_safe=Count("id", filter=_NOT_SAFE),
        in_water=Count("id", filter=Q(status=status.IN_WATER)),
        out=Count("id", filter=Q(status=status.OUT)),
        not_expected=Count("id", filter=Q(status=status.NOT_EXPECTED)),
        flagged=Count("id", filter=Q(needs_review=True)),
    )
    unknown = event.tag_events.exclude(outcome=TagEvent.Outcome.MATCHED).count()
    return EventCounts(unknown_band_scans=unknown, **totals)


def not_confirmed_safe_entries(event: Event) -> QuerySet[EventEntry]:
    """Entries to list first on the dashboard and at close (REQ-MON-02, REQ-EVT-08):
    in the water first, then flagged; by name within each."""
    return (
        event.entries.filter(_NOT_SAFE)
        .select_related("swimmer", "loan_band", "added_by_device")
        .order_by(
            Case(
                When(status=EventEntry.Status.IN_WATER, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            ),
            "swimmer__last_name",
            "swimmer__first_name",
            "id",
        )
    )
