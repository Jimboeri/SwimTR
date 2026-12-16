"""Changes to a band by its issuing group (REQ-WRB-01/02/08/12).

Only the issuing group's organizers allocate, reallocate, change the kind or retire a
band (REQ-WRB-12). Pool bands handed out in an event are managed from that event.
Every change is recorded in BandChange with who made it (REQ-ROL-04, P4-06e).
Historical TagEvents are never changed by any of this (REQ-REG-07).
"""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from .models import BandChange, SwimGroup, Swimmer, Wristband
from .visibility import can_manage_group

Kind = Wristband.Kind
Status = Wristband.Status


class BandChangeRefused(ValidationError):
    pass


def _record(user, band: Wristband, change: str, old_swimmer=None, **values) -> None:
    BandChange.objects.create(
        band=band,
        change=change,
        old_swimmer=old_swimmer,
        new_swimmer=band.allocated_swimmer,
        changed_by=user,
        **values,
    )


@transaction.atomic
def register_band(user, group: SwimGroup, band: Wristband) -> Wristband:
    """Save a new band issued by `group` and record who added it (REQ-WRB-01)."""
    if not can_manage_group(user, group):
        raise PermissionDenied("Only organizers of this group can add its bands.")
    band.issuing_group = group
    band.save()
    _record(user, band, BandChange.Change.ADDED, new_value=band.kind)
    return band


def _lock(user, band: Wristband) -> Wristband:
    if not can_manage_group(user, band.issuing_group):
        raise PermissionDenied("Only the group that issued this band can change it.")
    band = Wristband.objects.select_for_update().select_related("issuing_group").get(pk=band.pk)
    if band.status == Status.HANDED_OUT:
        raise BandChangeRefused(
            f"Band {band} is handed out in an event. Collect it first.", code="handed_out"
        )
    return band


@transaction.atomic
def allocate(user, band: Wristband, swimmer: Swimmer) -> Wristband:
    """Allocate a personal band to one of the issuing group's swimmers (REQ-WRB-02).
    Reallocating replaces the previous swimmer."""
    band = _lock(user, band)
    if band.kind != Kind.PERSONAL:
        raise BandChangeRefused("Only a personal band can be allocated.", code="pool")
    if band.status in (Status.LOST, Status.RETIRED):
        raise BandChangeRefused(
            f"Band {band} is {band.get_status_display().lower()}. Mark it available first.",
            code="inactive",
        )
    if not swimmer.memberships.filter(group=band.issuing_group).exists():
        raise BandChangeRefused(
            f"{swimmer.full_name} is not in {band.issuing_group}.", code="not_member"
        )
    old_swimmer, old_status = band.allocated_swimmer, band.status
    band.allocated_swimmer = swimmer
    band.status = Status.ALLOCATED
    band.save(update_fields=["allocated_swimmer", "status", "updated_at"])
    _record(
        user,
        band,
        BandChange.Change.ALLOCATED,
        old_swimmer=old_swimmer,
        old_value=old_status,
        new_value=band.status,
    )
    return band


@transaction.atomic
def unallocate(user, band: Wristband) -> Wristband:
    """Take a personal band back: it becomes available."""
    band = _lock(user, band)
    if band.status != Status.ALLOCATED:
        raise BandChangeRefused(f"Band {band} is not allocated.", code="not_allocated")
    old_swimmer = band.allocated_swimmer
    band.allocated_swimmer = None
    band.status = Status.AVAILABLE
    band.save(update_fields=["allocated_swimmer", "status", "updated_at"])
    _record(
        user,
        band,
        BandChange.Change.TAKEN_BACK,
        old_swimmer=old_swimmer,
        old_value=Status.ALLOCATED,
        new_value=band.status,
    )
    return band


@transaction.atomic
def set_kind(user, band: Wristband, kind: str) -> Wristband:
    """Change personal ↔ pool (REQ-WRB-01), only while the band is available."""
    band = _lock(user, band)
    if kind not in Kind.values:
        raise BandChangeRefused("Choose personal or pool.", code="invalid_kind")
    if band.status != Status.AVAILABLE:
        raise BandChangeRefused(
            f"Band {band} is {band.get_status_display().lower()}. "
            "Its kind can only change while it is available.",
            code="in_use",
        )
    old_kind = band.kind
    band.kind = kind
    band.save(update_fields=["kind", "updated_at"])
    _record(user, band, BandChange.Change.KIND, old_value=old_kind, new_value=kind)
    return band


@transaction.atomic
def set_status(user, band: Wristband, status: str) -> Wristband:
    """Mark a band lost or retired, or available again (REQ-WRB-08). A lost or retired
    band keeps its last swimmer for the record but no longer identifies them;
    available clears it."""
    band = _lock(user, band)
    if status not in (Status.LOST, Status.RETIRED, Status.AVAILABLE):
        raise BandChangeRefused("Choose lost, retired or available.", code="invalid_status")
    if status == Status.AVAILABLE:
        if band.status not in (Status.LOST, Status.RETIRED):
            raise BandChangeRefused(f"Band {band} is already in use.", code="in_use")
    if band.status == status:
        return band
    old_swimmer, old_status = band.allocated_swimmer, band.status
    if status == Status.AVAILABLE:
        band.allocated_swimmer = None
    band.status = status
    band.save(update_fields=["allocated_swimmer", "status", "updated_at"])
    _record(
        user,
        band,
        BandChange.Change.STATUS,
        old_swimmer=old_swimmer,
        old_value=old_status,
        new_value=status,
    )
    return band
