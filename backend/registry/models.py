"""Swim groups, the shared swimmer register, and wristbands (spec §3.1, §4, §5)."""

from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .tag_uid import MAX_LENGTH, normalise_tag_uid, validate_tag_uid


class SwimGroup(models.Model):
    """A club or organization that runs swim events."""

    name = models.CharField(max_length=200, unique=True)
    default_site = models.CharField("default location", max_length=200, blank=True)
    # Repeat taps within this many seconds on the same phone are duplicate reads (§8.2).
    duplicate_window_seconds = models.PositiveSmallIntegerField(default=30)
    # REQ-ROL-01: a group has one or more organizers; an organizer can be in several groups.
    organizers = models.ManyToManyField(
        settings.AUTH_USER_MODEL, related_name="swim_groups", blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Swimmer(models.Model):
    """One shared record per person, used by every group they swim with (spec §5.1).

    The primary key is the SwimTR swimmer ID. Group-specific notes live on
    GroupMembership.
    """

    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    # Required; not unique, as families share an address and a junior may use a
    # parent's. Used only to contact the swimmer about their events (REQ-PRV-07).
    email = models.EmailField()
    emergency_contact_name = models.CharField(max_length=200)
    emergency_contact_phone = models.CharField(max_length=30)
    # Full date of birth is deliberately not collected (REQ-PRV-01).
    birth_month = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(12)]
    )
    birth_year = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1900), MaxValueValidator(2100)]
    )
    # On the swimmer's request: hidden from other groups' search and match check
    # (REQ-REG-17). Groups they already belong to are unaffected.
    only_my_groups = models.BooleanField(default=False)
    # Set when a super user anonymises the swimmer on request (REQ-PRV-04): personal
    # details are gone and only the swimmer ID remains for event records.
    anonymised_at = models.DateTimeField(null=True, blank=True, editable=False)
    anonymised_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        editable=False,
    )
    # Set when a super user merged this duplicate into another record (REQ-REG-15).
    # The stub keeps its ID for history that can't be changed (BandChange); its
    # personal details are cleared and anonymised_at is set, so it is hidden too.
    merged_into = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="merged_from",
        editable=False,
    )
    groups = models.ManyToManyField(SwimGroup, through="GroupMembership", related_name="swimmers")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["last_name", "first_name"]
        indexes = [models.Index(fields=["last_name", "first_name"])]
        constraints = [
            models.CheckConstraint(name="swimmer_email_required", condition=~Q(email="")),
            models.CheckConstraint(
                name="swimmer_birth_month_needs_year",
                condition=Q(birth_month__isnull=True) | Q(birth_year__isnull=False),
            ),
            models.CheckConstraint(
                name="swimmer_birth_month_range",
                condition=Q(birth_month__isnull=True) | Q(birth_month__gte=1, birth_month__lte=12),
            ),
        ]

    def __str__(self) -> str:
        return self.full_name

    def save(self, *args, **kwargs):
        self.email = self.email.strip()
        super().save(*args, **kwargs)

    @property
    def is_anonymised(self) -> bool:
        return self.anonymised_at is not None

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def phone_last3(self) -> str:
        """Last 3 digits of the emergency contact phone, for search results (REQ-REG-11)."""
        digits = "".join(ch for ch in self.emergency_contact_phone if ch.isdigit())
        return digits[-3:]


class GroupMembership(models.Model):
    """Links a swimmer to a group they swim with."""

    swimmer = models.ForeignKey(Swimmer, on_delete=models.CASCADE, related_name="memberships")
    group = models.ForeignKey(SwimGroup, on_delete=models.CASCADE, related_name="memberships")
    # Visible only to this group's organizers.
    notes = models.TextField(blank=True)
    added_at = models.DateTimeField(auto_now_add=True)
    # REQ-ROL-04: record which organizer made registration changes.
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["swimmer", "group"], name="membership_unique"),
        ]

    def __str__(self) -> str:
        return f"{self.swimmer} in {self.group}"


