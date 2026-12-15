"""Start event / start phase from a phone (P3-04): REQ-EVT-06, REQ-STA-08, REQ-ROL-04."""

import datetime

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from events.models import Event, EventEntry
from events.services import open_event
from tagging.models import Device

pytestmark = pytest.mark.django_db

DATE = datetime.date(2026, 1, 10)


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


def open_(group, org, mode):
    event = Event.objects.create(group=group, name="Test", date=DATE, mode=mode)
    return open_event(event, org)


def phone(event, label="Start"):
    raw, token_hash = Device.new_token()
    device = Device.objects.create(event=event, label=label, token_hash=token_hash)
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Device {raw}")
    api.device = device
    return api


def start(api, action="start_event", **extra):
    return api.post(reverse("api-start"), {"action": action, **extra}, format="json")


def test_req_evt_06_single_leg_start_records_the_device(group_a, org):
    event = open_(group_a, org, Event.Mode.SINGLE_TAG_IN)
    api = phone(event)

    response = start(api)

    assert response.status_code == 200
    assert response.json()["event"]["state"] == "running"
    assert response.json()["current_phase"] is None
    event.refresh_from_db()
    assert event.state == Event.State.RUNNING
    assert (event.started_by, event.started_by_device) == (None, api.device)  # REQ-ROL-04
    assert event.started_at is not None


def test_req_sta_08_auto_start_puts_active_entries_in_the_water(group_a, org, make_swimmer):
    event = open_(group_a, org, Event.Mode.SINGLE_AUTO)
    active = EventEntry.objects.create(event=event, swimmer=make_swimmer("Alex", "Alpha"))
    did_not_start = EventEntry.objects.create(
        event=event, swimmer=make_swimmer("Bo", "Bravo"), active=False
    )

    assert start(phone(event)).status_code == 200

    active.refresh_from_db()
    did_not_start.refresh_from_db()
    assert active.status == "in_water"
    assert did_not_start.status == "not_expected"  # REQ-REG-08


def test_req_evt_06_multi_leg_phases(group_a, org):
    event = open_(group_a, org, Event.Mode.MULTI_LEG)
    api = phone(event)

    assert start(api).json()["current_phase"] == 1
    response = start(api, "start_phase", expected_phase=1)
    assert response.status_code == 200
    assert response.json()["current_phase"] == 2

    phases = list(event.phases.order_by("number"))
    assert [p.number for p in phases] == [1, 2]
    assert all(p.started_by_device == api.device for p in phases)
    assert phases[0].ended_at is not None and phases[1].ended_at is None


def test_retried_or_double_phase_start_does_not_advance_twice(group_a, org):
    event = open_(group_a, org, Event.Mode.MULTI_LEG)
    first, second = phone(event, "Start A"), phone(event, "Start B")
    start(first)

    assert start(first, "start_phase", expected_phase=1).status_code == 200
    response = start(second, "start_phase", expected_phase=1)  # pressed at the same time

    assert response.status_code == 409
    assert response.json()["code"] == "phase_moved_on"
    assert response.json()["current_phase"] == 2  # so the app can catch up
    assert event.phases.count() == 2


def test_starting_a_running_event_again_is_a_conflict(group_a, org):
    event = open_(group_a, org, Event.Mode.SINGLE_TAG_IN)
    api = phone(event)
    start(api)

    response = start(api)

    assert response.status_code == 409
    assert response.json()["event"]["state"] == "running"


def test_phase_start_needs_a_multi_leg_running_event(group_a, org):
    single = open_(group_a, org, Event.Mode.SINGLE_TAG_IN)
    api = phone(single)
    start(api)
    assert start(api, "start_phase", expected_phase=0).status_code == 409


def test_phase_start_before_the_event_starts_is_a_conflict(group_a, org):
    event = open_(group_a, org, Event.Mode.MULTI_LEG)
    response = start(phone(event), "start_phase", expected_phase=0)
    assert response.status_code == 409
    assert response.json()["event"]["state"] == "open"


@pytest.mark.parametrize(
    "payload",
    [{}, {"action": "stop"}, {"action": "start_phase"}, {"action": "start_phase",
                                                          "expected_phase": -1}],
)  # fmt: skip
def test_bad_requests(group_a, org, payload):
    event = open_(group_a, org, Event.Mode.MULTI_LEG)
    api = phone(event)
    assert api.post(reverse("api-start"), payload, format="json").status_code == 400


def test_start_needs_a_device_token():
    assert APIClient().post(reverse("api-start"), {}, format="json").status_code == 401
