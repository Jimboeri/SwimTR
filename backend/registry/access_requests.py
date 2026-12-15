"""Access requests from would-be organizers (REQ-ROL-10)."""

from dataclasses import dataclass

from django.conf import settings
from django.contrib.auth import get_user_model

from notifications.email import send_email

from .models import AccessRequest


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
