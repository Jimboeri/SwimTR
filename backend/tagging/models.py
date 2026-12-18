"""Tagging devices, scans (TagEvents) and reviews (spec §4, §7, §9).

TagEvent and Review are the safety audit trail: append-only. This is enforced here
and, independently, by database triggers (migration 0002), so not even a bulk
queryset update or raw SQL can change history.
"""

import hashlib
import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from events.models import Event, EventEntry, Phase
from registry.tag_uid import MAX_LENGTH, normalise_tag_uid, validate_tag_uid


class AppendOnlyError(Exception):
    """Raised on any attempt to change or delete an append-only record."""


class AppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise AppendOnlyError(f"{self.model.__name__} records are append-only.")

    def delete(self):
        raise AppendOnlyError(f"{self.model.__name__} records are append-only.")


class AppendOnlyModel(models.Model):
    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise AppendOnlyError(f"{type(self).__name__} records are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AppendOnlyError(f"{type(self).__name__} records are append-only.")


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode()).hexdigest()


class Device(models.Model):
    """A phone paired to one event (REQ-DEV-02/03). Pairing itself is card P3-01."""

    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="devices")
    label = models.CharField(max_length=50, help_text='e.g. "Exit 1"')
    # Only a hash is stored; the raw token is shown to the phone once at pairing.
    token_hash = models.CharField(max_length=64, unique=True)
    paired_at = models.DateTimeField(auto_now_add=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    # Server time minus device time, measured at the last sync (REQ-OFF-05).
    clock_offset_ms = models.BigIntegerField(null=True, blank=True)
    # Scans still waiting on the phone after its last sync, as the phone reported it
    # (REQ-MON-05). None: the phone hasn't said.
    unsent_scans = models.PositiveIntegerField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["event", "label"]

    def __str__(self) -> str:
        return f"{self.label} ({self.event})"

    @classmethod
    def new_token(cls) -> tuple[str, str]:
        """Return (raw token for the phone, hash to store)."""
        raw = secrets.token_urlsafe(32)
        return raw, hash_token(raw)

    def token_matches(self, raw_token: str) -> bool:
        return secrets.compare_digest(self.token_hash, hash_token(raw_token))

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None


class TagEvent(AppendOnlyModel):
    """One scan from a device (REQ-TAG-03). Never updated or deleted.

    `outcome` records only how the tag resolved when the scan arrived. Whether a scan
    was a duplicate or an anomaly depends on the order of all scans and is calculated
    by the status engine (spec §8, REQ-STA-10), not stored here.
    """

    class Action(models.TextChoices):
        TAG_IN = "in", "Tag-in"
        TAG_OUT = "out", "Tag-out"
        COLLECT = "collect", "Collect band"  # REQ-TAG-06

    class Outcome(models.TextChoices):
        MATCHED = "matched", "Matched a swimmer"
        UNKNOWN_BAND = "unknown_band", "Unknown band"  # REQ-TAG-04
        INACTIVE_BAND = "inactive_band", "Lost or retired band"  # REQ-WRB-08

    # Generated on the phone; a resent scan is ignored (REQ-OFF-04).
    scan_uuid = models.UUIDField(unique=True)
    device = models.ForeignKey(Device, on_delete=models.PROTECT, related_name="tag_events")
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="tag_events")
    tag_uid = models.CharField(max_length=MAX_LENGTH, validators=[validate_tag_uid])
    # The entry the tag resolved to at scan time (REQ-REG-07); null for unknown bands.
    entry = models.ForeignKey(
        EventEntry, null=True, blank=True, on_delete=models.PROTECT, related_name="tag_events"
    )
    action = models.CharField(max_length=10, choices=Action.choices)
    outcome = models.CharField(max_length=15, choices=Outcome.choices)
    device_time = models.DateTimeField()
    server_time = models.DateTimeField(auto_now_add=True)
    # The device's clock offset (server minus device) at the sync that delivered this
    # scan. Stored per scan so later syncs never reorder old history (REQ-OFF-05,
    # REQ-STA-10). Null means no correction.
    clock_offset_ms = models.BigIntegerField(null=True, blank=True)
    phase = models.ForeignKey(
        Phase, null=True, blank=True, on_delete=models.PROTECT, related_name="tag_events"
    )

    class Meta:
        ordering = ["event", "device_time", "id"]
        indexes = [models.Index(fields=["event", "device_time"])]
        constraints = [
            models.CheckConstraint(
                name="tagevent_matched_has_entry",
                condition=~Q(outcome="matched") | Q(entry__isnull=False),
            ),
            models.CheckConstraint(
                name="tagevent_unknown_has_no_entry",
                condition=~Q(outcome="unknown_band") | Q(entry__isnull=True),
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_action_display()} {self.tag_uid} @ {self.device_time}"

    def save(self, *args, **kwargs):
        self.tag_uid = normalise_tag_uid(self.tag_uid)
        self._check_same_event()
        super().save(*args, **kwargs)

    def _check_same_event(self) -> None:
        for name in ("device", "entry", "phase"):
            related = getattr(self, name)
            if related is not None and related.event_id != self.event_id:
                raise ValidationError(f"TagEvent {name} belongs to a different event.")


class Review(AppendOnlyModel):
    """An organizer's correction of an entry's status (REQ-REV-02/03). Never edited."""

    Status = EventEntry.Status

    entry = models.ForeignKey(EventEntry, on_delete=models.PROTECT, related_name="reviews")
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    previous_status = models.CharField(max_length=15, choices=Status.choices)
    previous_needs_review = models.BooleanField()
    new_status = models.CharField(max_length=15, choices=Status.choices)
    reason = models.TextField()
    # REQ-EVT-11: corrections after the event closed are marked.
    post_close = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["entry", "created_at", "id"]
        constraints = [
            models.CheckConstraint(name="review_reason_required", condition=~Q(reason="")),
        ]

    def __str__(self) -> str:
        return f"Review of {self.entry}: {self.previous_status} → {self.new_status}"
