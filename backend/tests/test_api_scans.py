"""Scan upload API (P3-03): REQ-TAG-03/04, REQ-OFF-04/05, REQ-STA-10, REQ-WRB-08."""

import datetime
import uuid
from unittest import mock

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from events.models import Event, EventEntry
from events.services import close_event, open_event, start_event, start_next_phase
from registry.models import Wristband
from tagging.models import Device, TagEvent

pytestmark = pytest.mark.django_db

NOW = datetime.datetime(2026, 1, 10, 9, 30, tzinfo=datetime.UTC)


def iso(dt):
    return dt.isoformat()


def at(minutes, base=NOW):
    return base + datetime.timedelta(minutes=minutes)


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def event(group_a, org):
    event = Event.objects.create(
        group=group_a, name="Test", date=NOW.date(), mode=Event.Mode.SINGLE_TAG_IN
    )
    return open_event(event, org)


@pytest.fixture
def entry(event, group_a, make_swimmer):
    swimmer = make_swimmer("Alex", "Alpha")
    Wristband.objects.create(
        issuing_group=group_a,
        tag_uid="AAAA0001",
        label="1",
        kind="personal",
        allocated_swimmer=swimmer,
        status="allocated",
    )
    return EventEntry.objects.create(event=event, swimmer=swimmer)


def phone(event, label="Exit 1"):
    raw, token_hash = Device.new_token()
    device = Device.objects.create(event=event, label=label, token_hash=token_hash)
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Device {raw}")
    api.device = device
    return api


def scan(action, minutes, tag="aa:aa:00:01", **extra):
    return {"scan_uuid": str(uuid.uuid4()), "tag_uid": tag, "action": action,
            "device_time": iso(at(minutes)), **extra}  # fmt: skip


def upload(api, scans, device_now=NOW, server_now=NOW):
    with mock.patch("django.utils.timezone.now", return_value=server_now):
        response = api.post(
            reverse("api-scans"), {"device_now": iso(device_now), "scans": scans}, format="json"
        )
    return response


def results(response):
    assert response.status_code == 200, response.content
    return [(r["result"], r.get("outcome")) for r in response.json()["results"]]


# --- Storing and matching (REQ-TAG-03/04) -----------------------------------------


def test_req_tag_03_scan_is_stored_matched_and_status_updated(event, entry):
    api = phone(event)
    s = scan("in", -5)

    assert results(upload(api, [s])) == [("stored", "matched")]

    tag = TagEvent.objects.get()
    assert str(tag.scan_uuid) == s["scan_uuid"]
    assert (tag.tag_uid, tag.entry, tag.action, tag.device) == (
        "AAAA0001",  # normalised
        entry,
        "in",
        api.device,
    )
    assert tag.device_time == at(-5)
    entry.refresh_from_db()
    assert entry.status == "in_water"


def test_req_tag_04_unknown_band_is_stored_and_changes_nobody(event, entry):
    response = upload(phone(event), [scan("in", -5, tag="0BADBAD0")])

    assert results(response) == [("stored", "unknown_band")]
    assert TagEvent.objects.get().entry is None
    entry.refresh_from_db()
    assert entry.status == "not_expected"


def test_req_wrb_08_lost_band_is_stored_as_inactive_band(event, group_a, entry):
    Wristband.objects.create(issuing_group=group_a, tag_uid="C0570001", label="9", status="lost")
    response = upload(phone(event), [scan("in", -5, tag="C0570001")])
    assert results(response) == [("stored", "inactive_band")]


# --- Resending (REQ-OFF-04) -------------------------------------------------------


def test_req_off_04_resent_batch_is_not_stored_twice(event, entry):
    api = phone(event)
    batch = [scan("in", -10), scan("out", -2)]
    upload(api, batch)

    again = upload(api, batch)

    assert results(again) == [("duplicate", None), ("duplicate", None)]
    assert TagEvent.objects.count() == 2
    entry.refresh_from_db()
    assert (entry.status, entry.needs_review) == ("out", False)


def test_bad_scan_is_rejected_without_blocking_the_batch(event, entry):
    bad = [
        {"scan_uuid": "not-a-uuid", "tag_uid": "AAAA0001", "action": "in",
         "device_time": iso(at(-1))},
        scan("in", -1, tag="xyz"),
        scan("sideways", -1),
        scan("in", -1, device_time="yesterday"),
        scan("in", -1, device_time="2026-01-10T09:00:00"),  # no timezone
    ]  # fmt: skip
    response = upload(phone(event), [*bad, scan("in", -5)])

    got = results(response)
    assert [r for r, _ in got] == ["rejected"] * 5 + ["stored"]
    assert all("error" in r for r in response.json()["results"][:5])
    assert TagEvent.objects.count() == 1


