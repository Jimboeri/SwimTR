"""Organizer corrections of an entry's status (spec §9, REQ-REV-02/03).

A correction is a new Review record; TagEvents are never edited. Used by the event
Swimmers page ("Mark as out", P4-12a) and the review screen (P4-12).
"""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from events.models import Event, EventEntry
from registry.visibility import can_manage_group

from .models import Review
from .status import recalculate_entry


@transaction.atomic
def record_review(user, entry: EventEntry, new_status: str, reason: str) -> Review:
    """Set an entry's status by hand, with a reason (REQ-REV-03). Allowed after close,
    marked post-close (REQ-EVT-11)."""
    if not can_manage_group(user, entry.event.group):
        raise PermissionDenied("Only organizers of this event's group can review it.")
    reason = reason.strip()
    if not reason:
        raise ValidationError("Give a reason for the change.", code="reason_required")
    if new_status not in EventEntry.Status.values:
        raise ValidationError("Choose a status.", code="invalid_status")
    entry = EventEntry.objects.select_for_update().select_related("event__group").get(pk=entry.pk)
    review = Review.objects.create(
        entry=entry,
        reviewer=user,
        previous_status=entry.status,
        previous_needs_review=entry.needs_review,
        new_status=new_status,
        reason=reason,
        post_close=entry.event.state == Event.State.CLOSED,
    )
    recalculate_entry(entry)
    return review
