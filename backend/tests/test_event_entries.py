"""Entering swimmers in an event (P4-05): REQ-REG-03/08/09, REQ-STA-08, REQ-SEC-02.
All personal data is obviously fake."""

import datetime
import uuid

import pytest
from django.urls import reverse

from events.models import Event, EventEntry
from events.services import close_event, open_event, start_event
from tagging.models import Device, TagEvent

pytestmark = pytest.mark.django_db

State = Event.State
Mode = Event.Mode


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def make_event(group_a, org):
    def _make(name="Test Swim", mode=Mode.SINGLE_TAG_IN, group=None, date=None):
        return Event.objects.create(
            group=group or group_a,
            name=name,
            date=date or datetime.date(2027, 1, 9),
            mode=mode,
        )

    return _make


@pytest.fixture
def members(make_swimmer, join, group_a):
    """Three swimmers in group A."""
    swimmers = [make_swimmer("Alice", "Able"), make_swimmer("Bob", "Baker", phone="000 000 0456")]
    swimmers.append(make_swimmer("Carol", "Cole", phone="000 000 0789"))
    for s in swimmers:
        join(s, group_a)
    return swimmers


def _url(name, *objs):
    return reverse(f"organizer:{name}", args=[o.pk for o in objs])


def _running(event, org):
    return start_event(open_event(event, org), org)


# --- Add (REQ-REG-09) -----------------------------------------------------------------


def test_add_ticked_group_swimmers(client, org, make_event, members):
    event = make_event()
    client.force_login(org)

    response = client.post(
        _url("event_swimmers_add", event), {"swimmer": [members[0].pk, members[1].pk]}
    )

    assert response.url == _url("event_swimmers", event)
    entries = EventEntry.objects.filter(event=event)
    assert {e.swimmer for e in entries} == {members[0], members[1]}
    assert all(e.added_by == org and e.active for e in entries)


def test_page_lists_entered_and_not_yet_entered(client, org, make_event, members):
    event = make_event()
    EventEntry.objects.create(event=event, swimmer=members[0])
    client.force_login(org)

    response = client.get(_url("event_swimmers", event))

    assert [e.swimmer for e in response.context["entries"]] == [members[0]]
    assert list(response.context["not_entered"]) == members[1:]


def test_add_skips_already_entered_and_other_groups_swimmers(
    client, org, make_event, members, make_swimmer, join, group_b
):
    event = make_event()
    EventEntry.objects.create(event=event, swimmer=members[0])
    outsider = make_swimmer("Dana", "Outside")
    join(outsider, group_b)
    client.force_login(org)

    client.post(_url("event_swimmers_add", event), {"swimmer": [members[0].pk, outsider.pk]})

    assert [e.swimmer for e in EventEntry.objects.filter(event=event)] == [members[0]]


def test_add_with_nothing_ticked_shows_message(client, org, make_event, members):
    event = make_event()
    client.force_login(org)

    response = client.post(_url("event_swimmers_add", event), {}, follow=True)

    assert "Tick at least one swimmer to add." in response.content.decode()
    assert not EventEntry.objects.exists()


def test_req_reg_09_add_while_running(client, org, make_event, members):
    event = _running(make_event(), org)
    client.force_login(org)

    client.post(_url("event_swimmers_add", event), {"swimmer": [members[0].pk]})

    entry = EventEntry.objects.get(event=event)
    assert entry.status == EventEntry.Status.NOT_EXPECTED  # tag-in required mode


def test_req_sta_08_late_arrival_in_mass_start_is_in_the_water(client, org, make_event, members):
    event = _running(make_event(mode=Mode.SINGLE_AUTO), org)
    client.force_login(org)

    client.post(_url("event_swimmers_add", event), {"swimmer": [members[0].pk]})

    assert EventEntry.objects.get(event=event).status == EventEntry.Status.IN_WATER


def test_closed_event_refuses_changes(client, org, make_event, members):
    event = close_event(_running(make_event(), org), org)
    client.force_login(org)

    response = client.post(
        _url("event_swimmers_add", event), {"swimmer": [members[0].pk]}, follow=True
    )

    assert "The event is closed" in response.content.decode()
    assert not EventEntry.objects.exists()


# --- Copy (REQ-REG-03) ----------------------------------------------------------------


def test_req_reg_03_new_event_starts_empty(make_event, members):
    make_event(name="Last Week")
    event = make_event(name="This Week")

    assert not event.entries.exists()


