"""Anonymise a swimmer on request (REQ-PRV-04).

A super user removes the swimmer's personal details in every group. The swimmer
record stays, under its SwimTR swimmer ID, so event records (entries, tag events,
reviews, summaries) keep working (REQ-PRV-03). Free text that organizers typed in
event records (review and status-change reasons) is not changed.
"""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from events.models import Event

from . import bands
from .models import GroupMembership, Swimmer, SwimmerChange, Wristband

ANONYMISED_FIRST_NAME = "Anonymised"


class AnonymiseRefused(ValidationError):
    """The swimmer can't be anonymised now; nothing was changed."""


def anonymised_details(swimmer_id: int) -> dict:
    return {
        "first_name": ANONYMISED_FIRST_NAME,
        "last_name": f"swimmer {swimmer_id}",
        "email": f"anonymised-{swimmer_id}@anonymised.invalid",
        "emergency_contact_name": "",
        "emergency_contact_phone": "",
        "birth_month": None,
        "birth_year": None,
        "only_my_groups": True,
    }


def open_events(swimmer: Swimmer):
    """Events not yet closed that the swimmer is entered in."""
    return Event.objects.filter(entries__swimmer=swimmer).exclude(state=Event.State.CLOSED)


@transaction.atomic
def anonymise(user, swimmer: Swimmer) -> Swimmer:
    """Remove the swimmer's personal details everywhere. Super users only.

    Refused (AnonymiseRefused, nothing changed) while the swimmer is entered in an
    event that isn't closed: the emergency contact may still be needed (safety bias).
    """
    if not (user.is_active and user.is_superuser):
        raise PermissionDenied("Only a super user can anonymise a swimmer.")
    swimmer = Swimmer.objects.select_for_update().get(pk=swimmer.pk)
    if swimmer.is_anonymised:
        raise AnonymiseRefused("This swimmer is already anonymised.", code="done")
    pending = list(open_events(swimmer).distinct().values_list("name", flat=True))
    if pending:
        raise AnonymiseRefused(
            "The swimmer is entered in events that are not closed: "
            + ", ".join(pending)
            + ". Close those events, or remove the swimmer from them, first.",
            code="open_events",
        )

    # Personal bands go back to their issuing group, recorded in BandChange.
    for band in swimmer.personal_bands.filter(status=Wristband.Status.ALLOCATED):
        bands.unallocate(user, band)

    for field, value in anonymised_details(swimmer.pk).items():
        setattr(swimmer, field, value)
    swimmer.anonymised_at = timezone.now()
    swimmer.anonymised_by = user
    swimmer.save()

    GroupMembership.objects.filter(swimmer=swimmer).update(notes="")
    # The history of shared details held the old values. Blanking them is the one
    # permitted change to SwimmerChange records (REQ-PRV-04); the rows stay, so who
    # changed which field and when is kept.
    SwimmerChange.objects.filter(swimmer=swimmer).update(old_value="", new_value="")
    return swimmer
