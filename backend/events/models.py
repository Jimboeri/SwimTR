"""Events, phases and event entries (spec §4, §6)."""

import secrets

from django.conf import settings
from django.db import models
from django.db.models import Q

from registry.models import SwimGroup, Swimmer, Wristband

USER = settings.AUTH_USER_MODEL


def new_pairing_secret() -> str:
    return secrets.token_urlsafe(24)


def _who(related_name: str = "+"):
    """FK to the user who did something (REQ-ROL-04)."""
    return models.ForeignKey(
        USER, null=True, blank=True, on_delete=models.SET_NULL, related_name=related_name
    )


class Event(models.Model):
    class Mode(models.TextChoices):
        SINGLE_TAG_IN = "single_tag_in", "Single-leg, tag-in required"  # REQ-EVT-01
        SINGLE_AUTO = "single_auto", "Single-leg, mass start"  # REQ-EVT-02
        MULTI_LEG = "multi_leg", "Multi-leg"  # REQ-EVT-03

    class State(models.TextChoices):
        DRAFT = "draft", "Draft"
        OPEN = "open", "Open"
        RUNNING = "running", "Running"
        CLOSED = "closed", "Closed"

    group = models.ForeignKey(SwimGroup, on_delete=models.PROTECT, related_name="events")
    name = models.CharField(max_length=200)
    date = models.DateField()
    site = models.CharField("location", max_length=200, blank=True)
    mode = models.CharField(max_length=20, choices=Mode.choices)
    state = models.CharField(max_length=10, choices=State.choices, default=State.DRAFT)

    created_at = models.DateTimeField(auto_now_add=True)
    created_by = _who()
    opened_at = models.DateTimeField(null=True, blank=True)
    opened_by = _who()
    started_at = models.DateTimeField(null=True, blank=True)
    started_by = _who()
    # When a phone starts the event there is no user; record the device (REQ-ROL-04).
    started_by_device = models.ForeignKey(
        "tagging.Device", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = _who()
    # Written acknowledgements given at close (REQ-EVT-09/10), recorded with closed_by
    # and closed_at. Blank when nothing needed acknowledging.
    close_not_safe_reason = models.TextField(blank=True)
    close_phones_reason = models.TextField(blank=True)
    # In the event's QR code (REQ-DEV-02). Kept readable because the QR page shows it
    # again; regenerate it if a photo of the QR leaks (REQ-SEC-05).
    pairing_secret = models.CharField(max_length=64, default=new_pairing_secret, editable=False)

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [
            # REQ-EVT-07: at most one Open or Running event per group.
            models.UniqueConstraint(
                fields=["group"],
                condition=Q(state__in=["open", "running"]),
                name="event_one_live_per_group",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.date})"

    @property
    def accepts_devices(self) -> bool:
        """Devices can pair and use the API only while Open or Running
        (REQ-EVT-04, REQ-EVT-11, REQ-SEC-04/05)."""
        return self.state in (self.State.OPEN, self.State.RUNNING)

    def pairing_secret_matches(self, candidate: str) -> bool:
        return secrets.compare_digest(self.pairing_secret.encode(), str(candidate).encode())

    def regenerate_pairing_secret(self) -> None:
        """REQ-SEC-05. Devices already paired keep working; new pairings need the new QR."""
        self.pairing_secret = new_pairing_secret()
        self.save(update_fields=["pairing_secret"])

    @property
    def is_multi_leg(self) -> bool:
        return self.mode == self.Mode.MULTI_LEG

    @property
    def current_phase(self) -> "Phase | None":
        return self.phases.order_by("-number").first()


class Phase(models.Model):
    """A swim phase of a multi-leg event. Lightweight: no per-leg live tracking."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="phases")
    number = models.PositiveSmallIntegerField()
    started_at = models.DateTimeField()
    started_by = _who()
    started_by_device = models.ForeignKey(
        "tagging.Device", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["event", "number"]
        constraints = [
            models.UniqueConstraint(fields=["event", "number"], name="phase_number_unique"),
            models.CheckConstraint(name="phase_number_positive", condition=Q(number__gte=1)),
        ]

    def __str__(self) -> str:
        return f"{self.event} – phase {self.number}"


class EventEntry(models.Model):
    """A swimmer entered in one event."""

    # §8.3: confirmed safe only when Out or Waiting to start AND not flagged. Everything
    # else (in the water, or any flag) is not confirmed safe. Use in queries.
    CONFIRMED_SAFE = Q(status__in=["out", "not_expected"], needs_review=False)
    # Still holds its pool band: handed out, not collected and not marked lost.
    HOLDS_POOL_BAND = Q(
        pool_band__isnull=False, band_collected_at__isnull=True, band_lost_at__isnull=True
    )

    class Status(models.TextChoices):
        NOT_EXPECTED = "not_expected", "Waiting to start"
        IN_WATER = "in_water", "In the water"
        OUT = "out", "Out"

    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="entries")
    swimmer = models.ForeignKey(Swimmer, on_delete=models.PROTECT, related_name="entries")
    # Pool band handed out for this event (REQ-REG-05). Personal bands need no entry field:
    # they identify the swimmer in any event (REQ-REG-06).
    pool_band = models.ForeignKey(
        Wristband, null=True, blank=True, on_delete=models.PROTECT, related_name="entries"
    )
    band_collected_at = models.DateTimeField(null=True, blank=True)
    band_collected_by = _who()
    # Pool band marked lost (REQ-WRB-07): the hand-out ends, so the band can be handed
    # out again if it is found. Who marked it is in the band's BandChange history.
    band_lost_at = models.DateTimeField(null=True, blank=True)
    # REQ-REG-08: inactive = did not start; excluded from counts and mass start.
    active = models.BooleanField(default=True)
    # Cached result of the status engine (spec §8, cards P2-06/07); TagEvents are the truth.
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.NOT_EXPECTED)
    needs_review = models.BooleanField(default=False)
    # Cached too: when the swimmer last went into the water, while they are in it
    # (REQ-MON-02). Null when not in the water.
    in_water_since = models.DateTimeField(null=True, blank=True)
    added_at = models.DateTimeField(auto_now_add=True)
    added_by = _who()
    # REQ-TAG-07: set when a tag-in with a group member's personal band entered the
    # swimmer at the waterside; added_by (an organizer) is then empty.
    added_by_device = models.ForeignKey(
        "tagging.Device",
        null=True,
        blank=True,
        editable=False,
        on_delete=models.PROTECT,
        related_name="entries_added",
    )

    class Meta:
        verbose_name_plural = "event entries"
        constraints = [
            models.UniqueConstraint(fields=["event", "swimmer"], name="entry_swimmer_once"),
            # REQ-REG-05 / REQ-WRB-04: an uncollected pool band is on one entry only,
            # in this event or any other.
            models.UniqueConstraint(
                fields=["pool_band"],
                condition=Q(
                    pool_band__isnull=False,
                    band_collected_at__isnull=True,
                    band_lost_at__isnull=True,
                ),
                name="entry_pool_band_uncollected_once",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.swimmer} in {self.event}"

    @property
    def holds_pool_band(self) -> bool:
        """Must agree with HOLDS_POOL_BAND."""
        return (
            self.pool_band_id is not None
            and self.band_collected_at is None
            and self.band_lost_at is None
        )

    @property
    def is_confirmed_safe(self) -> bool:
        """§8.3. Must agree with CONFIRMED_SAFE."""
        return self.status in (self.Status.OUT, self.Status.NOT_EXPECTED) and not self.needs_review


class EntryActiveChange(models.Model):
    """Who marked an entry active or "did not start", and when (REQ-REG-08, REQ-ROL-04).

    Append-only, like TagEvents and Reviews: never edited or deleted (model check and
    database trigger). Marking an in-water swimmer "did not start" makes them count as
    safe, so it needs a reason (P4-05a).
    """

    entry = models.ForeignKey(EventEntry, on_delete=models.PROTECT, related_name="active_changes")
    active = models.BooleanField()
    # The entry's status at the time, before the change.
    previous_status = models.CharField(max_length=15, choices=EventEntry.Status.choices)
    reason = models.TextField(blank=True)
    changed_by = _who()
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["entry", "changed_at", "id"]
        constraints = [
            models.CheckConstraint(
                name="entry_active_change_reason_when_in_water",
                condition=Q(active=True) | ~Q(previous_status="in_water") | ~Q(reason=""),
            ),
        ]

    def __str__(self) -> str:
        what = "active" if self.active else "did not start"
        return f"{self.entry} marked {what}"

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise ValueError("EntryActiveChange records are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("EntryActiveChange records are append-only.")


class NotSafeAtClose(models.Model):
    """A swimmer who was not confirmed safe when the event closed, acknowledged by the
    organizer who closed it (REQ-EVT-09, REQ-RPT-01). A snapshot: later post-close
    reviews don't change it.

    Append-only, like TagEvents and Reviews (model check and database trigger).
    """

    entry = models.OneToOneField(
        EventEntry, on_delete=models.PROTECT, related_name="not_safe_at_close"
    )
    status = models.CharField(max_length=15, choices=EventEntry.Status.choices)
    needs_review = models.BooleanField()
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["entry__event", "id"]
        verbose_name_plural = "not safe at close"

    def __str__(self) -> str:
        return f"{self.entry} not confirmed safe at close"

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise ValueError("NotSafeAtClose records are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("NotSafeAtClose records are append-only.")
