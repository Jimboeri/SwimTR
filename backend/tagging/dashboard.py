"""What the live dashboard lists (REQ-MON-02/04, P4-10).

Not-confirmed-safe swimmers come first, in the water before flagged, with their bands,
time in the water and emergency contact. Everyone else follows. For a multi-leg event
in progress, the swimmers who haven't tagged in for the current phase are listed too.
"""

import datetime
from dataclasses import dataclass

from events.models import Event, EventEntry, Phase
from registry.models import Wristband

from .counts import counted_entries, not_confirmed_safe_entries
from .models import TagEvent
from .roster import band_owners


@dataclass(frozen=True)
class Row:
    entry: EventEntry
    bands: list[Wristband]
    minutes_in_water: int | None  # None when not in the water, or not known

    @property
    def time_in_water(self) -> str:
        if self.minutes_in_water is None:
            return ""
        hours, minutes = divmod(self.minutes_in_water, 60)
        return f"{hours} h {minutes:02d} min" if hours else f"{minutes} min"


@dataclass(frozen=True)
class Dashboard:
    not_safe: list[Row]
    others: list[Row]
    phase: Phase | None
    not_in_phase: list[EventEntry]  # multi-leg: not tagged in for the current phase


def _bands_by_entry(event: Event) -> dict[int, list[Wristband]]:
    """Every band that identifies each entry, from the same source as the phones."""
    bands: dict[int, list[Wristband]] = {}
    for entry, band in band_owners(event).values():
        bands.setdefault(entry.pk, []).append(band)
    for found in bands.values():
        found.sort(key=lambda b: (b.kind != Wristband.Kind.LOAN, b.label))
    return bands


def _row(entry: EventEntry, bands: dict, now: datetime.datetime) -> Row:
    minutes = None
    if entry.status == EventEntry.Status.IN_WATER and entry.in_water_since is not None:
        minutes = max(0, int((now - entry.in_water_since).total_seconds() // 60))
    return Row(entry=entry, bands=bands.get(entry.pk, []), minutes_in_water=minutes)


def build(event: Event, now: datetime.datetime) -> Dashboard:
    bands = _bands_by_entry(event)
    not_safe = list(not_confirmed_safe_entries(event))
    not_safe_ids = {e.pk for e in not_safe}
    others = (
        counted_entries(event)
        .exclude(pk__in=not_safe_ids)
        .select_related("swimmer", "added_by_device")
        .order_by("swimmer__last_name", "swimmer__first_name", "id")
    )

    phase, not_in_phase = None, []
    if event.is_multi_leg and event.state == Event.State.RUNNING:
        phase = event.current_phase
        if phase is not None:
            tagged = TagEvent.objects.filter(
                phase=phase, action=TagEvent.Action.TAG_IN, outcome=TagEvent.Outcome.MATCHED
            ).values("entry_id")
            not_in_phase = list(
                event.entries.filter(active=True)
                .exclude(pk__in=tagged)
                .select_related("swimmer")
                .order_by("swimmer__last_name", "swimmer__first_name", "id")
            )

    return Dashboard(
        not_safe=[_row(e, bands, now) for e in not_safe],
        others=[_row(e, bands, now) for e in others],
        phase=phase,
        not_in_phase=not_in_phase,
    )
