"""Confirmed safe (spec §8.3) and event counts (REQ-MON-01)."""

import datetime
import uuid

import pytest

from events.models import Event, EventEntry
from tagging.counts import EventCounts, event_counts, not_confirmed_safe_entries
from tagging.models import Device, TagEvent

pytestmark = pytest.mark.django_db

T0 = datetime.datetime(2026, 1, 10, 9, 0, tzinfo=datetime.UTC)
IN, OUT, NOT_EXPECTED = "in_water", "out", "not_expected"


@pytest.fixture
def event(group_a):
    return Event.objects.create(group=group_a, name="Test", date=T0.date())


@pytest.fixture
def add(event, make_swimmer):
    n = 0

    def _add(status, needs_review=False, active=True, last=None):
        nonlocal n
        n += 1
        swimmer = make_swimmer("Test", last or f"Swimmer{n:02d}", phone=f"000 000 {n:04d}")
        return EventEntry.objects.create(
            event=event,
            swimmer=swimmer,
            status=status,
            needs_review=needs_review,
            active=active,
        )

    return _add


def scan(event, outcome, entry=None):
    _, token_hash = Device.new_token()
    device, _ = Device.objects.get_or_create(
        event=event, label="Exit 1", defaults={"token_hash": token_hash}
    )
    return TagEvent.objects.create(
        scan_uuid=uuid.uuid4(),
        device=device,
        event=event,
        tag_uid="DEADBEEF",
        entry=entry,
        action="in",
        outcome=outcome,
        device_time=T0,
    )


# --- §8.3 confirmed safe ----------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "needs_review", "safe"),
    [
        (OUT, False, True),
        (NOT_EXPECTED, False, True),
        (IN, False, False),
        (OUT, True, False),  # flagged but out: still not confirmed safe
        (NOT_EXPECTED, True, False),
        (IN, True, False),
    ],
)
def test_sta_8_3_confirmed_safe(add, status, needs_review, safe):
    entry = add(status, needs_review)

    assert entry.is_confirmed_safe is safe
    # The query and the property must agree.
    in_query = EventEntry.objects.filter(EventEntry.CONFIRMED_SAFE, pk=entry.pk).exists()
    assert in_query is safe


# --- REQ-MON-01 counts ------------------------------------------------------------


def test_req_mon_01_counts(event, add):
    add(IN)
    add(IN)
    add(OUT)
    add(OUT, needs_review=True)  # flagged but out
    add(NOT_EXPECTED)
    add(NOT_EXPECTED, needs_review=True)

    assert event_counts(event) == EventCounts(
        not_confirmed_safe=4,
        registered=6,
        in_water=2,
        out=2,
        not_expected=2,
        flagged=2,
        unknown_band_scans=0,
    )


def test_req_mon_01_empty_event(event):
    assert event_counts(event) == EventCounts(0, 0, 0, 0, 0, 0, 0)


def test_req_mon_01_unknown_lost_and_retired_band_scans_are_counted(event, add):
    entry = add(IN)
    scan(event, "matched", entry)
    scan(event, "unknown_band")
    scan(event, "inactive_band")

    assert event_counts(event).unknown_band_scans == 2


def test_req_mon_01_counts_only_this_event(event, add, group_b):
    add(IN)
    other = Event.objects.create(group=group_b, name="Other", date=T0.date())
    scan(other, "unknown_band")

    counts = event_counts(event)
    assert (counts.registered, counts.unknown_band_scans) == (1, 0)


def test_req_reg_08_inactive_safe_entry_is_not_counted(event, add):
    add(IN)
    add(NOT_EXPECTED, active=False)  # did not start

    counts = event_counts(event)
    assert (counts.registered, counts.not_expected, counts.not_confirmed_safe) == (1, 0, 1)


def test_req_reg_08_inactive_entry_in_the_water_is_still_counted(event, add):
    # Safety bias: marked did-not-start, but then tagged in. Never drop them.
    add(IN, active=False)
    add(OUT, needs_review=True, active=False)

    counts = event_counts(event)
    assert (counts.not_confirmed_safe, counts.registered, counts.in_water, counts.flagged) == (
        2,
        2,
        1,
        1,
    )


def test_counts_add_up(event, add):
    for status in (IN, OUT, NOT_EXPECTED, OUT):
        add(status)
    add(IN, active=False)
    add(OUT, active=False)

    c = event_counts(event)
    assert c.in_water + c.out + c.not_expected == c.registered == 5


# --- Not-confirmed-safe list (REQ-MON-02, REQ-EVT-08) -----------------------------


def test_req_mon_02_not_safe_list_in_water_first_then_by_name(event, add):
    flagged_a = add(OUT, needs_review=True, last="Adams")
    in_z = add(IN, last="Young")
    in_b = add(IN, last="Brown")
    add(OUT, last="Clark")  # safe: not listed
    inactive_in = add(IN, active=False, last="Evans")  # inactive but in the water: listed

    assert list(not_confirmed_safe_entries(event)) == [in_b, inactive_in, in_z, flagged_a]
