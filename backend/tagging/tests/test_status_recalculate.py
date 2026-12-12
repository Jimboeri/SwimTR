"""recalculate_entry: the status engine against real database records."""

import datetime
import uuid

import pytest

from events.models import Event, EventEntry
from events.services import open_event, start_event
from tagging.models import Device, Review, TagEvent
from tagging.status import Reason, recalculate_entry

pytestmark = pytest.mark.django_db

T0 = datetime.datetime(2026, 1, 10, 9, 0, tzinfo=datetime.UTC)


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


def make_running_event(group, org, mode):
    event = Event.objects.create(group=group, name="Test", date=T0.date(), mode=mode)
    return start_event(open_event(event, org), org)


@pytest.fixture
def setup(group_a, org, make_swimmer):
    event = make_running_event(group_a, org, Event.Mode.SINGLE_TAG_IN)
    entry = EventEntry.objects.create(event=event, swimmer=make_swimmer())
    _, token_hash = Device.new_token()
    device = Device.objects.create(event=event, label="Exit 1", token_hash=token_hash)
    return entry, device


def add_scan(entry, device, action, minute, outcome="matched"):
    return TagEvent.objects.create(
        scan_uuid=uuid.uuid4(),
        device=device,
        event=entry.event,
        tag_uid="DEADBEEF",
        entry=entry if outcome == "matched" else None,
        action=action,
        outcome=outcome,
        device_time=T0 + datetime.timedelta(minutes=minute),
    )


def test_recalculate_saves_status_on_the_entry(setup):
    entry, device = setup
    add_scan(entry, device, "in", 1)

    result = recalculate_entry(entry)

    entry.refresh_from_db()
    assert entry.status == result.status == "in_water"
    assert entry.needs_review is False


def test_req_sta_02_flag_is_saved_with_its_reason(setup):
    entry, device = setup
    tag = add_scan(entry, device, "out", 1)

    result = recalculate_entry(entry)

    entry.refresh_from_db()
    assert (entry.status, entry.needs_review) == ("out", True)
    assert [(f.reason, f.scan_id) for f in result.flags] == [
        (Reason.TAG_OUT_WITHOUT_TAG_IN, tag.id)
    ]


def test_req_tag_04_unknown_band_scans_are_ignored(setup):
    entry, device = setup
    TagEvent.objects.create(
        scan_uuid=uuid.uuid4(),
        device=device,
        event=entry.event,
        tag_uid="CAFEF00D",
        action="out",
        outcome="unknown_band",
        device_time=T0,
    )
    recalculate_entry(entry)
    entry.refresh_from_db()
    assert (entry.status, entry.needs_review) == ("not_expected", False)


def test_req_rev_02_review_record_clears_flag(setup, org):
    entry, device = setup
    add_scan(entry, device, "out", 1)
    recalculate_entry(entry)
    entry.refresh_from_db()
    Review.objects.create(
        entry=entry,
        reviewer=org,
        previous_status=entry.status,
        previous_needs_review=entry.needs_review,
        new_status="out",
        reason="Checked on the beach, swimmer is out",
    )

    recalculate_entry(entry)

    entry.refresh_from_db()
    assert (entry.status, entry.needs_review) == ("out", False)


def test_req_sta_06_multi_leg_mode_comes_from_the_event(group_a, org, make_swimmer):
    event = make_running_event(group_a, org, Event.Mode.MULTI_LEG)
    entry = EventEntry.objects.create(event=event, swimmer=make_swimmer())
    _, token_hash = Device.new_token()
    device = Device.objects.create(event=event, label="Exit 1", token_hash=token_hash)
    for minute, action in enumerate(["in", "out", "in"], start=1):
        add_scan(entry, device, action, minute)

    recalculate_entry(entry)

    entry.refresh_from_db()
    assert (entry.status, entry.needs_review) == ("in_water", False)


def test_status_is_reproducible_from_history(setup):
    # REQ-STA-10: recalculating again gives the same answer.
    entry, device = setup
    add_scan(entry, device, "in", 1)
    add_scan(entry, device, "in", 2)
    first = recalculate_entry(entry)
    assert recalculate_entry(entry) == first


# --- P2-07: auto-start and duplicate window through the database ------------------


def test_req_sta_08_starting_an_auto_start_event_puts_active_entries_in_water(
    group_a, org, make_swimmer
):
    event = Event.objects.create(
        group=group_a, name="Auto", date=T0.date(), mode=Event.Mode.SINGLE_AUTO
    )
    swimming = EventEntry.objects.create(event=event, swimmer=make_swimmer("Swimming"))
    dns = EventEntry.objects.create(event=event, swimmer=make_swimmer("DNS"), active=False)

    start_event(open_event(event, org), org)

    swimming.refresh_from_db()
    dns.refresh_from_db()
    assert swimming.status == "in_water"
    assert dns.status == "not_expected"  # REQ-REG-08: inactive entries excluded


def test_tag_in_required_event_start_changes_nobody(setup):
    entry, _ = setup  # setup event is single-leg, tag-in required, already started
    recalculate_entry(entry)
    entry.refresh_from_db()
    assert entry.status == "not_expected"


def test_duplicate_window_comes_from_the_group(setup, group_a):
    entry, device = setup
    add_scan(entry, device, "in", 0)
    TagEvent.objects.create(
        scan_uuid=uuid.uuid4(),
        device=device,
        event=entry.event,
        tag_uid="DEADBEEF",
        entry=entry,
        action="in",
        outcome="matched",
        device_time=T0 + datetime.timedelta(seconds=20),
    )

    assert recalculate_entry(entry).needs_review is False  # default 30s: duplicate

    group_a.duplicate_window_seconds = 10
    group_a.save()
    entry.refresh_from_db()
    assert recalculate_entry(entry).needs_review is True  # now a repeated tag-in
