"""Merge two swimmer records that are the same person (REQ-REG-15).

Everything moves to the kept record: group memberships, event entries (their tag
events, reviews and status changes follow the entry, REQ-REG-07), personal bands and
the history of shared details. The other record stays as a stub, "Merged into
swimmer <id>", with its personal details cleared: BandChange history can't be
changed, so it still points at the stub.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from events.models import Event, EventEntry

from .anonymise import anonymised_details
from .models import BandChange, GroupMembership, Swimmer, SwimmerChange, Wristband

MERGED_FIELD = "merged_from"  # SwimmerChange.field on the kept record


class MergeRefused(ValidationError):
    """The two records can't be merged as they are; nothing was changed."""


def _is_empty(entry: EventEntry) -> bool:
    """An entry nothing has happened to yet, in an event not started: safe to remove."""
    return (
        entry.event.state in (Event.State.DRAFT, Event.State.OPEN)
        and entry.loan_band_id is None
        and not entry.tag_events.exists()
        and not entry.reviews.exists()
        and not entry.active_changes.exists()
        and not hasattr(entry, "not_safe_at_close")
    )


@dataclass
class Conflict:
    """Both swimmers are entered in the same event."""

    event: Event
    keep_entry: EventEntry
    drop_entry: EventEntry
    remove: EventEntry | None  # the empty entry that will be removed, if any

    @property
    def blocking(self) -> bool:
        return self.remove is None


@dataclass
class MergeCheck:
    keep: Swimmer
    drop: Swimmer
    conflicts: list[Conflict] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def blocking(self) -> list[Conflict]:
        return [c for c in self.conflicts if c.blocking]

    @property
    def ok(self) -> bool:
        return not self.problems and not self.blocking


def check(keep: Swimmer, drop: Swimmer) -> MergeCheck:
    """What merging `drop` into `keep` would run into. Conflicts come first."""
    result = MergeCheck(keep=keep, drop=drop)
    if keep.pk == drop.pk:
        result.problems.append("Choose two different swimmers.")
        return result
    for swimmer in (keep, drop):
        if swimmer.merged_into_id:
            result.problems.append(f"Swimmer {swimmer.pk} was already merged into another.")
        elif swimmer.anonymised_at:
            result.problems.append(f"Swimmer {swimmer.pk} has been anonymised.")
    keep_entries = {
        e.event_id: e for e in keep.entries.select_related("event").order_by("event__date")
    }
    for drop_entry in drop.entries.select_related("event").order_by("event__date"):
        keep_entry = keep_entries.get(drop_entry.event_id)
        if keep_entry is None:
            continue
        if _is_empty(drop_entry):
            remove = drop_entry
        elif _is_empty(keep_entry):
            remove = keep_entry
        else:
            remove = None
        result.conflicts.append(Conflict(drop_entry.event, keep_entry, drop_entry, remove))
    return result


def _combined_notes(a: str, b: str) -> str:
    a, b = a.strip(), b.strip()
    if not b or b == a:
        return a
    return f"{a}\n{b}" if a else b


@transaction.atomic
def merge(user, keep: Swimmer, drop: Swimmer) -> Swimmer:
    """Merge `drop` into `keep`. Super users only. Raises MergeRefused (nothing
    changed) if `check` finds a problem or a conflict that can't be settled."""
    if not (user.is_active and user.is_superuser):
        raise PermissionDenied("Only a super user can merge swimmers.")
    # Lock both, in ID order so two merges can't deadlock.
    locked = {
        s.pk: s
        for s in Swimmer.objects.select_for_update()
        .filter(pk__in=[keep.pk, drop.pk])
        .order_by("pk")
    }
    keep, drop = locked.get(keep.pk, keep), locked.get(drop.pk, drop)
    result = check(keep, drop)
    if result.problems:
        raise MergeRefused(result.problems)
    if result.blocking:
        events = ", ".join(c.event.name for c in result.blocking)
        raise MergeRefused(
            "Both swimmers are entered in the same event, and both entries have "
            f"history: {events}. These can't be merged."
        )

    # Event entries. An empty duplicate entry is removed; the rest move.
    for conflict in result.conflicts:
        conflict.remove.delete()
    EventEntry.objects.filter(swimmer=drop).update(swimmer=keep)

    # Group memberships: move, or combine notes where both are in the group.
    for membership in GroupMembership.objects.filter(swimmer=drop):
        existing = GroupMembership.objects.filter(swimmer=keep, group=membership.group).first()
        if existing is None:
            membership.swimmer = keep
            membership.save(update_fields=["swimmer"])
        else:
            existing.notes = _combined_notes(existing.notes, membership.notes)
            existing.save(update_fields=["notes"])
            membership.delete()

    # Personal bands follow the person; each move is recorded (REQ-WRB-12).
    for band in Wristband.objects.filter(allocated_swimmer=drop):
        band.allocated_swimmer = keep
        band.save(update_fields=["allocated_swimmer", "updated_at"])
        BandChange.objects.create(
            band=band,
            change=BandChange.Change.ALLOCATED,
            old_swimmer=drop,
            new_swimmer=keep,
            old_value=band.status,
            new_value=band.status,
            changed_by=user,
        )

    # The history of shared details moves (bulk update: these rows are otherwise
    # append-only, and only their swimmer changes).
    SwimmerChange.objects.filter(swimmer=drop).update(swimmer=keep)
    if drop.only_my_groups and not keep.only_my_groups:
        SwimmerChange.objects.create(
            swimmer=keep,
            field="only_my_groups",
            old_value="False",
            new_value="True",
            changed_by=user,
        )
        keep.only_my_groups = True
        keep.save(update_fields=["only_my_groups", "updated_at"])
    SwimmerChange.objects.create(
        swimmer=keep, field=MERGED_FIELD, old_value="", new_value=str(drop.pk), changed_by=user
    )

    # The stub: no personal details, hidden everywhere.
    for name, value in anonymised_details(drop.pk).items():
        setattr(drop, name, value)
    drop.first_name = "Merged"
    drop.last_name = f"into swimmer {keep.pk}"
    drop.merged_into = keep
    drop.anonymised_at = timezone.now()
    drop.anonymised_by = user
    drop.save()
    return keep
