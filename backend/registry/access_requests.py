"""Access requests from would-be organizers (REQ-ROL-10)."""

from dataclasses import dataclass

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from notifications.email import send_email

from .invites import create_invite
from .models import AccessRequest, SwimGroup


@dataclass(frozen=True)
class Notified:
    administrator: bool
    requester: bool


def administrator_addresses() -> list[str]:
    """The SwimTR administrator's address from settings, or else every active super
    user's, so a request never goes unseen just because the setting is blank."""
    if settings.SWIMTR_ADMIN_EMAIL:
        return [settings.SWIMTR_ADMIN_EMAIL]
    users = get_user_model().objects.filter(is_active=True, is_superuser=True).exclude(email="")
    return sorted(set(users.values_list("email", flat=True)))


def notify_access_request(request: AccessRequest, review_url: str) -> Notified:
    """Email the administrator the details and the requester a confirmation.

    The request is already stored, so a failed email loses nothing: it is still in
    admin (REQ-EML-03).
    """
    administrator = send_email(
        "access_request",
        administrator_addresses(),
        "access_request_admin",
        {"request": request, "review_url": review_url},
        reason="you are a SwimTR administrator.",
        reply_to=request.email,
    )
    requester = send_email(
        "access_request_received",
        request.email,
        "access_request_received",
        {"request": request, "admin_name": settings.SWIMTR_ADMIN_NAME},
        reason="you asked for organizer access to SwimTR.",
    )
    return Notified(administrator=administrator, requester=requester)


class RequestAlreadyDecided(Exception):
    pass


def _lock_pending(request: AccessRequest) -> AccessRequest:
    locked = AccessRequest.objects.select_for_update().get(pk=request.pk)
    if not locked.is_pending:
        decided = f" by {locked.decided_by}" if locked.decided_by else ""
        raise RequestAlreadyDecided(
            f"This request was already {locked.get_status_display().lower()}{decided}."
        )
    return locked


@transaction.atomic
def approve_access_request(
    request: AccessRequest, user, *, group: SwimGroup | None = None, new_group_name: str = ""
) -> tuple[AccessRequest, str]:
    """Approve a request (REQ-ROL-05): use `group`, or create one called
    `new_group_name`, and invite the requester. Returns the request and the raw
    invite token, which is not stored."""
    request = _lock_pending(request)
    if group is None:
        group = SwimGroup.objects.create(name=new_group_name.strip())
    invite, raw = create_invite(group, user, email=request.email)
    request.status = AccessRequest.Status.APPROVED
    request.decided_at = timezone.now()
    request.decided_by = user
    request.group = group
    request.invite = invite
    request.save(update_fields=["status", "decided_at", "decided_by", "group", "invite"])
    return request, raw


@transaction.atomic
def decline_access_request(request: AccessRequest, user, reason: str = "") -> AccessRequest:
    request = _lock_pending(request)
    request.status = AccessRequest.Status.DECLINED
    request.decided_at = timezone.now()
    request.decided_by = user
    request.decision_note = reason.strip()
    request.save(update_fields=["status", "decided_at", "decided_by", "decision_note"])
    return request


def email_invite(request: AccessRequest, link: str, user) -> bool:
    """Email the approved requester their invite and a getting-started guide."""
    return send_email(
        "invite",
        request.email,
        "invite",
        {"name": request.name, "group": request.group, "link": link, "invite": request.invite},
        reason="you asked for organizer access to SwimTR.",
        sent_by=user,
    )


def email_decline(request: AccessRequest, user) -> bool:
    return send_email(
        "access_request_declined",
        request.email,
        "access_request_declined",
        {"request": request, "admin_name": settings.SWIMTR_ADMIN_NAME},
        reason="you asked for organizer access to SwimTR.",
        reply_to=settings.SWIMTR_ADMIN_EMAIL or None,
        sent_by=user,
    )
