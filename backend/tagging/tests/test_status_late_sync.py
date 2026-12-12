"""Status engine P2-07a: clock-offset correction (REQ-OFF-05, REQ-STA-10) and scans
that reach the server after a review (REQ-REV-05)."""

import datetime
import uuid
from unittest import mock

import pytest

from events.models import Event, EventEntry
from events.services import open_event, start_event
from tagging.models import Device, Review, TagEvent
from tagging.status import (
    IN_WATER,
    OUT,
    Correction,
    Reason,
    Scan,
    compute_status,
    recalculate_entry,
    server_clock,
)

T0 = datetime.datetime(2026, 1, 10, 9, 0, tzinfo=datetime.UTC)
WINDOW = datetime.timedelta(seconds=30)


def at(minutes: float) -> datetime.datetime:
    return T0 + datetime.timedelta(minutes=minutes)


def reasons(result) -> list[str]:
    return [f.reason for f in result.flags]


# --- REQ-REV-05: pure function ----------------------------------------------------


def test_req_rev_05_late_tag_out_contradicting_review_reflags():
    # The organizer confirmed In water at 09:30, but a tag-out made at 09:20 on an
    # offline phone only arrives at 09:40.
    scans = [
        Scan(1, "in", at(0), received=at(0)),
        Scan(2, "out", at(20), received=at(40)),
    ]
    result = compute_status(scans, [Correction(IN_WATER, at(30), id=1)])

    assert result.status == IN_WATER
    assert result.needs_review is True
    assert [(f.reason, f.scan_id) for f in result.flags] == [(Reason.SCAN_AFTER_REVIEW, 2)]


def test_req_rev_05_late_tag_out_agreeing_with_review_does_not_reflag():
    # Phone offline at the exit; the organizer confirmed by radio and set Out at 09:30.
    # The tag-out made at 09:20 then arrives: it agrees, so no second look is needed.
    scans = [
        Scan(1, "in", at(0), received=at(0)),
        Scan(2, "out", at(20), received=at(40)),
    ]
    result = compute_status(scans, [Correction(OUT, at(30), id=1)])

    assert (result.status, result.needs_review) == (OUT, False)


def test_req_rev_05_late_scan_that_would_raise_a_flag_reflags():
    # Organizer confirmed In water at 09:30; a repeated tag-in made at 09:10 arrives later.
    scans = [
        Scan(1, "in", at(0), device_id=1, received=at(0)),
        Scan(2, "in", at(10), device_id=2, received=at(40)),
    ]
    result = compute_status(scans, [Correction(IN_WATER, at(30))])

    assert (result.status, reasons(result)) == (IN_WATER, [Reason.SCAN_AFTER_REVIEW])


def test_req_rev_05_late_scan_that_changes_nothing_does_not_reflag():
    # A late duplicate read changes neither status nor flags, so the review stands.
    scans = [
        Scan(1, "in", at(0), device_id=1, received=at(0)),
        Scan(2, "in", at(0.1), device_id=1, received=at(40)),
    ]
    result = compute_status(scans, [Correction(IN_WATER, at(30))], duplicate_window=WINDOW)

    assert (result.status, result.needs_review) == (IN_WATER, False)
    assert result.duplicates == (2,)


def test_req_rev_05_scan_received_before_the_review_is_resolved_by_it():
    scans = [
        Scan(1, "in", at(0), received=at(0)),
        Scan(2, "in", at(10), received=at(11)),  # repeated tag-in, seen by the organizer
    ]
    result = compute_status(scans, [Correction(OUT, at(30))])

    assert (result.status, result.needs_review) == (OUT, False)


def test_req_rev_05_scan_made_after_the_review_follows_the_normal_rules():
    scans = [
        Scan(1, "in", at(0), received=at(0)),
        Scan(2, "in", at(40), received=at(50)),
    ]
    result = compute_status(scans, [Correction(OUT, at(30))])

    # Out + tag-in in a single-leg event is a re-entry, not a late scan.
    assert (result.status, reasons(result)) == (IN_WATER, [Reason.RE_ENTRY])


def test_req_rev_05_a_later_review_clears_the_reflag():
    scans = [
        Scan(1, "in", at(0), received=at(0)),
        Scan(2, "out", at(20), received=at(40)),
    ]
    reviews = [Correction(IN_WATER, at(30), id=1), Correction(OUT, at(45), id=2)]
    result = compute_status(scans, reviews)

    assert (result.status, result.needs_review) == (OUT, False)


def test_req_rev_05_scan_with_unknown_receive_time_never_counts_as_late():
    scans = [Scan(1, "in", at(0)), Scan(2, "out", at(20))]
    result = compute_status(scans, [Correction(OUT, at(30))])

    assert result.needs_review is False


