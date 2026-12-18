"""Paired phones on the dashboard (REQ-DEV-03/04, REQ-MON-05, REQ-OFF-06, P4-11).

A phone that hasn't synced for more than 2 minutes while the event is Running may be
holding scans we can't see, so it is a warning: safety bias, never "all fine".
"""

import datetime
from dataclasses import dataclass

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from events.models import Event
from registry.visibility import can_manage_group

from .models import Device

STALE_AFTER = datetime.timedelta(minutes=2)  # REQ-OFF-06


@dataclass(frozen=True)
class DeviceRow:
    device: Device
    minutes_since_sync: int | None  # None: never synced
    stale: bool  # Running and no sync for more than STALE_AFTER (or never)
    waiting: int | None  # unsent scans the phone last reported

    @property
    def warning(self) -> str:
        if self.device.revoked_at is not None:
            return ""
        parts = []
        if self.stale:
            if self.minutes_since_sync is None:
                parts.append("has never synced")
            else:
                parts.append(f"hasn't synced for {self.minutes_since_sync} min")
        if self.waiting:
            parts.append(
                f"has {self.waiting} scan{'s' if self.waiting != 1 else ''} waiting to send"
            )
        return " and ".join(parts)


def device_rows(event: Event, now: datetime.datetime) -> list[DeviceRow]:
    """Every phone paired to the event: active ones first, by label."""
    running = event.state == Event.State.RUNNING
    rows = []
    for device in event.devices.select_related("revoked_by").order_by("revoked_at", "label"):
        last = device.last_sync_at
        minutes = None if last is None else max(0, int((now - last).total_seconds() // 60))
        active = device.revoked_at is None
        stale = active and running and (last is None or now - last > STALE_AFTER)
        rows.append(DeviceRow(device, minutes, stale, device.unsent_scans))
    rows.sort(key=lambda r: (r.device.revoked_at is not None, r.device.label.lower()))
    return rows


def warnings(rows: list[DeviceRow]) -> list[str]:
    """One line per phone that needs attention, for the top of the dashboard."""
    return [f"{r.device.label} {r.warning}." for r in rows if r.warning]


@transaction.atomic
def revoke(user, device: Device) -> Device:
    """Stop a phone's token working at once (REQ-DEV-04, REQ-SEC-04). Its scans stay."""
    if not can_manage_group(user, device.event.group):
        raise PermissionDenied("Only organizers of this event's group can revoke its phones.")
    device = Device.objects.select_for_update().get(pk=device.pk)
    if device.revoked_at is None:
        device.revoked_at = timezone.now()
        device.revoked_by = user
        device.save(update_fields=["revoked_at", "revoked_by"])
    return device
