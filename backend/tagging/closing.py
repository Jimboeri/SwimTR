"""Closing an event with the safety check (spec §6.3, REQ-EVT-08 to 11, P4-13).

Close is refused while anyone is not confirmed safe (§8.3) or a phone may still hold
scans, unless the organizer acknowledges each with a written reason. The check runs
again under the event lock when they confirm, and anything new since they opened the
page must be seen first: safety bias, never close on out-of-date information.
Uncollected pool bands are only a warning (REQ-WRB-09).
"""

import datetime
from collections.abc import Collection
from dataclasses import dataclass

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from events import services
from events.models import Event, EventEntry, NotSafeAtClose
from events.pool_bands import uncollected
from registry.visibility import can_manage_group

from .counts import not_confirmed_safe_entries
from .devices import DeviceRow, device_rows


@dataclass(frozen=True)
class CloseCheck:
    not_safe: list[EventEntry]  # in the water first, then flagged (REQ-EVT-08)
    phones: list[DeviceRow]  # phones that haven't synced lately or have scans waiting
    uncollected: int  # pool bands still out: a warning, not a block (REQ-WRB-09)

    @property
    def clean(self) -> bool:
        return not self.not_safe and not self.phones


class CloseRefused(ValidationError):
    """Something still needs resolving or acknowledging; messages say what."""


def close_check(event: Event, now: datetime.datetime | None = None) -> CloseCheck:
    now = now or timezone.now()
    return CloseCheck(
        not_safe=list(not_confirmed_safe_entries(event)),
        phones=[row for row in device_rows(event, now) if row.warning],
        uncollected=uncollected(event).count(),
    )


def _problem(count: int, what: str, reason: str, unseen: set[int]) -> str:
    if reason and unseen:
        return (
            f"{len(unseen)} more {what} since you opened this page. "
            "Check the list again before closing."
        )
    if not reason:
        return f"{count} {what}: resolve them, or acknowledge them with a reason."
    return ""


@transaction.atomic
def close(
    user,
    event: Event,
    *,
    not_safe_reason: str = "",
    phones_reason: str = "",
    seen_entries: Collection[int] = (),
    seen_phones: Collection[int] = (),
) -> Event:
    """Close a running event (REQ-EVT-09/10). seen_entries and seen_phones are the ids
    listed on the page the organizer acknowledged; a reason covers only those."""
    if not can_manage_group(user, event.group):
        raise PermissionDenied("Only organizers of this event's group can close it.")
    event = Event.objects.select_for_update().select_related("group").get(pk=event.pk)
    services._check(event, Event.State.CLOSED)
    not_safe_reason, phones_reason = not_safe_reason.strip(), phones_reason.strip()
    check = close_check(event)

    errors = []
    if check.not_safe:
        unseen = {e.pk for e in check.not_safe} - set(seen_entries)
        if unseen or not not_safe_reason:
            errors.append(
                _problem(
                    len(check.not_safe), "swimmer(s) not confirmed safe", not_safe_reason, unseen
                )
            )
    if check.phones:
        unseen = {r.device.pk for r in check.phones} - set(seen_phones)
        if unseen or not phones_reason:
            errors.append(
                _problem(len(check.phones), "phone(s) may hold unsent scans", phones_reason, unseen)
            )
    if errors:
        raise CloseRefused(errors, code="close_refused")

    for entry in check.not_safe:
        NotSafeAtClose.objects.create(
            entry=entry, status=entry.status, needs_review=entry.needs_review
        )
    return services.close_event(
        event,
        user,
        not_safe_reason=not_safe_reason if check.not_safe else "",
        phones_reason=phones_reason if check.phones else "",
    )
