"""Review screen (P4-12): spec §9 REQ-REV-01..05, REQ-EVT-11, REQ-SEC-02.
All personal data is obviously fake."""

import datetime
import uuid

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from events.entries import add_swimmers, set_active
from events.models import Event, EventEntry
from tagging import review_list
from tagging.models import Device, Review, TagEvent
from tagging.reviews import StaleReview, entry_version, record_review
from tagging.status import evaluate_entry, recalculate_entry

pytestmark = pytest.mark.django_db

Status = EventEntry.Status


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def event(group_a):
    return Event.objects.create(
        group=group_a,
        name="Test Swim",
        date=datetime.date(2027, 1, 9),
        state=Event.State.RUNNING,
    )


@pytest.fixture
def entries(org, event, make_swimmer, join, group_a):
    swimmers = []
    for name in ["Alex", "Blair", "Casey"]:
        swimmer = make_swimmer(name, "Testperson")
        join(swimmer, group_a)
        swimmers.append(swimmer)
    return {e.swimmer.first_name: e for e in add_swimmers(org, event, swimmers)}


@pytest.fixture
def device(event):
    return Device.objects.create(event=event, label="Exit 1", token_hash="0" * 64)


def _scan(device, entry, action, when):
    tag = TagEvent.objects.create(
        scan_uuid=uuid.uuid4(),
        device=device,
        event=entry.event,
        tag_uid="04A1B2C3",
        entry=entry,
        action=action,
        outcome=TagEvent.Outcome.MATCHED,
        device_time=when,
    )
    recalculate_entry(entry)
    entry.refresh_from_db()
    return tag


def _url(event):
    return reverse("organizer:event_review", args=[event.pk])


def _post(client, event, entry, status, reason, version=None):
    return client.post(
        _url(event),
        {
            "entry": entry.pk,
            "status": status,
            "reason": reason,
            "version": entry_version(entry) if version is None else version,
        },
    )


# --- The list (REQ-REV-01/04) ------------------------------------------------------


def test_req_rev_01_flagged_first_with_reason_and_scan(entries, device, event):
    tag = _scan(device, entries["Casey"], "out", timezone.now())  # out without in
    rows = review_list.rows(event)
    assert [r.entry.swimmer.first_name for r in rows] == ["Casey", "Alex", "Blair"]
    flag = rows[0].flags[0]
    assert flag.reason == "Tagged out without tagging in"
    assert flag.scan == tag and flag.scan.device.label == "Exit 1"
    assert rows[1].flags == []


def test_req_rev_01_page_shows_flag_reason_and_phone(client, org, entries, device, event):
    _scan(device, entries["Casey"], "out", timezone.now())
    client.force_login(org)
    response = client.get(_url(event))
    html = response.content.decode()
    assert "Needs review (1)" in html
    assert "Tagged out without tagging in" in html
    assert "Tag-out on Exit 1" in html
    assert "Everyone else" in html


def test_req_rev_05_late_scan_shows_when_received(org, entries, device, event):
    alex = entries["Alex"]
    record_review(org, alex, Status.OUT, "Test: seen on the beach")
    # A tag-in made before the review, received after it.
    _scan(device, alex, "in", timezone.now() - datetime.timedelta(minutes=5))
    row = review_list.rows(event)[0]
    assert row.entry == alex and row.flags[0].late
    assert "after the last review" in row.flags[0].reason


def test_req_reg_08_did_not_start_left_out_unless_not_safe(org, entries, device, event):
    set_active(org, entries["Blair"], False, "")
    names = [r.entry.swimmer.first_name for r in review_list.rows(event)]
    assert "Blair" not in names


def test_evaluate_entry_does_not_save(entries, device):
    alex = entries["Alex"]
    _scan(device, alex, "in", timezone.now())
    EventEntry.objects.filter(pk=alex.pk).update(status=Status.OUT)
    alex.refresh_from_db()
    assert evaluate_entry(alex).status == Status.IN_WATER
    alex.refresh_from_db()
    assert alex.status == Status.OUT


