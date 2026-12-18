"""Organizer corrections of an entry's status (spec §9, REQ-REV-02/03).

A correction is a new Review record; TagEvents are never edited. Used by the event
Swimmers page ("Mark as out", P4-12a) and the review screen (P4-12).
"""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max

from events.models import Event, EventEntry
from registry.visibility import can_manage_group

from .models import Review
from .status import recalculate_entry


def version(last_scan_id: int | None, last_review_id: int | None) -> str:
    return f"{last_scan_id or 0}.{last_review_id or 0}"


def entry_version(entry: EventEntry) -> str:
    """Changes whenever a scan or review is added to the entry. A form carries it so a
    review made from a page that is out of date can be refused."""
    return version(
        entry.tag_events.aggregate(m=Max("id"))["m"], entry.reviews.aggregate(m=Max("id"))["m"]
    )


class StaleReview(ValidationError):
    """The entry changed after the organizer opened the page."""


@transaction.atomic
def record_review(
    user, entry: EventEntry, new_status: str, reason: str, *, expected_version: str = ""
) -> Review:
    """Set an entry's status by hand, with a reason (REQ-REV-03). Allowed after close,
    marked post-close (REQ-EVT-11).

    expected_version: entry_version() as the organizer saw it; if a scan or review has
    been added since, nothing is recorded and StaleReview is raised."""
    if not can_manage_group(user, entry.event.group):
        raise PermissionDenied("Only organizers of this event's group can review it.")
    reason = reason.strip()
    if not reason:
        raise ValidationError("Give a reason for the change.", code="reason_required")
    if new_status not in EventEntry.Status.values:
        raise ValidationError("Choose a status.", code="invalid_status")
    entry = EventEntry.objects.select_for_update().select_related("event__group").get(pk=entry.pk)
    if expected_version and entry_version(entry) != expected_version:
        raise StaleReview(
            "This swimmer has new scans or reviews since you opened the page. "
            "Check them, then try again.",
            code="stale",
        )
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
