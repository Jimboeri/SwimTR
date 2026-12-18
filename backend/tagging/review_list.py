"""What the review screen lists (spec §9, REQ-REV-01/04, P4-12).

One list: flagged swimmers first, each with why it is flagged and the scans behind
it; then everyone else, so any swimmer's status can be set by hand (REQ-REV-03).
"""

import datetime
from dataclasses import dataclass

from django.db.models import Max

from events.models import Event, EventEntry

from .models import Review, TagEvent
from .reviews import version
from .status import Reason, evaluate_entry

REASON_TEXT = {
    Reason.TAG_OUT_WITHOUT_TAG_IN: "Tagged out without tagging in",
    Reason.REPEATED_TAG_IN: "Tagged in again while in the water",
    Reason.REPEATED_TAG_OUT: "Tagged out again after tagging out",
    Reason.RE_ENTRY: "Tagged in again after tagging out",
    Reason.COLLECTED_WHILE_NOT_SAFE: "Band collected while not confirmed safe",
    Reason.SCAN_AFTER_REVIEW: "A scan made earlier reached the server after the last review",
}


@dataclass(frozen=True)
class FlagRow:
    reason: str
    time: datetime.datetime
    scan: TagEvent | None  # the scan that raised it
    late: bool = False  # reached the server after a review (REQ-REV-05)


@dataclass(frozen=True)
class EntryRow:
    entry: EventEntry
    flags: list[FlagRow]
    version: str  # reviews.entry_version, carried by the form

    @property
    def flagged(self) -> bool:
        return self.entry.needs_review


def _flags(entry: EventEntry) -> list[FlagRow]:
    result = evaluate_entry(entry)
    ids = [f.scan_id for f in result.flags]
    scans = TagEvent.objects.select_related("device").in_bulk(ids)
    return [
        FlagRow(
            REASON_TEXT[f.reason],
            f.time,
            scans.get(f.scan_id),
            late=f.reason == Reason.SCAN_AFTER_REVIEW,
        )
        for f in result.flags
    ]


def rows(event: Event) -> list[EntryRow]:
    """Flagged first, then by name. Swimmers who did not start are left out unless
    they are not confirmed safe, as in the counts (REQ-REG-08)."""
    entries = (
        event.entries.select_related("swimmer", "event__group")
        .annotate(last_scan=Max("tag_events__id"), last_review=Max("reviews__id"))
        .order_by("-needs_review", "swimmer__last_name", "swimmer__first_name", "pk")
    )
    return [
        EntryRow(e, _flags(e) if e.needs_review else [], version(e.last_scan, e.last_review))
        for e in entries
        if e.active or not e.is_confirmed_safe
    ]


def reviews_made(event: Event):
    """Every review in the event, newest first; post-close ones are marked
    (REQ-EVT-11)."""
    return (
        Review.objects.filter(entry__event=event)
        .select_related("entry__swimmer", "reviewer")
        .order_by("-created_at", "-pk")
    )


STATUS_CHOICES = EventEntry.Status.choices
