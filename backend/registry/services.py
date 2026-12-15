"""Changes to registry data that must be checked and recorded."""

from django.core.exceptions import PermissionDenied
from django.db import transaction

from .models import GroupMembership, SwimGroup, Swimmer, SwimmerChange
from .visibility import can_edit_shared_details, can_find, can_manage_group

# Shared details any of the swimmer's groups may edit (REQ-REG-14).
SHARED_FIELDS = (
    "first_name",
    "last_name",
    "email",
    "emergency_contact_name",
    "emergency_contact_phone",
    "birth_month",
    "birth_year",
    "only_my_groups",  # REQ-REG-17
)


def _as_text(value) -> str:
    return "" if value is None else str(value)


@transaction.atomic
def update_swimmer_details(user, swimmer: Swimmer, **changes) -> list[SwimmerChange]:
    """Update a swimmer's shared details and record who changed what (REQ-REG-14).

    Only organizers of one of the swimmer's groups (or super users) may do this.
    Returns the change records created; unchanged fields are not recorded.
    """
    unknown = set(changes) - set(SHARED_FIELDS)
    if unknown:
        raise ValueError(f"Not shared swimmer details: {', '.join(sorted(unknown))}")
    if not can_edit_shared_details(user, swimmer):
        raise PermissionDenied("Only organizers of this swimmer's groups can edit them.")

    swimmer = Swimmer.objects.select_for_update().get(pk=swimmer.pk)
    pending = []
    for field, new in changes.items():
        old = getattr(swimmer, field)
        if old != new:
            setattr(swimmer, field, new)
            pending.append(
                SwimmerChange(
                    swimmer=swimmer,
                    field=field,
                    old_value=_as_text(old),
                    new_value=_as_text(new),
                    changed_by=user,
                )
            )
    if not pending:
        return []

    swimmer.full_clean()  # raises ValidationError, nothing is saved
    swimmer.save()
    for change in pending:
        change.save()
    return pending


def _check_group(user, group: SwimGroup) -> None:
    if not can_manage_group(user, group):
        raise PermissionDenied("Only organizers of this group can add swimmers to it.")


@transaction.atomic
def register_swimmer(
    user, group: SwimGroup, *, group_swimmer_id: str = "", notes: str = "", **details
) -> Swimmer:
    """Create a new swimmer in `group` (REQ-REG-01). Run the match check
    (possible_matches, REQ-REG-13) first: this always creates a new record."""
    _check_group(user, group)
    unknown = set(details) - set(SHARED_FIELDS)
    if unknown:
        raise ValueError(f"Not swimmer details: {', '.join(sorted(unknown))}")
    swimmer = Swimmer(**details)
    swimmer.full_clean()
    swimmer.save()
    GroupMembership.objects.create(
        swimmer=swimmer,
        group=group,
        group_swimmer_id=group_swimmer_id.strip(),
        notes=notes.strip(),
        added_by=user,
    )
    return swimmer


@transaction.atomic
def add_existing_swimmer(
    user, group: SwimGroup, swimmer: Swimmer, *, group_swimmer_id: str = "", notes: str = ""
) -> tuple[GroupMembership, bool]:
    """Add an existing swimmer to `group`, as picked from the match check or search
    (REQ-REG-13, REQ-REG-10). Returns the membership and whether it is new.

    Only swimmers the user could find may be added: someone who asked for "only my
    groups" can't be added by another group (REQ-REG-17).
    """
    _check_group(user, group)
    if not user.is_authenticated or not can_find(user, swimmer):
        raise PermissionDenied("This swimmer can't be added by your group.")
    return GroupMembership.objects.get_or_create(
        swimmer=swimmer,
        group=group,
        defaults={
            "group_swimmer_id": group_swimmer_id.strip(),
            "notes": notes.strip(),
            "added_by": user,
        },
    )
