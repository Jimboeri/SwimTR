"""Event data stays with the group that ran the event (REQ-REG-16)."""

from django.db.models import QuerySet

from registry.models import Swimmer
from registry.visibility import can_manage_group, groups_for_user

from .models import Event, EventEntry


def events_for_user(user) -> QuerySet[Event]:
    return Event.objects.filter(group__in=groups_for_user(user))


def swimmer_entries_for_user(user, swimmer: Swimmer) -> QuerySet[EventEntry]:
    """A swimmer's event history, limited to events of the user's groups."""
    return swimmer.entries.filter(event__group__in=groups_for_user(user)).select_related("event")


def can_manage_event(user, event: Event) -> bool:
    """Any organizer of the event's group (REQ-ROL-02)."""
    return can_manage_group(user, event.group)


def entries_for_user(user) -> QuerySet[EventEntry]:
    return EventEntry.objects.filter(event__group__in=groups_for_user(user))
