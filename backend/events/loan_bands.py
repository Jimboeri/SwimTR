"""Handing out loan bands for one event (REQ-REG-05, REQ-WRB-03/04, P4-06a).

A loan band is found by its label or its tag UID, so a USB reader that types the UID
and Enter hands it out in one action. Personal bands need nothing here: they identify
their swimmer automatically (REQ-REG-06). Every change is recorded in BandChange.
Bands not collected after the swim are ticked off here as collected or lost, even
after the event closes (REQ-WRB-05/07, P4-06b).
"""

import re

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from registry.models import BandChange, Wristband
from registry.tag_uid import normalise_tag_uid
from registry.visibility import can_manage_group

from .entries import EntryChangeRefused, _check
from .models import Event, EventEntry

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


def available_loan_bands(group) -> list[Wristband]:
    """The group's loan bands that can be handed out now, for the drop-down."""
    bands = group.wristbands.filter(kind=Wristband.Kind.LOAN, status=Status.AVAILABLE)
    return sorted(bands, key=lambda b: (_natural(b.label), b.tag_uid))


def _lock(entry: EventEntry) -> EventEntry:
    """Re-read the entry and its event, so a just-closed event is seen."""
    return (
        EventEntry.objects.select_for_update(of=("self",))
        .select_related("loan_band", "swimmer", "event__group")
        .get(pk=entry.pk)
    )


def _uncollected(band: Wristband):
    return band.entries.filter(EventEntry.HOLDS_LOAN_BAND).select_related("swimmer", "event")


@transaction.atomic
def hand_out_loan_band(
    user, entry: EventEntry, code: str = "", band_id: int | None = None
) -> Wristband:
    """Give `entry` one of the event group's loan bands: picked from the drop-down
    (`band_id`) or scanned / typed (`code`, its label or tag UID)."""
    entry = _lock(entry)
    event = entry.event
    _check(user, event)
    if entry.holds_loan_band:
        raise EntryChangeRefused(
            f"{entry.swimmer.full_name} already has loan band {entry.loan_band}.",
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
    if band.kind != Wristband.Kind.LOAN:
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
    entry.loan_band = band
    entry.band_collected_at = None
    entry.band_collected_by = None
    entry.band_lost_at = None
    entry.save(
        update_fields=["loan_band", "band_collected_at", "band_collected_by", "band_lost_at"]
    )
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

    band = entry.loan_band
    return (
        entry.holds_loan_band
        and not TagEvent.objects.filter(event=entry.event, tag_uid=band.tag_uid).exists()
    )


@transaction.atomic
def undo_hand_out(user, entry: EventEntry) -> Wristband:
    """Take back a loan band handed out by mistake; it becomes available again."""
    entry = _lock(entry)
    _check(user, entry.event)
    if not can_undo_hand_out(entry):
        raise EntryChangeRefused(
            "This band has already been scanned in the event, so the hand-out can't be "
            "undone. Collect it instead.",
            code="scanned",
        )
    band = Wristband.objects.select_for_update().get(pk=entry.loan_band_id)
    old_status = band.status
    entry.loan_band = None
    entry.save(update_fields=["loan_band"])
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


def uncollected(event: Event):
    """Entries of the event still holding their loan band (REQ-WRB-07)."""
    return (
        event.entries.filter(EventEntry.HOLDS_LOAN_BAND)
        .select_related("swimmer", "loan_band")
        .order_by("swimmer__last_name", "swimmer__first_name", "swimmer_id")
    )


def _check_band_owner(user, event: Event) -> None:
    """Collecting or writing off a band is allowed after the event closes."""
    if not can_manage_group(user, event.group):
        raise PermissionDenied("Only organizers of this event's group can change its bands.")


def _held(entry: EventEntry) -> tuple[EventEntry, Wristband]:
    entry = _lock(entry)
    if not entry.holds_loan_band:
        raise EntryChangeRefused(
            f"{entry.swimmer.full_name} has no loan band to return.", code="no_band"
        )
    return entry, Wristband.objects.select_for_update().get(pk=entry.loan_band_id)


@transaction.atomic
def collect_loan_band(user, entry: EventEntry) -> Wristband:
    """Tick a loan band off as collected; it becomes available (REQ-WRB-05).

    Never changes the swimmer's status. A phone collect scan counts as out of the
    water (REQ-WRB-06) because staff hand the band over in person; ticking a box here
    is no proof of that, so it is refused until the swimmer is confirmed safe (§8.3
    safety bias)."""
    entry, band = _held(entry)
    _check_band_owner(user, entry.event)
    if not entry.is_confirmed_safe:
        raise EntryChangeRefused(
            f"{entry.swimmer.full_name} is not confirmed safe. Resolve their status "
            "first, then tick the band off.",
            code="not_safe",
        )
    entry.band_collected_at = timezone.now()
    entry.band_collected_by = user
    entry.save(update_fields=["band_collected_at", "band_collected_by"])
    old_status = band.status
    band.status = Status.AVAILABLE
    band.save(update_fields=["status", "updated_at"])
    BandChange.objects.create(
        band=band,
        change=BandChange.Change.COLLECTED,
        old_swimmer=entry.swimmer,
        old_value=old_status,
        new_value=band.status,
        changed_by=user,
    )
    return band


@transaction.atomic
def mark_loan_band_lost(user, entry: EventEntry) -> Wristband:
    """The swimmer didn't return the band: it is lost and the hand-out ends
    (REQ-WRB-07). If it turns up, the group marks it available on the band's page."""
    entry, band = _held(entry)
    _check_band_owner(user, entry.event)
    entry.band_lost_at = timezone.now()
    entry.save(update_fields=["band_lost_at"])
    old_status = band.status
    band.status = Status.LOST
    band.save(update_fields=["status", "updated_at"])
    BandChange.objects.create(
        band=band,
        change=BandChange.Change.STATUS,
        old_swimmer=entry.swimmer,
        old_value=old_status,
        new_value=band.status,
        changed_by=user,
    )
    return band
