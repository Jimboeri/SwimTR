"""The event's pairing QR code (REQ-DEV-01/02, REQ-SEC-05, P4-08).

The QR holds a link the SwimTR app understands:

    swimtr://pair?v=1&server=<base URL>&event=<event id>&secret=<pairing secret>

`v` is the format version. The app posts event and secret to the server's
/api/v1/pair/ endpoint to get its device token (P3-01). The secret is only ever put
in the QR and never logged.
"""

from urllib.parse import urlencode

import segno
from django.core.exceptions import PermissionDenied
from django.db import transaction

from registry.visibility import can_manage_group

from .entries import EntryChangeRefused
from .models import Event

FORMAT_VERSION = 1


def pairing_uri(event: Event, server: str) -> str:
    """The text in the event's QR. `server` is the base URL phones reach, e.g.
    https://swimtr.example.org/"""
    query = urlencode(
        {"v": FORMAT_VERSION, "server": server, "event": event.pk, "secret": event.pairing_secret}
    )
    return f"swimtr://pair?{query}"


def qr_svg(text: str) -> str:
    """An inline SVG QR code. Medium error correction copes with a creased printout."""
    return segno.make(text, error="m", micro=False).svg_inline(scale=8, border=4)


@transaction.atomic
def regenerate(user, event: Event) -> Event:
    """New pairing secret, e.g. after a photo of the QR was shared (REQ-SEC-05).
    Phones already paired keep working; new phones need the new QR."""
    if not can_manage_group(user, event.group):
        raise PermissionDenied("Only organizers of this event's group can change its QR.")
    event = Event.objects.select_for_update().get(pk=event.pk)
    if event.state == Event.State.CLOSED:
        raise EntryChangeRefused(
            "The event is closed: its QR no longer pairs phones.", code="closed"
        )
    event.regenerate_pairing_secret()
    return event