def test_req_rev_05_reflag_is_not_confirmed_safe_even_when_out():
    # Same status as the review, but the late scan raises a flag, so it doesn't agree.
    # Safety bias: the swimmer shows Out, but the flag keeps them off "confirmed safe".
    scans = [
        Scan(1, "out", at(5), received=at(40)),  # tag-out without tag-in, synced late
    ]
    result = compute_status(scans, [Correction(OUT, at(30))])

    assert (result.status, result.needs_review) == (OUT, True)


# --- REQ-OFF-05 / REQ-STA-10: database --------------------------------------------


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def entry(group_a, org, make_swimmer):
    event = Event.objects.create(
        group=group_a, name="Test", date=T0.date(), mode=Event.Mode.SINGLE_TAG_IN
    )
    event = start_event(open_event(event, org), org)
    return EventEntry.objects.create(event=event, swimmer=make_swimmer())


def make_device(entry, label):
    _, token_hash = Device.new_token()
    return Device.objects.create(event=entry.event, label=label, token_hash=token_hash)


def add_scan(entry, device, action, device_time, offset_ms=None, received=None):
    with mock.patch("django.utils.timezone.now", return_value=received or device_time):
        return TagEvent.objects.create(
            scan_uuid=uuid.uuid4(),
            device=device,
            event=entry.event,
            tag_uid="DEADBEEF",
            entry=entry,
            action=action,
            outcome="matched",
            device_time=device_time,
            clock_offset_ms=offset_ms,
        )


def add_review(entry, org, new_status, when):
    with mock.patch("django.utils.timezone.now", return_value=when):
        return Review.objects.create(
            entry=entry,
            reviewer=org,
            previous_status=entry.status,
            previous_needs_review=entry.needs_review,
            new_status=new_status,
            reason="Checked on the beach",
        )


def test_req_off_05_server_clock_applies_the_recorded_offset():
    tag = TagEvent(device_time=at(10), clock_offset_ms=-90_000)
    assert server_clock(tag) == at(8.5)
    assert server_clock(TagEvent(device_time=at(10))) == at(10)


@pytest.mark.django_db
def test_req_sta_10_offset_corrects_order_across_devices(entry):
    # The entry phone's clock is 5 minutes fast: its 09:10 tag-in really happened at
    # 09:05, before the exit phone's 09:07 tag-out.
    entry_phone = make_device(entry, "Entry")
    exit_phone = make_device(entry, "Exit")
    add_scan(entry, entry_phone, "in", at(10), offset_ms=-5 * 60_000, received=at(11))
    add_scan(entry, exit_phone, "out", at(7), offset_ms=0, received=at(11))

    result = recalculate_entry(entry)

    assert (result.status, result.needs_review) == (OUT, False)


@pytest.mark.django_db
def test_req_sta_10_without_an_offset_device_time_is_used(entry):
    entry_phone = make_device(entry, "Entry")
    exit_phone = make_device(entry, "Exit")
    add_scan(entry, entry_phone, "in", at(10), received=at(11))
    add_scan(entry, exit_phone, "out", at(7), received=at(11))

    result = recalculate_entry(entry)

    # Uncorrected order is out-then-in: flagged, never shown as safe.
    assert result.status == IN_WATER
    assert result.needs_review is True


@pytest.mark.django_db
def test_req_rev_05_late_synced_scan_reflags_end_to_end(entry, org):
    phone = make_device(entry, "Exit")
    add_scan(entry, phone, "in", at(0), offset_ms=0, received=at(0))
    add_review(entry, org, IN_WATER, at(30))
    late = add_scan(entry, phone, "out", at(20), offset_ms=0, received=at(40))

    result = recalculate_entry(entry)

    entry.refresh_from_db()
    assert (entry.status, entry.needs_review) == (IN_WATER, True)
    assert [(f.reason, f.scan_id) for f in result.flags] == [(Reason.SCAN_AFTER_REVIEW, late.id)]


@pytest.mark.django_db
def test_req_rev_05_offset_decides_whether_a_scan_predates_the_review(entry, org):
    # Device time 09:35 looks after the 09:30 review, but the phone is 10 minutes fast:
    # the scan was really made at 09:25 and only arrived at 09:40.
    phone = make_device(entry, "Exit")
    add_scan(entry, phone, "in", at(0), offset_ms=0, received=at(0))
    add_review(entry, org, IN_WATER, at(30))
    add_scan(entry, phone, "out", at(35), offset_ms=-10 * 60_000, received=at(40))

    result = recalculate_entry(entry)

    # The review still sets the status, but the organizer is asked to look again.
    assert (result.status, reasons(result)) == (IN_WATER, [Reason.SCAN_AFTER_REVIEW])
