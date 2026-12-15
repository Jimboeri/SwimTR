"""Device pairing API (P3-01): REQ-DEV-02/04, REQ-SEC-03/04/05."""

import datetime

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from events.models import Event
from events.services import close_event, open_event, start_event
from tagging.models import Device, hash_token

pytestmark = pytest.mark.django_db

DATE = datetime.date(2026, 1, 10)


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def event(group_a, org):
    event = Event.objects.create(
        group=group_a, name="Test", date=DATE, mode=Event.Mode.SINGLE_TAG_IN
    )
    return open_event(event, org)


def pair(api, event, secret=None, label="Exit 1"):
    return api.post(
        reverse("api-pair"),
        {"event_id": event.id, "secret": event.pairing_secret if secret is None else secret,
         "label": label},
        format="json",
    )  # fmt: skip


def as_device(api, token):
    api.credentials(HTTP_AUTHORIZATION=f"Device {token}")
    return api


# --- Pairing (REQ-DEV-02) ---------------------------------------------------------


def test_req_dev_02_pair_returns_a_token_for_the_event(api, event):
    response = pair(api, event)

    assert response.status_code == 201
    body = response.json()
    device = Device.objects.get()
    assert body["device_id"] == device.id
    assert body["label"] == "Exit 1"
    assert body["event"] == {
        "id": event.id,
        "name": "Test",
        "date": "2026-01-10",
        "site": "",
        "mode": "single_tag_in",
        "state": "open",
    }
    # Only the hash is stored; the raw token is returned once.
    assert device.token_hash == hash_token(body["token"])
    assert body["token"] not in device.token_hash


def test_req_dev_03_several_phones_pair_to_one_event(api, event):
    tokens = {pair(api, event, label=f"Exit {n}").json()["token"] for n in range(3)}
    assert len(tokens) == 3
    assert event.devices.count() == 3


def test_pairing_works_while_running(api, event, org):
    start_event(event, org)
    assert pair(api, event).status_code == 201


def test_req_dev_02_wrong_secret_is_refused(api, event):
    response = pair(api, event, secret="not-the-secret")
    assert response.status_code == 403
    assert not Device.objects.exists()


def test_unknown_event_gives_the_same_answer_as_a_wrong_secret(api, event):
    wrong = pair(api, event, secret="not-the-secret")
    event.id = 999_999
    unknown = pair(api, event)
    assert unknown.status_code == wrong.status_code == 403
    assert unknown.json() == wrong.json()


def test_req_evt_04_draft_event_cannot_pair(api, group_a):
    draft = Event.objects.create(group=group_a, name="Draft", date=DATE)
    assert pair(api, draft).status_code == 403


def test_req_sec_05_closed_event_cannot_pair(api, event, org):
    close_event(start_event(event, org), org)
    assert pair(api, event).status_code == 403
    assert not Device.objects.exists()


def test_req_sec_05_regenerated_secret_replaces_the_old_one(api, event):
    old = event.pairing_secret
    event.regenerate_pairing_secret()

    assert pair(api, event, secret=old).status_code == 403
    assert pair(api, event).status_code == 201


def test_each_event_has_its_own_secret(group_a, group_b):
    a = Event.objects.create(group=group_a, name="A", date=DATE)
    b = Event.objects.create(group=group_b, name="B", date=DATE)
    assert a.pairing_secret != b.pairing_secret
    assert len(a.pairing_secret) >= 32


@pytest.mark.parametrize(
    "payload",
    [{}, {"event_id": 1, "secret": "x"}, {"event_id": 1, "secret": "x", "label": "  "}],
)
def test_pair_needs_event_secret_and_label(api, payload):
    assert api.post(reverse("api-pair"), payload, format="json").status_code == 400


# --- Using the token (REQ-SEC-03/04, REQ-DEV-04) ----------------------------------


def test_paired_device_can_check_its_pairing(api, event):
    token = pair(api, event).json()["token"]

    response = as_device(APIClient(), token).get(reverse("api-device"))

    assert response.status_code == 200
    assert response.json()["event"]["id"] == event.id


def test_no_token_is_refused(api):
    assert api.get(reverse("api-device")).status_code == 401


def test_unknown_token_is_refused(api):
    assert as_device(api, "made-up-token").get(reverse("api-device")).status_code == 401


def test_req_dev_04_revoked_token_stops_working_immediately(api, event, org):
    token = pair(api, event).json()["token"]
    device = Device.objects.get()
    device.revoked_at = timezone.now()
    device.revoked_by = org
    device.save()

    response = as_device(APIClient(), token).get(reverse("api-device"))

    assert response.status_code == 401
    assert "revoked" in response.json()["detail"]


def test_req_sec_04_token_expires_when_the_event_closes(api, event, org):
    token = pair(api, event).json()["token"]
    close_event(start_event(event, org), org)

    response = as_device(APIClient(), token).get(reverse("api-device"))

    assert response.status_code == 401
    assert "closed" in response.json()["detail"]


def test_organizer_login_is_not_a_device(client, org):
    # A logged-in organizer session doesn't open the device API (REQ-SEC-03).
    client.force_login(org)
    assert client.get(reverse("api-device")).status_code == 401
