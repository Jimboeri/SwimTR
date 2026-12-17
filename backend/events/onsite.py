"""On-site registration on the day: one screen, under a minute (REQ-REG-04, P4-07).

A late arrival is created (after the match check, REQ-REG-13) or picked from the
matches, joins the event's group, is entered in the event and, optionally, gets a
pool band. All in one transaction: if the band is refused, nothing is saved, so the
organizer fixes the band and submits again without a half-registered swimmer.
"""

from django.db import transaction

from registry.models import Swimmer
from registry.services import add_existing_swimmer, register_swimmer

from .entries import _check, add_swimmers
from .models import Event, EventEntry
from .pool_bands import hand_out_pool_band


@transaction.atomic
def register_on_site(
    user,
    event: Event,
    *,
    swimmer: Swimmer | None = None,
    details: dict | None = None,
    notes: str = "",
    band_code: str = "",
    band_id: int | None = None,
):
    """Register an existing `swimmer`, or a new one from `details`, for the event.
    Returns (entry, pool band or None). Raises EntryChangeRefused (closed event,
    band refused) or PermissionDenied (REQ-REG-17), saving nothing."""
    _check(user, event)
    if swimmer is not None:
        add_existing_swimmer(user, event.group, swimmer, notes=notes)
    else:
        swimmer = register_swimmer(user, event.group, notes=notes, **(details or {}))
    added = add_swimmers(user, event, [swimmer])
    entry = added[0] if added else EventEntry.objects.get(event=event, swimmer=swimmer)
    band = None
    if band_code.strip() or band_id is not None:
        band = hand_out_pool_band(user, entry, code=band_code, band_id=band_id)
        entry.refresh_from_db()
    return entry, band
