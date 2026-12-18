"""Entering swimmers in an event (REQ-REG-03/08/09/12).

Every change recalculates the entry's status, so a late arrival in a running mass
start event is shown in the water straight away (REQ-STA-08, REQ-REG-09).
"""

from collections.abc import Iterable

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from registry.models import Swimmer
from registry.services import add_existing_swimmer
from registry.visibility import can_manage_group

from .models import EntryActiveChange, Event, EventEntry


class EntryChangeRefused(ValidationError):
    pass


def _check(user, event: Event) -> None:
    if not can_manage_group(user, event.group):
        raise PermissionDenied("Only organizers of this event's group can change its swimmers.")
    if event.state == Event.State.CLOSED:
        raise EntryChangeRefused("The event is closed: its swimmers can't change.", code="closed")


def _recalculate(entry: EventEntry) -> None:
    from tagging.status import recalculate_entry  # tagging depends on events

    recalculate_entry(entry)


@transaction.atomic
def add_swimmers(user, event: Event, swimmers: Iterable[Swimmer]) -> list[EventEntry]:
    """Enter swimmers of the event's group. Swimmers already entered, or not in the
    group, are skipped. Returns the new entries."""
    _check(user, event)
    ids = {s.pk for s in swimmers}
    members = event.group.swimmers.filter(pk__in=ids, anonymised_at__isnull=True).exclude(
        entries__event=event
    )
    created = []
    for swimmer in members.order_by("last_name", "first_name", "id"):
        entry = EventEntry.objects.create(event=event, swimmer=swimmer, added_by=user)
        _recalculate(entry)
        created.append(entry)
    return created


@transaction.atomic
def add_from_search(user, event: Event, swimmer: Swimmer) -> EventEntry | None:
    """Enter a swimmer found by searching all of SwimTR (REQ-REG-10). They also join
    the event's group, whose organizers then see the full record (REQ-REG-12).
    Swimmers who asked for "only my groups" can't be added by another group
    (REQ-REG-17): PermissionDenied. Returns the new entry, or None if already entered."""
    _check(user, event)
    add_existing_swimmer(user, event.group, swimmer)
    created = add_swimmers(user, event, [swimmer])
    return created[0] if created else None


def previous_events(event: Event):
    """Events of the same group that swimmers can be copied from (REQ-REG-03)."""
    return (
        Event.objects.filter(group=event.group, entries__isnull=False)
        .exclude(pk=event.pk)
        .distinct()
        .order_by("-date", "-id")
    )


@transaction.atomic
def copy_from_event(user, event: Event, source: Event) -> list[EventEntry]:
    """Enter everyone from a previous event of the same group (REQ-REG-03). Only ever
    run on the organizer's explicit request. Swimmers who have since left the group
    are skipped."""
    if source.group_id != event.group_id or source.pk == event.pk:
        raise EntryChangeRefused("Copy from another event of the same group.", code="wrong_source")
    swimmers = Swimmer.objects.filter(entries__event=source)
    return add_swimmers(user, event, swimmers)


def needs_reason(entry: EventEntry, active: bool) -> bool:
    """Marking an in-water swimmer "did not start" makes them count as safe, so it needs
    a written reason, like a review (P4-05a)."""
    return not active and entry.status == EventEntry.Status.IN_WATER


@transaction.atomic
def set_active(user, entry: EventEntry, active: bool, reason: str = "") -> EventEntry:
    """Mark an entry active or inactive (did not start, REQ-REG-08) and record who did
    it, when, and why (REQ-ROL-04). An inactive entry is left out of a mass start, but
    anyone tagged in stays not confirmed safe."""
    _check(user, entry.event)
    entry = EventEntry.objects.select_for_update().select_related("event__group").get(pk=entry.pk)
    if entry.active == active:
        return entry
    reason = reason.strip()
    if needs_reason(entry, active) and not reason:
        raise EntryChangeRefused(
            f"{entry.swimmer.full_name} is in the water. Give a reason to mark them "
            "as did not start.",
            code="reason_required",
        )
    EntryActiveChange.objects.create(
        entry=entry,
        active=active,
        previous_status=entry.status,
        reason=reason,
        changed_by=user,
    )
    entry.active = active
    entry.save(update_fields=["active"])
    _recalculate(entry)
    return entry
