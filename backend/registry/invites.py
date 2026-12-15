"""Organizer invites (REQ-ROL-05/06). There is no public sign-up: every organizer
joins a group through a one-time link that SwimTR shows to whoever created it."""

import datetime
import hashlib
import secrets

from django.db import transaction
from django.utils import timezone

from notifications.email import send_email

from .models import OrganizerInvite, SwimGroup


class InviteNotUsable(Exception):
    pass


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def create_invite(group: SwimGroup, created_by, email: str = "") -> tuple[OrganizerInvite, str]:
    """Return the invite and its raw token. The token is not stored: show it once."""
    raw = secrets.token_urlsafe(32)
    invite = OrganizerInvite.objects.create(
        group=group,
        token_hash=_hash(raw),
        email=email,
        created_by=created_by,
        expires_at=timezone.now() + datetime.timedelta(days=OrganizerInvite.VALID_FOR_DAYS),
    )
    return invite, raw


def find_invite(raw: str) -> OrganizerInvite | None:
    return OrganizerInvite.objects.select_related("group").filter(token_hash=_hash(raw)).first()


@transaction.atomic
def accept_invite(invite: OrganizerInvite, user) -> OrganizerInvite:
    """Make the user an organizer of the invite's group. Works once."""
    invite = OrganizerInvite.objects.select_for_update().get(pk=invite.pk)
    if not invite.is_usable:
        raise InviteNotUsable(f"This invite is {invite.status}.")
    invite.group.organizers.add(user)
    invite.accepted_by = user
    invite.accepted_at = timezone.now()
    invite.save(update_fields=["accepted_by", "accepted_at"])
    return invite


@transaction.atomic
def cancel_invite(invite: OrganizerInvite, user) -> OrganizerInvite:
    invite = OrganizerInvite.objects.select_for_update().get(pk=invite.pk)
    if invite.is_usable:
        invite.cancelled_by = user
        invite.cancelled_at = timezone.now()
        invite.save(update_fields=["cancelled_by", "cancelled_at"])
    return invite


def send_invite_email(
    invite: OrganizerInvite, link: str, *, name: str, reason: str, sent_by
) -> bool:
    """Email the invite link and a getting-started guide to invite.email."""
    return send_email(
        "invite",
        invite.email,
        "invite",
        {"name": name, "group": invite.group, "link": link, "invite": invite},
        reason=reason,
        sent_by=sent_by,
    )
