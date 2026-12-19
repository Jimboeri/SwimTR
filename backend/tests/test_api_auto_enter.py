"""REQ-TAG-07: a tag-in with the personal band of a group member who isn't entered
adds them to the event. Test data is obviously fake."""

import datetime
import uuid
from unittest import mock

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from events.models import Event, EventEntry
from events.services import open_event
from registry.anonymise import anonymise
from registry.models import Wristband
from tagging.models import Device, TagEvent

pytestmark = pytest.mark.django_db

NOW = datetime.datetime(2026, 1, 10, 9, 30, tzinfo=datetime.UTC)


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
def member(group_a, make_swimmer, join):
    """In the group, holds personal band AAAA0007, not entered."""
    swimmer = make_swimmer("Mo", "Member")
    join(swimmer, group_a)
    band(group_a, "AAAA0007", swimmer)
    return swimmer


def band(group, uid, swimmer, status="allocated"):
    return Wristband.objects.create(
        issuing_group=group,
        tag_uid=uid,
        label=uid[-2:],
        kind="personal",
        allocated_swimmer=swimmer,
        status=status,
    )


def phone(event, label="Exit 1"):
    raw, token_hash = Device.new_token()
    device = Device.objects.create(event=event, label=label, token_hash=token_hash)
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Device {raw}")
    api.device = device
    return api


def scan(action, minutes, tag="AAAA0007", scan_uuid=None):
    return {
        "scan_uuid": scan_uuid or str(uuid.uuid4()),
        "tag_uid": tag,
        "action": action,
        "device_time": (NOW + datetime.timedelta(minutes=minutes)).isoformat(),
    }


def upload(api, scans):
    with mock.patch("django.utils.timezone.now", return_value=NOW):
        response = api.post(
            reverse("api-scans"), {"device_now": NOW.isoformat(), "scans": scans}, format="json"
        )
    assert response.status_code == 200, response.content
    return [(r["result"], r.get("outcome")) for r in response.json()["results"]]


def test_req_tag_07_tag_in_with_member_band_enters_the_swimmer(event, member):
    api = phone(event)

    assert upload(api, [scan("in", -2)]) == [("stored", "matched")]

    entry = EventEntry.objects.get(event=event, swimmer=member)
    assert entry.added_by_device == api.device
    assert entry.added_by is None
    assert entry.status == EventEntry.Status.IN_WATER
    assert TagEvent.objects.get().entry == entry


def test_req_tag_07_later_tag_out_in_same_batch_matches_the_new_entry(event, member):
    api = phone(event)

    assert upload(api, [scan("in", -5), scan("out", -1)]) == [
        ("stored", "matched"),
        ("stored", "matched"),
    ]
    entry = EventEntry.objects.get(event=event, swimmer=member)
    assert entry.status == EventEntry.Status.OUT


@pytest.mark.parametrize("action", ["out", "collect"])
def test_req_tag_07_tag_out_or_collect_does_not_enter(event, member, action):
    assert upload(phone(event), [scan(action, -2)]) == [("stored", "unknown_band")]
    assert not EventEntry.objects.filter(event=event).exists()


def test_req_tag_07_band_of_non_member_stays_unknown(event, group_b, make_swimmer, join):
    outsider = make_swimmer("Oz", "Outsider")
    join(outsider, group_b)
    band(group_b, "AAAA0009", outsider)

    assert upload(phone(event), [scan("in", -2, tag="AAAA0009")]) == [("stored", "unknown_band")]
    assert not EventEntry.objects.filter(event=event).exists()


@pytest.mark.parametrize("status", ["lost", "retired"])
def test_req_tag_07_lost_or_retired_band_does_not_enter(event, group_a, make_swimmer, join, status):
    swimmer = make_swimmer("Lu", "Lost")
    join(swimmer, group_a)
    band(group_a, "AAAA0008", swimmer, status=status)

    assert upload(phone(event), [scan("in", -2, tag="AAAA0008")]) == [("stored", "inactive_band")]
    assert not EventEntry.objects.filter(event=event).exists()


def test_req_tag_07_anonymised_member_is_not_entered(event, member, make_organizer):
    admin = make_organizer("admin")
    admin.is_superuser = True
    admin.save()
    anonymise(admin, member)

    assert upload(phone(event), [scan("in", -2)])[0][1] != "matched"
    assert not EventEntry.objects.filter(event=event).exists()


def test_req_tag_07_resent_scan_adds_nobody_twice(event, member):
    api = phone(event)
    again = scan("in", -2)

    upload(api, [again])
    assert upload(api, [again]) == [("duplicate", None)]
    assert EventEntry.objects.filter(event=event, swimmer=member).count() == 1


def test_req_tag_07_two_phones_share_one_entry(event, member):
    upload(phone(event, "Entry 1"), [scan("in", -3)])
    assert upload(phone(event, "Entry 2"), [scan("in", -2)]) == [("stored", "matched")]

    entry = EventEntry.objects.get(event=event, swimmer=member)
    assert entry.added_by_device.label == "Entry 1"
    assert TagEvent.objects.filter(entry=entry).count() == 2


def test_req_tag_07_entered_member_is_unchanged(event, member, org):
    entry = EventEntry.objects.create(event=event, swimmer=member, added_by=org)

    assert upload(phone(event), [scan("in", -2)]) == [("stored", "matched")]
    entry.refresh_from_db()
    assert entry.added_by == org
    assert entry.added_by_device is None