class Wristband(models.Model):
    """An NFC band owned by the group that issued it (spec §5.3)."""

    class Kind(models.TextChoices):
        PERSONAL = "personal", "Personal"
        LOAN = "loan", "Loan"

    class Status(models.TextChoices):
        AVAILABLE = "available", "Available"
        ALLOCATED = "allocated", "Allocated (personal)"
        HANDED_OUT = "handed_out", "Handed out (loan)"
        LOST = "lost", "Lost"
        RETIRED = "retired", "Retired"

    # REQ-WRB-11: a band always stays with the group that issued it.
    issuing_group = models.ForeignKey(
        SwimGroup, on_delete=models.PROTECT, related_name="wristbands"
    )
    tag_uid = models.CharField(max_length=MAX_LENGTH, unique=True, validators=[validate_tag_uid])
    label = models.CharField(max_length=50, blank=True, help_text="Number printed on the band")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.LOAN)
    # Personal bands only; a swimmer can have several (REQ-WRB-10).
    allocated_swimmer = models.ForeignKey(
        Swimmer,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="personal_bands",
    )
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.AVAILABLE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["issuing_group", "label"]
        constraints = [
            models.CheckConstraint(
                name="wristband_loan_has_no_swimmer",
                condition=Q(kind="personal") | Q(allocated_swimmer__isnull=True),
            ),
            models.CheckConstraint(
                name="wristband_allocated_is_personal_with_swimmer",
                condition=~Q(status="allocated")
                | Q(kind="personal", allocated_swimmer__isnull=False),
            ),
            models.CheckConstraint(
                name="wristband_available_has_no_swimmer",
                condition=~Q(status="available") | Q(allocated_swimmer__isnull=True),
            ),
            models.CheckConstraint(
                name="wristband_handed_out_is_loan",
                condition=~Q(status="handed_out") | Q(kind="loan"),
            ),
        ]

    def __str__(self) -> str:
        return self.label or self.tag_uid

    def save(self, *args, **kwargs):
        # Normalise on every save so all input paths store the same form (CLAUDE.md).
        self.tag_uid = normalise_tag_uid(self.tag_uid)
        super().save(*args, **kwargs)

    def clean_fields(self, exclude=None):
        # Forms (admin, organizer UI) validate before saving: normalise first so typed
        # input like "04:a2:3b:1c" is accepted. Bad input is reported by the validator.
        if self.tag_uid and not (exclude and "tag_uid" in exclude):
            try:
                self.tag_uid = normalise_tag_uid(self.tag_uid)
            except ValidationError:
                pass
        super().clean_fields(exclude=exclude)

    @property
    def identifies_swimmer(self) -> bool:
        """Whether a tap with this band counts as its personal swimmer (REQ-REG-06)."""
        return (
            self.kind == self.Kind.PERSONAL
            and self.allocated_swimmer_id is not None
            and self.status == self.Status.ALLOCATED
        )


