"""Storing scans uploaded by a phone (REQ-TAG-03/04/07, REQ-OFF-04/05).

Each scan in a batch is handled on its own: stored, recognised as a duplicate of one
the server already has, or rejected as malformed. A bad scan never blocks the rest,
so the phone can always empty its queue.
"""

import datetime
import uuid
from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from events.models import Event, EventEntry
from registry.models import BandChange, Wristband
from registry.tag_uid import normalise_tag_uid

from .models import Device, TagEvent
from .roster import INACTIVE_BAND_STATUSES, band_owners, collected_pool_bands
from .status import recalculate_entry

STORED, DUPLICATE, REJECTED = "stored", "duplicate", "rejected"
MAX_BATCH = 500


@dataclass(frozen=True)
class ScanResult:
    scan_uuid: str
    result: str
    outcome: str | None = None
    error: str | None = None

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v is not None}


def clock_offset_ms(device_now: datetime.datetime, server_now: datetime.datetime) -> int:
    """Server time minus device time (REQ-OFF-05)."""
    return round((server_now - device_now).total_seconds() * 1000)


def _parse_time(value) -> datetime.datetime:
    parsed = parse_datetime(str(value)) if value else None
    if parsed is None or timezone.is_naive(parsed):
        raise ValidationError("Time must be ISO 8601 with a timezone.")
    return parsed


def _phase(event: Event, number, when: datetime.datetime):
    phases = list(event.phases.order_by("number"))
    if number is not None:
        for phase in phases:
            if phase.number == number:
                return phase
    started = [p for p in phases if p.started_at <= when]
    return started[-1] if started else None


class _Bands:
    """Who each tag UID belongs to, by scan time. Refreshed when a band is collected."""

    def __init__(self, event: Event):
        self.event = event
        self.refresh()

    def refresh(self) -> None:
        self.owners = band_owners(self.event)
        self.collected = collected_pool_bands(self.event)

    def resolve(self, tag_uid: str, action: str, when: datetime.datetime):
        """Return (entry, band) or None."""
        past = self.collected.get(tag_uid, [])
        if action != TagEvent.Action.COLLECT:
            # A pool band made this scan for the entry it was collected from, if the
            # scan was made before that collection (it may sync much later).
            for collected_at, entry, band in past:
                if when <= collected_at:
                    return entry, band
        if tag_uid in self.owners:
            return self.owners[tag_uid]
        if action == TagEvent.Action.COLLECT and past:
            return past[-1][1:]  # collected again: same entry, nothing changes
        return None


def _collect(entry: EventEntry, band: Wristband, when: datetime.datetime) -> bool:
    """A collect scan returns a handed-out pool band (REQ-TAG-06, REQ-WRB-05).
    Personal bands stay with the swimmer. Never changes status (REQ-WRB-06)."""
    if band.kind != Wristband.Kind.POOL or not entry.holds_pool_band:
        return False
    entry.band_collected_at = when
    entry.save(update_fields=["band_collected_at"])
    old_status = band.status
    band.status = Wristband.Status.AVAILABLE
    band.save(update_fields=["status", "updated_at"])
    BandChange.objects.create(  # by a phone: no organizer
        band=band,
        change=BandChange.Change.COLLECTED,
        old_swimmer=entry.swimmer,
        old_value=old_status,
        new_value=band.status,
    )
    return True


def _member_band(event: Event, tag_uid: str) -> Wristband | None:
    """REQ-TAG-07: an allocated personal band of a member of the event's group who
    isn't entered. Anonymised and merged swimmers don't count."""
    members = event.group.swimmers.filter(anonymised_at__isnull=True)
    return (
        Wristband.objects.filter(
            tag_uid=tag_uid,
            kind=Wristband.Kind.PERSONAL,
            status=Wristband.Status.ALLOCATED,
            allocated_swimmer__in=members,
        )
        .exclude(allocated_swimmer__entries__event=event)
        .select_related("allocated_swimmer")
        .first()
    )


