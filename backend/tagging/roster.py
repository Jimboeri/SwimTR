"""Which bands identify which swimmer at an event (REQ-REG-05/06, REQ-WRB-03).

Used for the device roster (REQ-OFF-01) and, on upload, to resolve each scan to an
entry (P3-03) or to enter a group member (REQ-TAG-07), so the phone and the server
always agree.
"""

import datetime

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
            and entry.holds_pool_band
            and band.status not in INACTIVE_BAND_STATUSES
        ):
            owners[band.tag_uid] = (entry, band)
    return owners


def member_bands(event: Event) -> dict[str, Wristband]:
    """REQ-TAG-07: tag UID → personal band for members of the event's group who aren't
    entered. Every allocated personal band counts, whichever group issued it
    (REQ-REG-06); lost and retired bands don't (they aren't allocated). Anonymised and
    merged swimmers are left out. A tag-in with one of these bands enters the swimmer."""
    members = event.group.swimmers.filter(anonymised_at__isnull=True).exclude(entries__event=event)
    bands = Wristband.objects.filter(
        kind=Wristband.Kind.PERSONAL,
        status=Wristband.Status.ALLOCATED,
        allocated_swimmer__in=members,
    ).select_related("allocated_swimmer")
    return {band.tag_uid: band for band in bands}


def collected_pool_bands(
    event: Event,
) -> dict[str, list[tuple[datetime.datetime, EventEntry, Wristband]]]:
    """Pool bands already collected in this event: tag UID → [(collected at, entry,
    band)], oldest first. A scan made before collection, but synced after it, still
    belongs to that entry (REQ-WRB-03, REQ-OFF-02)."""
    collected: dict[str, list] = {}
    entries = (
        event.entries.filter(pool_band__kind=Wristband.Kind.POOL, band_collected_at__isnull=False)
        .select_related("pool_band", "swimmer")
        .order_by("band_collected_at")
    )
    for entry in entries:
        collected.setdefault(entry.pool_band.tag_uid, []).append(
            (entry.band_collected_at, entry, entry.pool_band)
        )
    return collected
