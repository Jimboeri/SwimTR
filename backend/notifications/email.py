"""Send SwimTR's plain-text emails (spec §3.2, REQ-EML-01 to 04).

Every email goes through `send_email`. It renders `email/<template>.txt` and
`email/<template>_subject.txt`, adds a footer that says why the recipient is getting
the email, and sends it from DEFAULT_FROM_EMAIL.

Sending never raises: callers get False back and must finish the action anyway,
showing the link or message so it can be passed on another way (REQ-EML-03).
Logs name the kind of email and the outcome only, never the address or content
(REQ-EML-04, REQ-PRV-05). The sent mail list in admin shows who was emailed and
the subject, never the body (REQ-EML-05).
"""

import logging
from collections.abc import Mapping, Sequence
from typing import Any

from django.conf import settings
from django.core.mail import EmailMessage
from django.template import Context
from django.template.loader import get_template

from .models import SentEmail

logger = logging.getLogger("swimtr.email")

SITE_NAME = "SwimTR"


def _render(name: str, context: Mapping[str, Any]) -> str:
    # Plain text: no HTML escaping, so names like "O'Brien & Co" come out as typed.
    template = get_template(name).template
    return template.render(Context(dict(context), autoescape=False))


def render_email(template: str, context: Mapping[str, Any], reason: str) -> tuple[str, str]:
    """Return (subject, body) for an email without sending it."""
    # SITE_NAME wins: Django's password reset context has its own site_name (the domain).
    full = {**context, "site_name": SITE_NAME, "reason": reason}
    subject = " ".join(_render(f"email/{template}_subject.txt", full).split())
    body = _render(f"email/{template}.txt", full).rstrip() + "\n"
    body += _render("email/_footer.txt", full)
    return subject, body


def send_email(
    kind: str,
    to: str | Sequence[str],
    template: str,
    context: Mapping[str, Any],
    *,
    reason: str,
    reply_to: str | None = None,
    sent_by: Any = None,
) -> bool:
    """Send one email. Returns True if the mail service accepted it.

    `kind` is a short label for logs (e.g. "access_request"). `reason` finishes
    the footer sentence "You are getting this email because ..." (REQ-EML-02).
    `sent_by` is the user whose action sent it, shown in the sent mail list.
    Every attempt is recorded as a SentEmail, without the body (REQ-EML-05).
    """
    recipients = [to] if isinstance(to, str) else list(to)
    recipients = [address.strip() for address in recipients if address and address.strip()]
    if not recipients:
        logger.warning("email not sent: kind=%s reason=no_recipient", kind)
        return False

    subject, body = render_email(template, context, reason)
    message = EmailMessage(
        subject=subject,
        body=body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=recipients,
        reply_to=[reply_to] if reply_to else None,
    )
    record = SentEmail(
        kind=kind,
        recipients=", ".join(recipients),
        subject=subject[:255],
        sent_by=sent_by if getattr(sent_by, "pk", None) else None,
    )
    try:
        message.send(fail_silently=False)
    except Exception as exc:  # noqa: BLE001 - any mail failure must not break the action
        # Only the exception type: SMTP error text can echo the address.
        record.status, record.error = SentEmail.Status.FAILED, type(exc).__name__[:100]
        record.save()
        logger.warning("email failed: kind=%s error=%s", kind, record.error)
        return False
    record.status = SentEmail.Status.SENT
    record.save()
    logger.info("email sent: kind=%s recipients=%d", kind, len(recipients))
    return True