def _enter_at_waterside(event: Event, band: Wristband, device: Device) -> EventEntry:
    """Enter the band's swimmer in the event, marked as added by this phone (REQ-TAG-07).
    The unique event+swimmer constraint means two phones syncing at once share one entry."""
    swimmer = band.allocated_swimmer
    try:
        with transaction.atomic():
            return EventEntry.objects.create(event=event, swimmer=swimmer, added_by_device=device)
    except IntegrityError:
        return EventEntry.objects.get(event=event, swimmer=swimmer)


def _outcome(tag_uid: str, owner) -> tuple[str, EventEntry | None]:
    if owner is not None:
        return TagEvent.Outcome.MATCHED, owner[0]
    if Wristband.objects.filter(tag_uid=tag_uid, status__in=INACTIVE_BAND_STATUSES).exists():
        return TagEvent.Outcome.INACTIVE_BAND, None  # REQ-WRB-08
    return TagEvent.Outcome.UNKNOWN_BAND, None  # REQ-TAG-04


def store_scans(
    device: Device, device_now, scans: list[dict], waiting: int | None = None
) -> list[ScanResult]:
    """Store a batch from one device and recalculate the swimmers it affects.
    `waiting`: scans the phone still holds after this batch, if it said (REQ-MON-05)."""
    server_now = timezone.now()
    offset = clock_offset_ms(_parse_time(device_now), server_now)
    event = device.event
    bands = _Bands(event)
    results: list[ScanResult] = []
    touched: set[int] = set()

    for raw in scans:
        scan_uuid = str(raw.get("scan_uuid", ""))
        try:
            parsed_uuid = uuid.UUID(scan_uuid)
            tag_uid = normalise_tag_uid(raw.get("tag_uid", ""))
            action = raw.get("action")
            if action not in TagEvent.Action.values:
                raise ValidationError(f"Unknown action {action!r}.")
            device_time = _parse_time(raw.get("device_time"))
        except (ValueError, ValidationError) as exc:
            message = "; ".join(getattr(exc, "messages", [str(exc)]))
            results.append(ScanResult(scan_uuid, REJECTED, error=message))
            continue

        if TagEvent.objects.filter(scan_uuid=parsed_uuid).exists():
            results.append(ScanResult(scan_uuid, DUPLICATE))  # REQ-OFF-04
            continue

        corrected = device_time + datetime.timedelta(milliseconds=offset)
        owner = bands.resolve(tag_uid, action, corrected)
        outcome, entry = _outcome(tag_uid, owner)
        # Tag-in only: a tag-out or collect by someone never entered needs a person.
        joining = (
            _member_band(event, tag_uid)
            if owner is None and action == TagEvent.Action.TAG_IN
            else None
        )
        try:
            with transaction.atomic():
                if joining is not None:
                    # Same transaction as the scan: a duplicate scan adds nobody.
                    entry = _enter_at_waterside(event, joining, device)
                    owner, outcome = (entry, joining), TagEvent.Outcome.MATCHED
                TagEvent.objects.create(
                    scan_uuid=parsed_uuid,
                    device=device,
                    event=event,
                    tag_uid=tag_uid,
                    entry=entry,
                    action=action,
                    outcome=outcome,
                    device_time=device_time,
                    clock_offset_ms=offset,
                    phase=_phase(event, raw.get("phase"), corrected),
                )
        except IntegrityError:  # the same scan arriving twice at once
            results.append(ScanResult(scan_uuid, DUPLICATE))
            continue
        results.append(ScanResult(scan_uuid, STORED, outcome=outcome))
        if joining is not None:
            bands.refresh()  # later scans in this batch now find the new entry
        if entry is not None:
            touched.add(entry.id)
            if action == TagEvent.Action.COLLECT and _collect(entry, owner[1], corrected):
                bands.refresh()

    device.last_sync_at = server_now
    device.clock_offset_ms = offset
    device.unsent_scans = waiting
    device.save(update_fields=["last_sync_at", "clock_offset_ms", "unsent_scans"])
    for entry in EventEntry.objects.filter(id__in=touched).select_related("event__group"):
        recalculate_entry(entry)
    return results
