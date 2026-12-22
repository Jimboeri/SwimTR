"""Collect scans return loan bands (P3-03a): REQ-TAG-06, REQ-WRB-03/05/06."""

import datetime
import uuid
from unittest import mock

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from events.models import Event, EventEntry
from events.services import open_event
from registry.models import Wristband
from tagging.models import Device, TagEvent

pytestmark = pytest.mark.django_db

NOW = datetime.datetime(2026, 1, 10, 9, 30, tzinfo=datetime.UTC)
LOAN_UID, PERSONAL_UID = "CCCC0003", "AAAA0001"


def at(minutes):
    return NOW + datetime.timedelta(minutes=minutes)


@pytest.fixture
def event(group_a, make_organizer):
    org = make_organizer("org_a", group_a)
    event = Event.objects.create(
        group=group_a, name="Test", date=NOW.date(), mode=Event.Mode.SINGLE_TAG_IN
    )
    return open_event(event, org)


@pytest.fixture
def loan_band(group_a):
    return Wristband.objects.create(
        issuing_group=group_a, tag_uid=LOAN_UID, label="P3", kind="loan", status="handed_out"
    )


@pytest.fixture
def entry(event, loan_band, make_swimmer):
    return EventEntry.objects.create(
        event=event, swimmer=make_swimmer("Alex", "Alpha"), loan_band=loan_band
    )


def phone(event, label="Exit"):
    raw, token_hash = Device.new_token()
    Device.objects.create(event=event, label=label, token_hash=token_hash)
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Device {raw}")
    return api


def scan(action, minutes, tag=LOAN_UID):
    return {
        "scan_uuid": str(uuid.uuid4()),
        "tag_uid": tag,
        "action": action,
        "device_time": at(minutes).isoformat(),
    }


def upload(api, scans):
    with mock.patch("django.utils.timezone.now", return_value=NOW):
        response = api.post(
            reverse("api-scans"),
            {"device_now": NOW.isoformat(), "scans": scans},
            format="json",
        )
    assert response.status_code == 200, response.content
    return [(r["result"], r.get("outcome")) for r in response.json()["results"]]


def test_req_wrb_05_collect_scan_returns_the_loan_band(event, entry, loan_band):
    upload(phone(event), [scan("in", -30), scan("out", -5), scan("collect", -1)])

    entry.refresh_from_db()
    loan_band.refresh_from_db()
    assert entry.band_collected_at == at(-1)
    assert entry.band_collected_by is None  # a device has no user
    assert loan_band.status == Wristband.Status.AVAILABLE
    assert (entry.status, entry.needs_review) == ("out", False)


def test_req_wrb_06_collect_takes_the_swimmer_out_of_the_water(event, entry):
    upload(phone(event), [scan("in", -30), scan("collect", -1)])

    entry.refresh_from_db()
    assert entry.band_collected_at == at(-1)  # band is back
    assert (entry.status, entry.needs_review) == ("out", False)


def test_late_tag_out_made_before_collection_still_counts(event, entry):
    # The exit phone was offline: its tag-out at 09:25 arrives after the band was
    # collected at 09:29 on another phone.
    collect_phone, exit_phone = phone(event, "Collect"), phone(event, "Exit")
    upload(collect_phone, [scan("in", -30), scan("collect", -1)])
    entry.refresh_from_db()
    assert entry.status == "out"  # the collect took them out (REQ-WRB-06)

    assert upload(exit_phone, [scan("out", -5)]) == [("stored", "matched")]

    entry.refresh_from_db()
    assert TagEvent.objects.get(action="out").entry == entry
    assert (entry.status, entry.needs_review) == ("out", False)


def test_scan_made_after_collection_is_an_unknown_band(event, entry):
    api = phone(event)
    upload(api, [scan("in", -30), scan("out", -5), scan("collect", -1)])

    assert upload(api, [scan("in", 5)]) == [("stored", "unknown_band")]


def test_band_handed_out_again_goes_to_the_new_swimmer(event, entry, loan_band, make_swimmer):
    api = phone(event)
    upload(api, [scan("in", -30), scan("out", -20), scan("collect", -15)])
    loan_band.refresh_from_db()
    second = EventEntry.objects.create(
        event=event, swimmer=make_swimmer("Bo", "Bravo"), loan_band=loan_band
    )

    upload(api, [scan("in", -10), scan("out", -25)])  # -25 was made before collection

    by_time = {t.device_time: t.entry for t in TagEvent.objects.all()}
    assert by_time[at(-10)] == second
    assert by_time[at(-25)] == entry


def test_collecting_twice_changes_nothing(event, entry):
    api = phone(event)
    upload(api, [scan("in", -30), scan("out", -5), scan("collect", -2)])

    assert upload(api, [scan("collect", -1)]) == [("stored", "matched")]

    entry.refresh_from_db()
    assert entry.band_collected_at == at(-2)


def test_collect_of_a_personal_band_leaves_it_with_the_swimmer(event, group_a, make_swimmer):
    swimmer = make_swimmer("Cam", "Charlie")
    band = Wristband.objects.create(
        issuing_group=group_a,
        tag_uid=PERSONAL_UID,
        label="1",
        kind="personal",
        allocated_swimmer=swimmer,
        status="allocated",
    )
    entry = EventEntry.objects.create(event=event, swimmer=swimmer)

    upload(phone(event), [scan("in", -30, PERSONAL_UID), scan("collect", -1, PERSONAL_UID)])

    band.refresh_from_db()
    entry.refresh_from_db()
    assert band.status == Wristband.Status.ALLOCATED
    assert entry.band_collected_at is None
    # The tap at the collection point shows they're out, even though they keep the band.
    assert (entry.status, entry.needs_review) == ("out", False)
