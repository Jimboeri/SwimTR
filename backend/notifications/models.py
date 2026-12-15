"""A record of each email SwimTR sends (REQ-EML-05)."""

from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

KEEP_FOR = timedelta(days=365)


class SentEmailQuerySet(models.QuerySet):
    def expired(self, now=None):
        """Records past the 12-month retention period (REQ-EML-05)."""
        return self.filter(created_at__lt=(now or timezone.now()) - KEEP_FOR)


class SentEmail(models.Model):
    """Who was emailed, what about, and whether it went.

    The body is deliberately not stored: it can hold invite or password-reset
    links, which are secrets (only their hashes are kept elsewhere).
    """

    class Status(models.TextChoices):
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    kind = models.CharField(max_length=50)
    recipients = models.TextField(help_text="Comma-separated addresses.")
    subject = models.CharField(max_length=255)
    status = models.CharField(max_length=10, choices=Status.choices)
    error = models.CharField(max_length=100, blank=True, help_text="Error type if sending failed.")
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="The person whose action sent the email, if any.",
    )

    objects = SentEmailQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "sent email"

    def __str__(self) -> str:
        return f"{self.kind} to {self.recipients} ({self.get_status_display()})"
