"""Which bands identify which swimmer at an event (REQ-REG-05/06, REQ-WRB-03).

Used for the device roster (REQ-OFF-01) and, on upload, to resolve each scan to an
entry (P3-03), so the phone and the server always agree.
"""

from events.models import Event, EventEntry
from registry.models import Wristband

INACTIVE_BAND_STATUSES = (Wristband.Status.LOST, Wristband.Status.RETIRED)


def band_owners(event: Event) -> dict[str, tuple[EventEntry, Wristband]]:
    """Map tag UID → (entry, band) for every band that identifies a swimmer at the event.

    - Personal: every personal band allocated to an entered swimmer, unless lost or
      retired; works at any group's event (REQ-REG-06).
    - Pool: the pool band handed to an entry for this event, until it is collected
      (REQ-WRB-03). Only bands of kind *pool* count.
    """
    entries = {e.swimmer_id: e for e in event.entries.select_related("swimmer", "pool_band")}
    owners: dict[str, tuple[EventEntry, Wristband]] = {}

    personal = Wristband.objects.filter(
        kind=Wristband.Kind.PERSONAL,
        status=Wristband.Status.ALLOCATED,
        allocated_swimmer_id__in=entries.keys(),
    )
    for band in personal:
        owners[band.tag_uid] = (entries[band.allocated_swimmer_id], band)

    for entry in entries.values():
        band = entry.pool_band
        if (
            band is not None
            and band.kind == Wristband.Kind.POOL
            and entry.band_collected_at is None
            and band.status not in INACTIVE_BAND_STATUSES
        ):
            owners[band.tag_uid] = (entry, band)
    return owners
