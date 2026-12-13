"""Changes to registry data that must be checked and recorded."""

from django.core.exceptions import PermissionDenied
from django.db import transaction

from .models import Swimmer, SwimmerChange
from .visibility import can_edit_shared_details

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
