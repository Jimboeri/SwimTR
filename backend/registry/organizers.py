"""Managing a group's organizers (REQ-ROL-06/07)."""

from django.db import transaction

from .invites import create_invite, send_invite_email
from .models import OrganizerInvite, OrganizerRemoval, SwimGroup


class OrganizerChangeRefused(Exception):
    pass


def pending_invites(group: SwimGroup):
    return group.invites.filter(OrganizerInvite.pending_q()).select_related("created_by")


def invite_organizer(
    group: SwimGroup, by, link_for, email: str = ""
) -> tuple[OrganizerInvite, str, bool]:
    """Invite a co-organizer (REQ-ROL-06). `link_for(raw)` builds the absolute link.

    Returns the invite, the link, and whether it was emailed. Without an email
    address, or if sending fails, the caller shows the link once (REQ-EML-03).
    """
    invite, raw = create_invite(group, by, email=email.strip())
    link = link_for(raw)
    emailed = False
    if invite.email:
        inviter = by.get_full_name() or by.username
        emailed = send_invite_email(
            invite,
            link,
            name="",
            reason=f"{inviter} invited you to help organize {group.name} on SwimTR.",
            sent_by=by,
        )
    return invite, link, emailed


@transaction.atomic
def remove_organizer(group: SwimGroup, user, by) -> OrganizerRemoval:
    """Remove `user` from the group's organizers, or let them leave if `by` is
    `user`. A group always keeps at least one organizer (REQ-ROL-07)."""
    # Lock the group so two organizers can't remove each other at the same time.
    group = SwimGroup.objects.select_for_update().get(pk=group.pk)
    organizers = group.organizers.all()
    if not organizers.filter(pk=user.pk).exists():
        raise OrganizerChangeRefused(f"{user} is not an organizer of {group.name}.")
    if organizers.count() == 1:
        who = "You are" if user == by else f"{user} is"
        raise OrganizerChangeRefused(
            f"{who} the only organizer of {group.name}. Invite another organizer first."
        )
    group.organizers.remove(user)
    return OrganizerRemoval.objects.create(group=group, user=user, removed_by=by)