# --- Resolving and setting a status (REQ-REV-02/03) --------------------------------


def test_req_rev_02_resolve_creates_review_and_clears_flag(client, org, entries, device, event):
    casey = entries["Casey"]
    _scan(device, casey, "out", timezone.now())
    client.force_login(org)
    response = _post(client, event, casey, Status.OUT, "Test: swam without tagging in")
    assert response.status_code == 302
    casey.refresh_from_db()
    assert casey.status == Status.OUT and not casey.needs_review
    review = Review.objects.get(entry=casey)
    assert review.reviewer == org and review.previous_needs_review
    assert TagEvent.objects.filter(entry=casey).count() == 1  # scans untouched


def test_req_rev_03_manual_status_for_any_swimmer(client, org, entries, device, event):
    alex = entries["Alex"]
    _scan(device, alex, "in", timezone.now())
    client.force_login(org)
    _post(client, event, alex, Status.OUT, "Test: left by boat")
    alex.refresh_from_db()
    assert alex.status == Status.OUT and alex.is_confirmed_safe


def test_req_rev_03_reason_required(client, org, entries, event):
    client.force_login(org)
    response = _post(client, event, entries["Alex"], Status.IN_WATER, "   ")
    assert response.status_code == 200
    assert "Give a reason" in response.content.decode()
    assert not Review.objects.exists()


def test_invalid_status_refused(client, org, entries, event):
    client.force_login(org)
    response = _post(client, event, entries["Alex"], "safe", "Test: reason")
    assert response.status_code == 200
    assert "Choose a status" in response.content.decode()
    assert not Review.objects.exists()


def test_review_refused_when_a_scan_arrived_after_page_opened(client, org, entries, device, event):
    alex = entries["Alex"]
    seen = entry_version(alex)
    _scan(device, alex, "in", timezone.now())  # arrives while the page is open
    client.force_login(org)
    response = _post(client, event, alex, Status.OUT, "Test: reason", version=seen)
    assert response.status_code == 302
    assert not Review.objects.exists()
    alex.refresh_from_db()
    assert alex.status == Status.IN_WATER


def test_stale_review_raises_in_service(org, entries, device):
    alex = entries["Alex"]
    seen = entry_version(alex)
    _scan(device, alex, "in", timezone.now())
    with pytest.raises(StaleReview):
        record_review(org, alex, Status.OUT, "Test: reason", expected_version=seen)
    assert isinstance(StaleReview("x"), ValidationError)


# --- After close (REQ-EVT-11) --------------------------------------------------------


def test_req_evt_11_review_after_close_is_marked(client, org, entries, event):
    Event.objects.filter(pk=event.pk).update(state=Event.State.CLOSED)
    client.force_login(org)
    response = client.get(_url(event))
    assert "The event is closed" in response.content.decode()
    _post(client, event, entries["Alex"], Status.OUT, "Test: late correction")
    assert Review.objects.get().post_close
    html = client.get(_url(event)).content.decode()
    assert "after close" in html and "Test: late correction" in html


# --- Access and links ----------------------------------------------------------------


def test_req_sec_02_other_groups_cannot_review(client, make_organizer, group_b, entries, event):
    client.force_login(make_organizer("org_b", group_b))
    assert client.get(_url(event)).status_code == 404
    response = _post(client, event, entries["Alex"], Status.OUT, "Test: reason")
    assert response.status_code == 404
    assert not Review.objects.exists()


def test_review_linked_from_event_and_dashboard(client, org, entries, device, event):
    _scan(device, entries["Casey"], "out", timezone.now())
    client.force_login(org)
    url = _url(event)
    event_page = client.get(reverse("organizer:event", args=[event.pk])).content.decode()
    assert url in event_page and "1 flagged" in event_page
    dashboard = client.get(reverse("organizer:event_dashboard", args=[event.pk]))
    assert url in dashboard.content.decode()