def test_req_reg_03_copy_from_previous_event(client, org, make_event, members, group_a):
    last = make_event(name="Last Week", date=datetime.date(2027, 1, 2))
    EventEntry.objects.create(event=last, swimmer=members[0])
    EventEntry.objects.create(event=last, swimmer=members[1], active=False)
    event = make_event(name="This Week")
    EventEntry.objects.create(event=event, swimmer=members[1])
    client.force_login(org)

    page = client.get(_url("event_swimmers", event))
    assert list(page.context["previous"]) == [last]

    client.post(_url("event_swimmers_copy", event), {"source": last.pk})

    entries = EventEntry.objects.filter(event=event)
    assert {e.swimmer for e in entries} == {members[0], members[1]}
    # Copied entries start active: "did not start" last week says nothing about today.
    assert all(e.active for e in entries)


def test_copy_skips_swimmers_who_left_the_group(client, org, make_event, members, group_a):
    last = make_event(name="Last Week")
    EventEntry.objects.create(event=last, swimmer=members[0])
    EventEntry.objects.create(event=last, swimmer=members[1])
    members[1].memberships.filter(group=group_a).delete()
    event = make_event(name="This Week")
    client.force_login(org)

    client.post(_url("event_swimmers_copy", event), {"source": last.pk})

    assert [e.swimmer for e in EventEntry.objects.filter(event=event)] == [members[0]]


def test_copy_only_from_own_groups_events(
    client, org, make_event, members, group_b, make_swimmer, join
):
    theirs = make_event(name="Their Swim", group=group_b)
    other = make_swimmer("Dana", "Outside")
    join(other, group_b)
    EventEntry.objects.create(event=theirs, swimmer=other)
    event = make_event()
    client.force_login(org)

    response = client.post(_url("event_swimmers_copy", event), {"source": theirs.pk})

    assert response.status_code == 404
    assert not event.entries.exists()


# --- Inactive (REQ-REG-08) -----------------------------------------------------------


def test_req_reg_08_mark_inactive_and_back(client, org, make_event, members):
    event = make_event()
    entry = EventEntry.objects.create(event=event, swimmer=members[0])
    client.force_login(org)

    client.post(_url("event_entry_active", event, entry), {"active": "0"})
    entry.refresh_from_db()
    assert entry.active is False

    client.post(_url("event_entry_active", event, entry), {"active": "1"})
    entry.refresh_from_db()
    assert entry.active is True


def test_req_reg_08_inactive_is_left_out_of_mass_start(client, org, make_event, members):
    event = make_event(mode=Mode.SINGLE_AUTO)
    entry = EventEntry.objects.create(event=event, swimmer=members[0])
    client.force_login(org)
    client.post(_url("event_entry_active", event, entry), {"active": "0"})

    _running(event, org)

    entry.refresh_from_db()
    assert entry.status == EventEntry.Status.NOT_EXPECTED


def test_req_reg_08_inactive_but_tagged_in_stays_not_confirmed_safe(
    client, org, make_event, members
):
    event = _running(make_event(), org)
    entry = EventEntry.objects.create(event=event, swimmer=members[0])
    _, token_hash = Device.new_token()
    device = Device.objects.create(event=event, label="Entry 1", token_hash=token_hash)
    TagEvent.objects.create(
        scan_uuid=uuid.uuid4(),
        device=device,
        event=event,
        tag_uid="DEADBEEF",
        entry=entry,
        action="in",
        outcome="matched",
        device_time=datetime.datetime.now(datetime.UTC),
    )
    client.force_login(org)

    client.post(_url("event_entry_active", event, entry), {"active": "0"})

    entry.refresh_from_db()
    assert entry.active is False
    assert not entry.is_confirmed_safe


def test_running_event_asks_before_marking_did_not_start(client, org, make_event, members):
    event = _running(make_event(), org)
    EventEntry.objects.create(event=event, swimmer=members[0])
    client.force_login(org)

    page = client.get(_url("event_swimmers", event))

    assert "Only do this if you are sure they are not in the water." in page.content.decode()


# --- Scoping (REQ-SEC-02) -------------------------------------------------------------


def test_req_sec_02_other_groups_event_swimmers_not_reachable(
    client, make_organizer, group_b, make_event, members
):
    event = make_event()
    entry = EventEntry.objects.create(event=event, swimmer=members[0])
    client.force_login(make_organizer("org_b", group_b))

    assert client.get(_url("event_swimmers", event)).status_code == 404
    response = client.post(_url("event_swimmers_add", event), {"swimmer": [members[1].pk]})
    assert response.status_code == 404
    assert client.post(_url("event_swimmers_copy", event), {"source": 1}).status_code == 404
    response = client.post(_url("event_entry_active", event, entry), {"active": "0"})
    assert response.status_code == 404
    entry.refresh_from_db()
    assert entry.active is True
    assert event.entries.count() == 1
