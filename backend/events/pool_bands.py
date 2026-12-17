"""Handing out pool bands for one event (REQ-REG-05, REQ-WRB-03/04, P4-06a).

A pool band is found by its label or its tag UID, so a USB reader that types the UID
and Enter hands it out in one action. Personal bands need nothing here: they identify
their swimmer automatically (REQ-REG-06). Every change is recorded in BandChange.
Collecting a band at the end of the event is P4-06b.
"""

import re

from django.core.exceptions import ValidationError
from django.db import transaction

from registry.models import BandChange, Wristband
from registry.tag_uid import normalise_tag_uid

from .entries import EntryChangeRefused, _check
from .models import EventEntry

Status = Wristband.Status


def find_group_band(group, code: str) -> Wristband | None:
    """The group's band whose label (any case) or tag UID matches `code`."""
    code = code.strip()
    if not code:
        return None
    band = group.wristbands.filter(label__iexact=code).first()
    if band is None:
        try:
            band = group.wristbands.filter(tag_uid=normalise_tag_uid(code)).first()
        except ValidationError:
            pass  # not a UID either
    return band


def _natural(label: str) -> list:
    """Sort key so P2 comes before P10."""
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", label)]


def available_pool_bands(group) -> list[Wristband]:
    """The group's pool bands that can be handed out now, for the drop-down."""
    bands = group.wristbands.filter(kind=Wristband.Kind.POOL, status=Status.AVAILABLE)
    return sorted(bands, key=lambda b: (_natural(b.label), b.tag_uid))


def _lock(entry: EventEntry) -> EventEntry:
    """Re-read the entry and its event, so a just-closed event is seen."""
    return (
        EventEntry.objects.select_for_update(of=("self",))
        .select_related("pool_band", "swimmer", "event__group")
        .get(pk=entry.pk)
    )


def _uncollected(band: Wristband):
    return band.entries.filter(band_collected_at__isnull=True).select_related("swimmer", "event")


@transaction.atomic
def hand_out_pool_band(
    user, entry: EventEntry, code: str = "", band_id: int | None = None
) -> Wristband:
    """Give `entry` one of the event group's pool bands: picked from the drop-down
    (`band_id`) or scanned / typed (`code`, its label or tag UID)."""
    entry = _lock(entry)
    event = entry.event
    _check(user, event)
    if entry.pool_band_id and entry.band_collected_at is None:
        raise EntryChangeRefused(
            f"{entry.swimmer.full_name} already has pool band {entry.pool_band}.",
            code="has_band",
        )
    if band_id is not None:
        band = event.group.wristbands.filter(pk=band_id).first()
    else:
        band = find_group_band(event.group, code)
    if band is None:
        what = f'matches "{code.strip()}"' if band_id is None else "was chosen"
        raise EntryChangeRefused(f"No band of {event.group} {what}.", code="not_found")
    band = Wristband.objects.select_for_update().get(pk=band.pk)
    if band.kind != Wristband.Kind.POOL:
        raise EntryChangeRefused(
            f"Band {band} is a personal band: it identifies its own swimmer, so it is "
            "not handed out.",
            code="personal",
        )
    holder = _uncollected(band).first()
    if band.status == Status.HANDED_OUT or holder is not None:
        where = f" to {holder.swimmer.full_name} in {holder.event.name}" if holder else ""
        raise EntryChangeRefused(
            f"Band {band} is already handed out{where}. It must be collected first.",
            code="handed_out",
        )
    if band.status != Status.AVAILABLE:
        raise EntryChangeRefused(
            f"Band {band} is {band.get_status_display().lower()}.", code="inactive"
        )
    band.status = Status.HANDED_OUT
    band.save(update_fields=["status", "updated_at"])
    entry.pool_band = band
    entry.band_collected_at = None
    entry.band_collected_by = None
    entry.save(update_fields=["pool_band", "band_collected_at", "band_collected_by"])
    BandChange.objects.create(
        band=band,
        change=BandChange.Change.HANDED_OUT,
        new_swimmer=entry.swimmer,
        old_value=Status.AVAILABLE,
        new_value=Status.HANDED_OUT,
        changed_by=user,
    )
    return band


def can_undo_hand_out(entry: EventEntry) -> bool:
    """A hand-out can be undone (wrong band given) only before the band is scanned in
    this event: after that the scans belong to this swimmer (REQ-REG-07)."""
    from tagging.models import TagEvent  # tagging depends on events

    band = entry.pool_band
    return (
        band is not None
        and entry.band_collected_at is None
        and not TagEvent.objects.filter(event=entry.event, tag_uid=band.tag_uid).exists()
    )


@transaction.atomic
def undo_hand_out(user, entry: EventEntry) -> Wristband:
    """Take back a pool band handed out by mistake; it becomes available again."""
    entry = _lock(entry)
    _check(user, entry.event)
    if not can_undo_hand_out(entry):
        raise EntryChangeRefused(
            "This band has already been scanned in the event, so the hand-out can't be "
            "undone. Collect it instead.",
            code="scanned",
        )
    band = Wristband.objects.select_for_update().get(pk=entry.pool_band_id)
    old_status = band.status
    entry.pool_band = None
    entry.save(update_fields=["pool_band"])
    if old_status == Status.HANDED_OUT:
        band.status = Status.AVAILABLE
        band.save(update_fields=["status", "updated_at"])
    BandChange.objects.create(
        band=band,
        change=BandChange.Change.HANDED_BACK,
        old_swimmer=entry.swimmer,
        old_value=old_status,
        new_value=band.status,
        changed_by=user,
    )
    return band
