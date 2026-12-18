"""Device panel (P4-11): REQ-DEV-03/04, REQ-MON-05, REQ-OFF-06, REQ-SEC-02/04."""

import datetime

import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.utils import timezone

from events.models import Event
from tagging import devices
from tagging.models import Device

pytestmark = pytest.mark.django_db

State = Event.State


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def event(group_a):
    return Event.objects.create(
        group=group_a, name="Test Swim", date=datetime.date(2027, 1, 9), state=State.RUNNING
    )


@pytest.fixture
def pair(client, event):
    """Pair a phone through the real API; returns (device, token)."""

    def _pair(label="Exit 1"):
        response = client.post(
            reverse("api-pair"),
            {"event_id": event.pk, "secret": event.pairing_secret, "label": label},
            content_type="application/json",
        )
        assert response.status_code == 201
        body = response.json()
        return Device.objects.get(pk=body["device_id"]), body["token"]

    return _pair


def _upload(client, token, waiting=None):
    body = {"device_now": timezone.now().isoformat(), "scans": []}
    if waiting is not None:
        body["waiting"] = waiting
    return client.post(
        reverse("api-scans"),
        body,
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Device {token}",
    )


def _ago(device, minutes):
    Device.objects.filter(pk=device.pk).update(
        last_sync_at=timezone.now() - datetime.timedelta(minutes=minutes)
    )


# --- API -------------------------------------------------------------------------


def test_req_mon_05_upload_reports_waiting_scans(client, pair):
    device, token = pair()
    assert _upload(client, token, waiting=3).status_code == 200
    device.refresh_from_db()
    assert device.unsent_scans == 3 and device.last_sync_at is not None


def test_req_off_06_empty_upload_is_a_heartbeat_and_waiting_is_optional(client, pair):
    device, token = pair()
    _ago(device, 10)
    assert _upload(client, token).status_code == 200
    device.refresh_from_db()
    assert timezone.now() - device.last_sync_at < datetime.timedelta(seconds=30)
    assert device.unsent_scans is None


def test_negative_waiting_is_refused(client, pair):
    _, token = pair()
    assert _upload(client, token, waiting=-1).status_code == 400


# --- Rows and warnings -------------------------------------------------------------


def test_req_off_06_no_sync_for_two_minutes_while_running_warns(pair, event):
    device, _ = pair()
    _ago(device, 3)
    rows = devices.device_rows(event, timezone.now())
    assert rows[0].stale and rows[0].minutes_since_sync == 3
    assert devices.warnings(rows) == ["Exit 1 hasn't synced for 3 min."]


def test_recent_sync_no_warning(pair, event):
    device, _ = pair()
    _ago(device, 1)
    assert devices.warnings(devices.device_rows(event, timezone.now())) == []


def test_never_synced_warns_while_running(pair, event):
    pair()
    assert devices.warnings(devices.device_rows(event, timezone.now())) == [
        "Exit 1 has never synced."
    ]


def test_no_stale_warning_unless_running(pair, event):
    device, _ = pair()
    _ago(device, 30)
    Event.objects.filter(pk=event.pk).update(state=State.OPEN)
    event.refresh_from_db()
    assert not devices.device_rows(event, timezone.now())[0].stale


def test_req_mon_05_waiting_scans_warn(client, pair, event):
    _, token = pair()
    _upload(client, token, waiting=2)
    assert devices.warnings(devices.device_rows(event, timezone.now())) == [
        "Exit 1 has 2 scans waiting to send."
    ]


# --- Revoke ------------------------------------------------------------------------


def test_req_dev_04_revoke_stops_token_at_once_and_records_who(client, org, pair, event):
    device, token = pair()
    devices.revoke(org, device)
    device.refresh_from_db()
    assert device.revoked_at is not None and device.revoked_by == org
    assert _upload(client, token).status_code in (401, 403)
    rows = devices.device_rows(event, timezone.now())
    assert not rows[0].stale and devices.warnings(rows) == []  # revoked: no warning


def test_other_group_cannot_revoke(make_organizer, group_b, pair):
    device, _ = pair()
    with pytest.raises(PermissionDenied):
        devices.revoke(make_organizer("org_b", group_b), device)


# --- Dashboard ---------------------------------------------------------------------


def test_req_dev_03_dashboard_lists_phones_and_warns(client, org, pair, event):
    stale, _ = pair("Exit 1")
    _ago(stale, 5)
    fine, _ = pair("Entry 1")
    _ago(fine, 0)
    client.force_login(org)
    html = client.get(reverse("organizer:event_dashboard", args=[event.pk])).content.decode()
    assert "Phones (2)" in html
    assert html.index("Entry 1") < html.index("Exit 1", html.index("Phones (2)"))  # by label
    warnings = html[html.index("Check the phones") : html.index("Not confirmed safe (")]
    assert "Exit 1 hasn&#x27;t synced for 5 min." in warnings
    assert "Entry 1" not in warnings


def test_dashboard_revoke_button(client, org, pair, event):
    device, token = pair()
    client.force_login(org)
    url = reverse("organizer:event_device_revoke", args=[event.pk, device.pk])
    response = client.post(url, follow=True)
    assert "Exit 1 revoked." in response.content.decode()
    assert "Revoked" in response.content.decode()
    assert _upload(client, token).status_code in (401, 403)


def test_req_sec_02_other_groups_cannot_revoke_by_url(client, make_organizer, group_b, pair, event):
    device, _ = pair()
    client.force_login(make_organizer("org_b", group_b))
    url = reverse("organizer:event_device_revoke", args=[event.pk, device.pk])
    assert client.post(url).status_code == 404
    device.refresh_from_db()
    assert device.revoked_at is None
