"""Storing scans uploaded by a phone (REQ-TAG-03/04, REQ-OFF-04/05).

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
from registry.models import Wristband
from registry.tag_uid import normalise_tag_uid

from .models import Device, TagEvent
from .roster import INACTIVE_BAND_STATUSES, band_owners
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


def _outcome(tag_uid: str, owners: dict) -> tuple[str, EventEntry | None]:
    if tag_uid in owners:
        return TagEvent.Outcome.MATCHED, owners[tag_uid][0]
    if Wristband.objects.filter(tag_uid=tag_uid, status__in=INACTIVE_BAND_STATUSES).exists():
        return TagEvent.Outcome.INACTIVE_BAND, None  # REQ-WRB-08
    return TagEvent.Outcome.UNKNOWN_BAND, None  # REQ-TAG-04


def store_scans(device: Device, device_now, scans: list[dict]) -> list[ScanResult]:
    """Store a batch from one device and recalculate the swimmers it affects."""
    server_now = timezone.now()
    offset = clock_offset_ms(_parse_time(device_now), server_now)
    event = device.event
    owners = band_owners(event)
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

        outcome, entry = _outcome(tag_uid, owners)
        corrected = device_time + datetime.timedelta(milliseconds=offset)
        try:
            with transaction.atomic():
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
        if entry is not None:
            touched.add(entry.id)

    device.last_sync_at = server_now
    device.clock_offset_ms = offset
    device.save(update_fields=["last_sync_at", "clock_offset_ms"])
    for entry in EventEntry.objects.filter(id__in=touched).select_related("event__group"):
        recalculate_entry(entry)
    return results
