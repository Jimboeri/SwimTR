"""Close with safety check (P4-13): REQ-EVT-08 to 11, REQ-WRB-09, REQ-SEC-02.
All personal data is obviously fake."""

import datetime
import uuid

import pytest
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.db.utils import IntegrityError
from django.urls import reverse
from django.utils import timezone

from events.entries import add_swimmers
from events.loan_bands import hand_out_loan_band
from events.models import Event, EventEntry, NotSafeAtClose
from events.services import open_event, start_event
from registry.models import Wristband
from tagging import closing
from tagging.models import Device, TagEvent
from tagging.reviews import record_review
from tagging.status import recalculate_entry

pytestmark = pytest.mark.django_db

Status = EventEntry.Status


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def event(org, group_a):
    event = Event.objects.create(
        group=group_a,
        name="Test Swim",
        date=datetime.date(2027, 1, 9),
        mode=Event.Mode.SINGLE_TAG_IN,
    )
    return start_event(open_event(event, org), org)


@pytest.fixture
def entries(org, event, make_swimmer, join, group_a):
    swimmers = []
    for name in ["Alex", "Blair"]:
        swimmer = make_swimmer(name, "Testperson")
        join(swimmer, group_a)
        swimmers.append(swimmer)
    return {e.swimmer.first_name: e for e in add_swimmers(org, event, swimmers)}


@pytest.fixture
def device(event):
    return Device.objects.create(
        event=event,
        label="Exit 1",
        token_hash="0" * 64,
        last_sync_at=timezone.now(),
        unsent_scans=0,
    )


def _tag_in(device, entry):
    TagEvent.objects.create(
        scan_uuid=uuid.uuid4(),
        device=device,
        event=entry.event,
        tag_uid="04A1B2C3",
        entry=entry,
        action="in",
        outcome=TagEvent.Outcome.MATCHED,
        device_time=timezone.now(),
    )
    recalculate_entry(entry)
    entry.refresh_from_db()


def _url(event):
    return reverse("organizer:event_close", args=[event.pk])


def _state(event):
    event.refresh_from_db()
    return event.state


# --- Service ---------------------------------------------------------------------


def test_clean_close(org, event, entries, device):
    closed = closing.close(org, event)
    assert closed.state == Event.State.CLOSED and closed.closed_by == org
    assert closed.close_not_safe_reason == "" and not NotSafeAtClose.objects.exists()


def test_req_evt_09_blocked_while_someone_not_confirmed_safe(org, event, entries, device):
    _tag_in(device, entries["Alex"])
    with pytest.raises(closing.CloseRefused, match="1 swimmer"):
        closing.close(org, event)
    assert _state(event) == Event.State.RUNNING


def test_req_evt_09_reason_alone_does_not_cover_unseen_swimmers(org, event, entries, device):
    _tag_in(device, entries["Alex"])
    with pytest.raises(closing.CloseRefused, match="since you opened"):
        closing.close(org, event, not_safe_reason="Test: all seen", seen_entries=[])
    assert _state(event) == Event.State.RUNNING


def test_req_evt_09_acknowledged_close_records_reason_and_snapshot(org, event, entries, device):
    alex = entries["Alex"]
    _tag_in(device, alex)
    closed = closing.close(
        org, event, not_safe_reason="Test: seen on the beach", seen_entries=[alex.pk]
    )
    assert closed.state == Event.State.CLOSED
    assert (closed.closed_by, closed.close_not_safe_reason) == (org, "Test: seen on the beach")
    snapshot = NotSafeAtClose.objects.get()
    assert (snapshot.entry, snapshot.status) == (alex, Status.IN_WATER)
    # A post-close review doesn't change what was acknowledged (REQ-EVT-11).
    record_review(org, alex, Status.OUT, "Test: confirmed by phone")
    snapshot.refresh_from_db()
    assert snapshot.status == Status.IN_WATER


def test_not_safe_at_close_is_append_only(org, event, entries, device):
    _tag_in(device, entries["Alex"])
    closing.close(org, event, not_safe_reason="Test", seen_entries=[entries["Alex"].pk])
    snapshot = NotSafeAtClose.objects.get()
    with pytest.raises(ValueError):
        snapshot.delete()
    with pytest.raises(IntegrityError), connection.cursor() as cursor:
        cursor.execute("DELETE FROM events_notsafeatclose")


