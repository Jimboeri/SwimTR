"""Devices, TagEvents and Reviews (spec §4, §7, §9). Test data is obviously fake."""

import datetime
import uuid

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from events.models import Event, EventEntry
from events.services import open_event, start_event
from tagging.models import AppendOnlyError, Device, Review, TagEvent

pytestmark = pytest.mark.django_db


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def event(group_a, org):
    ev = Event.objects.create(
        group=group_a,
        name="Test Swim",
        date=datetime.date(2026, 1, 10),
        mode=Event.Mode.MULTI_LEG,
    )
    return start_event(open_event(ev, org), org)


@pytest.fixture
def other_event(group_b):
    return Event.objects.create(
        group=group_b, name="Other", date=datetime.date(2026, 1, 10), mode="single_auto"
    )


@pytest.fixture
def entry(event, make_swimmer):
    return EventEntry.objects.create(event=event, swimmer=make_swimmer())


def make_device(event, label="Exit 1"):
    raw, hashed = Device.new_token()
    return Device.objects.create(event=event, label=label, token_hash=hashed), raw


@pytest.fixture
def device(event):
    return make_device(event)[0]


def scan(device, entry=None, action="in", uid="04:a2:3b:1c", outcome=None, **kwargs):
    return TagEvent.objects.create(
        scan_uuid=kwargs.pop("scan_uuid", uuid.uuid4()),
        device=device,
        event=device.event,
        tag_uid=uid,
        entry=entry,
        action=action,
        outcome=outcome or ("matched" if entry else "unknown_band"),
        device_time=kwargs.pop("device_time", timezone.now()),
        **kwargs,
    )


# --- Device -----------------------------------------------------------------------


def test_device_stores_only_a_hash_of_its_token(event):
    device, raw = make_device(event)
    assert raw not in device.token_hash
    assert device.token_matches(raw)
    assert not device.token_matches("wrong-token")


def test_req_dev_03_several_devices_per_event(event):
    make_device(event, "Entry")
    make_device(event, "Exit 1")
    assert event.devices.count() == 2


def test_new_device_is_active_until_revoked(device, org):
    assert device.is_active
    device.revoked_at, device.revoked_by = timezone.now(), org
    device.save()
    assert not device.is_active


# --- TagEvent ---------------------------------------------------------------------


def test_req_tag_03_scan_records_required_fields(device, entry, event):
    when = timezone.now() - datetime.timedelta(seconds=5)
    tag = scan(device, entry, action="out", device_time=when, phase=event.current_phase)

    tag.refresh_from_db()
    assert (tag.device, tag.entry, tag.action) == (device, entry, "out")
    assert tag.device_time == when
    assert tag.server_time >= when
    assert tag.phase == event.current_phase
    assert tag.tag_uid == "04A23B1C"


def test_req_off_04_same_scan_uuid_is_stored_once(device, entry):
    scan_id = uuid.uuid4()
    scan(device, entry, scan_uuid=scan_id)
    with pytest.raises(IntegrityError), transaction.atomic():
        scan(device, entry, scan_uuid=scan_id)


def test_req_tag_04_unknown_band_scan_has_no_entry(device):
    tag = scan(device, uid="DEADBEEF")
    assert (tag.outcome, tag.entry) == ("unknown_band", None)


def test_matched_scan_must_have_an_entry(device):
    with pytest.raises(IntegrityError), transaction.atomic():
        scan(device, outcome="matched")


def test_scan_entry_must_belong_to_the_same_event(device, other_event, make_swimmer):
    foreign = EventEntry.objects.create(event=other_event, swimmer=make_swimmer("Other"))
    with pytest.raises(ValidationError):
        scan(device, foreign)


def test_req_tag_06_collect_is_a_scan_action(device, entry):
    assert scan(device, entry, action="collect").action == "collect"


# --- Append-only (safety audit trail) ---------------------------------------------


def test_tag_event_cannot_be_changed_or_deleted_through_the_model(device, entry):
    tag = scan(device, entry)
    tag.action = "out"
    with pytest.raises(AppendOnlyError):
        tag.save()
    with pytest.raises(AppendOnlyError):
        tag.delete()
    with pytest.raises(AppendOnlyError):
        TagEvent.objects.filter(pk=tag.pk).update(action="out")
    with pytest.raises(AppendOnlyError):
        TagEvent.objects.all().delete()


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE tagging_tagevent SET action = 'out' WHERE id = %s",
        "DELETE FROM tagging_tagevent WHERE id = %s",
    ],
)
def test_database_rejects_changes_to_tag_events_even_with_raw_sql(device, entry, sql):
    tag = scan(device, entry)
    with pytest.raises(IntegrityError, match="append-only"), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(sql, [tag.pk])
    tag.refresh_from_db()
    assert tag.action == "in"


# --- Review -----------------------------------------------------------------------


def make_review(entry, org, reason="Swimmer seen leaving by boat", **kwargs):
    return Review.objects.create(
        entry=entry,
        reviewer=org,
        previous_status=entry.status,
        previous_needs_review=entry.needs_review,
        new_status=kwargs.pop("new_status", "out"),
        reason=reason,
        **kwargs,
    )


def test_req_rev_02_review_records_who_what_and_why(entry, org):
    review = make_review(entry, org)
    assert (review.reviewer, review.previous_status, review.new_status) == (
        org,
        "not_expected",
        "out",
    )
    assert review.created_at is not None
    assert review.post_close is False


def test_req_rev_02_review_needs_a_reason(entry, org):
    with pytest.raises(IntegrityError), transaction.atomic():
        make_review(entry, org, reason="")


def test_review_is_append_only(entry, org):
    review = make_review(entry, org)
    with pytest.raises(AppendOnlyError):
        review.delete()
    with pytest.raises(IntegrityError, match="append-only"), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("UPDATE tagging_review SET reason = 'x' WHERE id = %s", [review.pk])