class SwimmerChange(models.Model):
    """Append-only history of changes to a swimmer's shared details (REQ-REG-14).

    Written by registry.services.update_swimmer_details; never edited or deleted.
    """

    swimmer = models.ForeignKey(Swimmer, on_delete=models.CASCADE, related_name="changes")
    field = models.CharField(max_length=50)
    old_value = models.CharField(max_length=200, blank=True)
    new_value = models.CharField(max_length=200, blank=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-changed_at", "-id"]

    def __str__(self) -> str:
        return f"{self.swimmer}: {self.field} changed"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("SwimmerChange records are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("SwimmerChange records are append-only.")


class BandChange(models.Model):
    """Who added or changed a band, and when (REQ-ROL-04, REQ-WRB-12).

    Append-only, like SwimmerChange: never edited or deleted (model check and database
    trigger). Written by registry.bands. Reallocating a personal band changes which
    swimmer a tap counts as, so the record matters for safety reviews (P4-06e).
    """

    class Change(models.TextChoices):
        ADDED = "added", "Added"
        ALLOCATED = "allocated", "Allocated"
        TAKEN_BACK = "taken_back", "Taken back"
        KIND = "kind", "Kind changed"
        STATUS = "status", "Status changed"
        # Loan bands in an event (P4-06a); new_swimmer / old_swimmer is who had it.
        HANDED_OUT = "handed_out", "Handed out"
        HANDED_BACK = "handed_back", "Hand-out undone"
        COLLECTED = "collected", "Collected"

    band = models.ForeignKey(Wristband, on_delete=models.PROTECT, related_name="changes")
    change = models.CharField(max_length=12, choices=Change.choices)
    old_swimmer = models.ForeignKey(
        Swimmer, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    new_swimmer = models.ForeignKey(
        Swimmer, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    # Kind or status before and after, where that is what changed.
    old_value = models.CharField(max_length=20, blank=True)
    new_value = models.CharField(max_length=20, blank=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["band", "-changed_at", "-id"]

    def __str__(self) -> str:
        return f"{self.band}: {self.get_change_display()}"

    def save(self, *args, **kwargs):
        if self.pk is not None and not self._state.adding:
            raise ValueError("BandChange records are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("BandChange records are append-only.")

    # Kind values stored before "pool band" was renamed "loan band" (P4-21b). The records
    # are append-only, so they keep the old value; pages show the current name.
    RENAMED_VALUES = {"pool": "loan"}

    @property
    def old_shown(self) -> str:
        return self.RENAMED_VALUES.get(self.old_value, self.old_value)

    @property
    def new_shown(self) -> str:
        return self.RENAMED_VALUES.get(self.new_value, self.new_value)


class OrganizerInvite(models.Model):
    """A one-time link that makes someone an organizer of a group (REQ-ROL-05/06).

    Only a hash of the token is stored; the link is shown once when it is created.
    Created and managed through registry.invites.
    """

    VALID_FOR_DAYS = 7

    group = models.ForeignKey(SwimGroup, on_delete=models.CASCADE, related_name="invites")
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    email = models.EmailField(blank=True, help_text="Who the link was emailed to, if anyone.")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    accepted_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Invite to {self.group} ({self.status})"

    @property
    def status(self) -> str:
        if self.accepted_at:
            return "accepted"
        if self.cancelled_at:
            return "cancelled"
        if self.expires_at <= timezone.now():
            return "expired"
        return "pending"

    @property
    def is_usable(self) -> bool:
        return self.status == "pending"

    @classmethod
    def pending_q(cls) -> Q:
        return Q(accepted_at__isnull=True, cancelled_at__isnull=True, expires_at__gt=timezone.now())


class OrganizerRemoval(models.Model):
    """Someone stopped being an organizer of a group (REQ-ROL-07). Leaving is a
    removal by the organizer themselves."""

    group = models.ForeignKey(SwimGroup, on_delete=models.CASCADE, related_name="+")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    removed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-removed_at"]

    def __str__(self) -> str:
        how = "left" if self.removed_by_id == self.user_id else f"removed by {self.removed_by}"
        return f"{self.user} {how} {self.group}"

    @property
    def is_leave(self) -> bool:
        return self.removed_by_id == self.user_id


class AccessRequestQuerySet(models.QuerySet):
    KEEP_FOR = timedelta(days=90)

    def expired(self, now=None):
        """Approved or declined more than 90 days ago (REQ-PRV-08)."""
        cutoff = (now or timezone.now()) - self.KEEP_FOR
        return self.exclude(status="pending").filter(decided_at__lt=cutoff)


class AccessRequest(models.Model):
    """Someone asking to become an organizer (REQ-ROL-10).

    Holds personal details of people who aren't organizers yet, so it is deleted
    90 days after it is approved or declined (REQ-PRV-08, P4-01e).
    """

    class GroupKind(models.TextChoices):
        NEW = "new", "A new group, not on SwimTR yet"
        EXISTING = "existing", "A group already on SwimTR"

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for review"
        APPROVED = "approved", "Approved"
        DECLINED = "declined", "Declined"

    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    name = models.CharField("your name", max_length=150)
    email = models.EmailField("your email")
    phone = models.CharField("phone (optional)", max_length=40, blank=True)
    group_name = models.CharField("swim group or club", max_length=150)
    group_kind = models.CharField(
        "is the group already on SwimTR?", max_length=10, choices=GroupKind.choices
    )
    message = models.TextField(
        "about your events",
        max_length=2000,
        help_text="Where and how often you run swims, and anything else that helps.",
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    decision_note = models.TextField(
        blank=True, help_text="Reason for declining, emailed to the requester."
    )
    group = models.ForeignKey(
        SwimGroup,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="The group the requester was invited to.",
    )
    invite = models.OneToOneField(
        OrganizerInvite, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    objects = AccessRequestQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.name} for {self.group_name} ({self.get_status_display()})"

    @property
    def is_pending(self) -> bool:
        return self.status == self.Status.PENDING