def test_empty_batch_records_a_sync(event):
    api = phone(event)
    assert results(upload(api, [])) == []
    api.device.refresh_from_db()
    assert api.device.last_sync_at == NOW


def test_batch_needs_device_now(event):
    api = phone(event)
    response = api.post(reverse("api-scans"), {"scans": []}, format="json")
    assert response.status_code == 400
    response = api.post(reverse("api-scans"), {"device_now": "soon", "scans": []}, format="json")
    assert response.status_code == 400


def test_upload_needs_a_device_token(event):
    assert APIClient().post(reverse("api-scans"), {}, format="json").status_code == 401


# --- Clock offset and order (REQ-OFF-05, REQ-STA-10) ------------------------------


def test_req_off_05_clock_offset_recorded_on_device_and_scan(event, entry):
    api = phone(event)
    # The phone's clock is 2 minutes slow.
    response = upload(api, [scan("in", -5)], device_now=at(-2), server_now=NOW)

    assert response.json()["clock_offset_ms"] == 120_000
    api.device.refresh_from_db()
    assert (api.device.clock_offset_ms, api.device.last_sync_at) == (120_000, NOW)
    assert TagEvent.objects.get().clock_offset_ms == 120_000


def test_req_sta_10_out_of_order_arrival_from_two_phones(event, entry):
    entry_phone, exit_phone = phone(event, "Entry"), phone(event, "Exit")
    # The exit phone syncs first; the earlier tag-in arrives later from the entry phone.
    upload(exit_phone, [scan("out", -2)])
    entry.refresh_from_db()
    assert (entry.status, entry.needs_review) == ("out", True)  # tag-out without tag-in

    upload(entry_phone, [scan("in", -20)])

    entry.refresh_from_db()
    assert (entry.status, entry.needs_review) == ("out", False)


def test_req_off_05_offset_puts_scans_from_a_fast_phone_in_order(event, entry):
    fast, exact = phone(event, "Entry"), phone(event, "Exit")
    # The entry phone is 10 minutes fast: its "09:33" tag-in really happened at 09:23,
    # before the exit phone's 09:28 tag-out.
    upload(fast, [scan("in", 3)], device_now=at(10), server_now=NOW)
    upload(exact, [scan("out", -2)], device_now=NOW, server_now=NOW)

    entry.refresh_from_db()
    assert (entry.status, entry.needs_review) == ("out", False)


# --- Phase (REQ-TAG-03) -----------------------------------------------------------


def test_req_tag_03_phase_is_worked_out_from_the_corrected_time(
    group_b, make_organizer, make_swimmer
):
    org = make_organizer("org_b", group_b)
    with mock.patch("django.utils.timezone.now", return_value=at(-60)):
        event = start_event(
            open_event(
                Event.objects.create(
                    group=group_b, name="Legs", date=NOW.date(), mode=Event.Mode.MULTI_LEG
                ),
                org,
            ),
            org,
        )
    with mock.patch("django.utils.timezone.now", return_value=at(-30)):
        start_next_phase(event, org)

    api = phone(event)
    upload(api, [scan("in", -45, tag="0BADBAD0"), scan("in", -10, tag="0BADBAD1")])
    # The phone's own phase number is ignored (decided 2026-12-20, card 894): a phone
    # offline when phase 2 started still says 1, and one ahead of itself says 2.
    upload(
        api, [scan("in", -45, tag="0BADBAD2", phase=2), scan("in", -10, tag="0BADBAD3", phase=1)]
    )

    phases = {t.tag_uid: t.phase.number for t in TagEvent.objects.all()}
    assert phases == {"0BADBAD0": 1, "0BADBAD1": 2, "0BADBAD2": 1, "0BADBAD3": 2}


def test_closed_event_rejects_uploads(event, entry, org):
    api = phone(event)
    EventEntry.objects.filter(pk=entry.pk).update(status="out")
    close_event(start_event(event, org), org)

    assert upload(api, [scan("in", -5)]).status_code == 401
    assert not TagEvent.objects.exists()