def test_req_evt_10_blocked_while_a_phone_has_scans_waiting(org, event, entries, device):
    Device.objects.filter(pk=device.pk).update(unsent_scans=2)
    with pytest.raises(closing.CloseRefused, match="phone"):
        closing.close(org, event)
    closed = closing.close(
        org, event, phones_reason="Test: phone dropped in the sea", seen_phones=[device.pk]
    )
    assert closed.close_phones_reason == "Test: phone dropped in the sea"


def test_req_evt_10_phone_not_synced_lately_blocks(org, event, entries, device):
    Device.objects.filter(pk=device.pk).update(
        last_sync_at=timezone.now() - datetime.timedelta(minutes=10)
    )
    with pytest.raises(closing.CloseRefused):
        closing.close(org, event)


def test_req_evt_10_revoked_phone_does_not_block(org, event, entries, device):
    Device.objects.filter(pk=device.pk).update(unsent_scans=3, revoked_at=timezone.now())
    assert closing.close(org, event).state == Event.State.CLOSED


def test_req_wrb_09_uncollected_loan_band_does_not_block(org, event, entries, device, group_a):
    Wristband.objects.create(
        issuing_group=group_a, tag_uid="04D4E5F6", label="P1", kind=Wristband.Kind.LOAN
    )
    hand_out_loan_band(org, entries["Blair"], code="P1")
    assert closing.close_check(event).uncollected == 1
    assert closing.close(org, event).state == Event.State.CLOSED


def test_other_group_cannot_close(make_organizer, group_b, event, entries, device):
    with pytest.raises(PermissionDenied):
        closing.close(make_organizer("org_b", group_b), event)


# --- Page ------------------------------------------------------------------------


def test_req_evt_08_page_lists_not_safe_and_phones(client, org, event, entries, device):
    _tag_in(device, entries["Alex"])
    Device.objects.filter(pk=device.pk).update(unsent_scans=1)
    client.force_login(org)
    html = client.get(_url(event)).content.decode()
    assert "Testperson, Alex" in html and "Testperson, Blair" not in html
    assert "Exit 1 has 1 scan waiting to send." in html
    assert "Acknowledge and close" in html
    assert reverse("organizer:event_review", args=[event.pk]) in html


def test_page_close_without_reason_is_refused(client, org, event, entries, device):
    _tag_in(device, entries["Alex"])
    client.force_login(org)
    response = client.post(_url(event), {"seen_entry": [entries["Alex"].pk]})
    assert response.status_code == 200
    assert "acknowledge them with a reason" in response.content.decode()
    assert _state(event) == Event.State.RUNNING


def test_page_acknowledged_close(client, org, event, entries, device):
    _tag_in(device, entries["Alex"])
    client.force_login(org)
    response = client.post(
        _url(event),
        {"seen_entry": [entries["Alex"].pk], "not_safe_reason": "Test: seen on the beach"},
    )
    assert response.status_code == 302
    assert _state(event) == Event.State.CLOSED
    page = client.get(reverse("organizer:event", args=[event.pk])).content.decode()
    assert "1 swimmer not confirmed safe" in page and "Test: seen on the beach" in page


def test_page_clean_close(client, org, event, entries, device):
    client.force_login(org)
    assert "Everyone is confirmed safe" in client.get(_url(event)).content.decode()
    assert client.post(_url(event)).status_code == 302
    assert _state(event) == Event.State.CLOSED


def test_close_linked_from_event_page_while_running(client, org, event):
    client.force_login(org)
    page = client.get(reverse("organizer:event", args=[event.pk])).content.decode()
    assert _url(event) in page


def test_req_sec_02_other_group_gets_404(client, make_organizer, group_b, event):
    client.force_login(make_organizer("org_b", group_b))
    assert client.get(_url(event)).status_code == 404
    assert client.post(_url(event)).status_code == 404
    assert _state(event) == Event.State.RUNNING
