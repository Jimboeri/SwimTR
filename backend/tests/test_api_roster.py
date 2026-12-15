"""Device roster API (P3-02): REQ-OFF-01, REQ-REG-06, REQ-WRB-03, REQ-PRV-02."""

import datetime
import json

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from events.models import Event, EventEntry
from events.services import open_event, start_event
from registry.models import Wristband
from tagging.models import Device

pytestmark = pytest.mark.django_db

DATE = datetime.date(2026, 1, 10)


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def event(group_a, org):
    event = Event.objects.create(group=group_a, name="Test", date=DATE, mode=Event.Mode.MULTI_LEG)
    return open_event(event, org)


def device_client(event):
    raw, token_hash = Device.new_token()
    Device.objects.create(event=event, label="Exit 1", token_hash=token_hash)
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Device {raw}")
    return api


def band(group, uid, label, kind="pool", swimmer=None, status=None):
    if status is None:
        status = "allocated" if kind == "personal" else "available"
    return Wristband.objects.create(
        issuing_group=group,
        tag_uid=uid,
        label=label,
        kind=kind,
        allocated_swimmer=swimmer,
        status=status,
    )


def roster(event):
    response = device_client(event).get(reverse("api-roster"))
    assert response.status_code == 200
    return response.json()


def by_name(body):
    return {s["last_name"]: s for s in body["swimmers"]}


def uids(swimmer):
    return [b["tag_uid"] for b in swimmer["bands"]]


def test_req_off_01_roster_lists_entries_with_their_bands(event, group_a, group_b, make_swimmer):
    alex = make_swimmer("Alex", "Alpha", birth_month=3, birth_year=1990)
    bo = make_swimmer("Bo", "Bravo")
    band(group_a, "AAAA0001", "1", "personal", alex)
    band(group_b, "BBBB0002", "B2", "personal", alex)  # another group's band (REQ-REG-06)
    pool = band(group_a, "CCCC0003", "P3", status="handed_out")
    EventEntry.objects.create(event=event, swimmer=alex)
    EventEntry.objects.create(event=event, swimmer=bo, pool_band=pool)

    body = roster(event)

    assert body["event"]["id"] == event.id
    assert body["current_phase"] is None
    swimmers = by_name(body)
    assert list(swimmers) == ["Alpha", "Bravo"]  # sorted by name
    assert swimmers["Alpha"]["first_name"] == "Alex"
    assert swimmers["Alpha"]["active"] is True
    assert swimmers["Alpha"]["bands"] == [
        {"tag_uid": "AAAA0001", "label": "1", "kind": "personal"},
        {"tag_uid": "BBBB0002", "label": "B2", "kind": "personal"},
    ]
    assert uids(swimmers["Bravo"]) == ["CCCC0003"]


def test_req_prv_02_roster_has_no_contact_or_birth_details(event, make_swimmer):
    alex = make_swimmer(
        "Alex",
        "Alpha",
        phone="000 000 0987",
        email="alex.alpha@example.com",
        birth_month=3,
        birth_year=1990,
    )
    EventEntry.objects.create(event=event, swimmer=alex)

    text = json.dumps(roster(event))

    for secret in ("0987", "alex.alpha@example.com", "Test Contact", "1990"):
        assert secret not in text
    swimmer = roster(event)["swimmers"][0]
    assert set(swimmer) == {"entry_id", "swimmer_id", "first_name", "last_name", "active",
                            "bands"}  # fmt: skip


def test_req_wrb_08_lost_and_retired_personal_bands_are_left_out(event, group_a, make_swimmer):
    alex = make_swimmer("Alex", "Alpha")
    band(group_a, "AAAA0001", "1", "personal", alex)
    band(group_a, "AAAA0002", "2", "personal", alex, status="lost")
    band(group_a, "AAAA0003", "3", "personal", alex, status="retired")
    EventEntry.objects.create(event=event, swimmer=alex)

    assert uids(roster(event)["swimmers"][0]) == ["AAAA0001"]


def test_req_wrb_03_collected_pool_band_no_longer_identifies(event, group_a, make_swimmer):
    pool = band(group_a, "CCCC0003", "P3", status="available")
    EventEntry.objects.create(
        event=event, swimmer=make_swimmer(), pool_band=pool, band_collected_at=timezone.now()
    )

    assert uids(roster(event)["swimmers"][0]) == []


def test_swimmer_with_no_band_is_still_listed(event, make_swimmer):
    EventEntry.objects.create(event=event, swimmer=make_swimmer())
    assert uids(roster(event)["swimmers"][0]) == []


def test_req_reg_08_inactive_entries_are_listed_as_inactive(event, make_swimmer):
    EventEntry.objects.create(event=event, swimmer=make_swimmer(), active=False)
    assert roster(event)["swimmers"][0]["active"] is False


def test_only_this_events_swimmers(event, group_b, org, make_swimmer, make_organizer):
    outsider = make_swimmer("Out", "Sider")
    band(group_b, "DDDD0004", "4", "personal", outsider)  # personal band, not entered
    other = Event.objects.create(group=group_b, name="Other", date=DATE)
    EventEntry.objects.create(event=other, swimmer=make_swimmer("Oth", "Er"))

    assert roster(event)["swimmers"] == []


def test_current_phase_is_reported(event, org):
    start_event(event, org)
    assert roster(event)["current_phase"] == 1


def test_roster_needs_a_device_token(event):
    assert APIClient().get(reverse("api-roster")).status_code == 401
