"""Event lifecycle, phases and entries (spec §6). Test data is obviously fake."""

import datetime

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from events.models import Event, EventEntry
from events.services import (
    InvalidTransition,
    close_event,
    open_event,
    start_event,
    start_next_phase,
)
from events.visibility import events_for_user, swimmer_entries_for_user
from registry.models import Wristband

pytestmark = pytest.mark.django_db

DAY = datetime.date(2026, 1, 10)


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def make_event(group_a, org):
    def _make(mode=Event.Mode.SINGLE_AUTO, group=None, name="Test Swim"):
        return Event.objects.create(
            group=group or group_a, name=name, date=DAY, mode=mode, created_by=org
        )

    return _make


# --- REQ-EVT-04..06 lifecycle -----------------------------------------------------


def test_new_event_starts_in_draft(make_event):
    assert make_event().state == Event.State.DRAFT


def test_full_lifecycle_records_who_and_when(make_event, org):
    event = make_event()

    event = open_event(event, org)
    assert (event.state, event.opened_by) == ("open", org)
    event = start_event(event, org)
    assert (event.state, event.started_by) == ("running", org)
    event = close_event(event, org)
    assert (event.state, event.closed_by) == ("closed", org)
    assert event.opened_at <= event.started_at <= event.closed_at


@pytest.mark.parametrize(
    "steps, action",
    [
        ([], start_event),  # REQ-EVT-04: Draft can't run
        ([], close_event),
        ([open_event], close_event),  # Open must run before close
        ([open_event, start_event], open_event),
        ([open_event, start_event, close_event], start_event),  # Closed is final
        ([open_event, start_event, close_event], open_event),
    ],
)
def test_only_allowed_transitions(make_event, org, steps, action):
    event = make_event()
    for step in steps:
        event = step(event, org)
    before = event.state

    with pytest.raises(InvalidTransition):
        action(event, org)
    event.refresh_from_db()
    assert event.state == before


# --- REQ-EVT-07 one live event per group ------------------------------------------


def test_req_evt_07_group_has_at_most_one_open_or_running_event(make_event, org):
    first = open_event(make_event(name="First"), org)
    second = make_event(name="Second")

    with pytest.raises(InvalidTransition) as excinfo:
        open_event(second, org)
    assert excinfo.value.code == "group_has_live_event"

    start_event(first, org)
    with pytest.raises(InvalidTransition):
        open_event(second, org)


def test_req_evt_07_next_event_can_open_after_close(make_event, org):
    first = start_event(open_event(make_event(name="First"), org), org)
    close_event(first, org)

    second = open_event(make_event(name="Second"), org)
    assert second.state == Event.State.OPEN


def test_req_evt_07_other_groups_are_independent(make_event, org, group_b, make_organizer):
    org_b = make_organizer("org_b", group_b)
    open_event(make_event(name="A"), org)

    event_b = open_event(make_event(name="B", group=group_b), org_b)
    assert event_b.state == Event.State.OPEN


# --- Phases (REQ-EVT-03, REQ-EVT-06) ----------------------------------------------


def test_req_evt_06_multi_leg_start_creates_phase_1(make_event, org):
    event = start_event(open_event(make_event(Event.Mode.MULTI_LEG), org), org)
    assert event.current_phase.number == 1


def test_req_evt_06_start_phase_ends_current_and_increments(make_event, org):
    event = start_event(open_event(make_event(Event.Mode.MULTI_LEG), org), org)

    phase2 = start_next_phase(event, org)

    assert phase2.number == 2
    phase1 = event.phases.get(number=1)
    assert phase1.ended_at is not None
    assert event.current_phase == phase2


def test_closing_ends_the_current_phase(make_event, org):
    event = start_event(open_event(make_event(Event.Mode.MULTI_LEG), org), org)
    close_event(event, org)
    assert event.phases.get(number=1).ended_at is not None


def test_single_leg_event_has_no_phases(make_event, org):
    event = start_event(open_event(make_event(Event.Mode.SINGLE_TAG_IN), org), org)
    assert event.current_phase is None
    with pytest.raises(InvalidTransition):
        start_next_phase(event, org)


def test_phase_can_only_start_while_running(make_event, org):
    event = open_event(make_event(Event.Mode.MULTI_LEG), org)
    with pytest.raises(InvalidTransition):
        start_next_phase(event, org)


# --- Entries ----------------------------------------------------------------------


def test_swimmer_entered_once_per_event(make_event, make_swimmer):
    event, swimmer = make_event(), make_swimmer()
    EventEntry.objects.create(event=event, swimmer=swimmer)
    with pytest.raises(IntegrityError), transaction.atomic():
        EventEntry.objects.create(event=event, swimmer=swimmer)


def test_new_entry_defaults(make_event, make_swimmer):
    entry = EventEntry.objects.create(event=make_event(), swimmer=make_swimmer())
    assert entry.active is True
    assert entry.status == EventEntry.Status.NOT_EXPECTED
    assert entry.needs_review is False


@pytest.fixture
def pool_band(group_a):
    return Wristband.objects.create(issuing_group=group_a, tag_uid="0BADF00D", kind="pool")


def test_req_reg_05_pool_band_on_one_entry_per_event(make_event, make_swimmer, pool_band):
    event = make_event()
    EventEntry.objects.create(event=event, swimmer=make_swimmer("One"), pool_band=pool_band)
    with pytest.raises(IntegrityError), transaction.atomic():
        EventEntry.objects.create(event=event, swimmer=make_swimmer("Two"), pool_band=pool_band)


def test_req_wrb_04_uncollected_pool_band_cannot_be_used_in_another_event(
    make_event, make_swimmer, pool_band, group_b
):
    first = make_event(name="First")
    other = Event.objects.create(group=group_b, name="Other", date=DAY, mode=Event.Mode.SINGLE_AUTO)
    entry = EventEntry.objects.create(event=first, swimmer=make_swimmer("One"), pool_band=pool_band)

    with pytest.raises(IntegrityError), transaction.atomic():
        EventEntry.objects.create(event=other, swimmer=make_swimmer("Two"), pool_band=pool_band)

    entry.band_collected_at = timezone.now()
    entry.save()
    EventEntry.objects.create(event=other, swimmer=make_swimmer("Two"), pool_band=pool_band)


# --- REQ-REG-16 event data stays with its group -----------------------------------


def test_req_reg_16_organizer_sees_only_own_groups_events_for_shared_swimmer(
    make_event, make_swimmer, make_organizer, group_a, group_b, join, org
):
    swimmer = make_swimmer()
    join(swimmer, group_a)
    join(swimmer, group_b)
    org_b = make_organizer("org_b", group_b)
    event_a = make_event(name="A swim")
    event_b = make_event(name="B swim", group=group_b)
    EventEntry.objects.create(event=event_a, swimmer=swimmer)
    EventEntry.objects.create(event=event_b, swimmer=swimmer)

    assert [e.event.name for e in swimmer_entries_for_user(org, swimmer)] == ["A swim"]
    assert [e.event.name for e in swimmer_entries_for_user(org_b, swimmer)] == ["B swim"]
    assert list(events_for_user(org)) == [event_a]
