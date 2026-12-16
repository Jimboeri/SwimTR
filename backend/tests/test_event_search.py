"""Search all swimmers and add to an event (P4-02a): REQ-REG-10/11/12/17, REQ-SEC-02.
All personal data is obviously fake."""

import datetime

import pytest
from django.urls import reverse

from events.models import Event, EventEntry
from events.services import close_event, open_event, start_event
from registry.models import GroupMembership

pytestmark = pytest.mark.django_db


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def event(group_a):
    return Event.objects.create(
        group=group_a,
        name="Test Swim",
        date=datetime.date(2027, 1, 9),
        mode=Event.Mode.SINGLE_TAG_IN,
    )


@pytest.fixture
def theirs(make_swimmer, join, group_b):
    """A swimmer only in group B, with details group A must not see."""
    swimmer = make_swimmer("Alex", "Otherclub", phone="000 000 0456", birth_year=1990)
    join(swimmer, group_b, notes="Group B private note")
    return swimmer


def _url(name, event, **query):
    url = reverse(f"organizer:{name}", args=[event.pk])
    if query:
        url += "?" + "&".join(f"{k}={v}" for k, v in query.items())
    return url


def test_req_reg_10_search_finds_other_groups_swimmers(client, org, event, theirs):
    client.force_login(org)

    response = client.get(_url("event_swimmers", event, q="alex"))

    assert [s.swimmer_id for s in response.context["found"]] == [theirs.pk]


def test_req_reg_11_results_show_only_the_limited_summary(client, org, event, theirs):
    client.force_login(org)

    response = client.get(_url("event_swimmers", event, q="otherclub"))

    text = response.content.decode()
    find = text[text.index('id="find"') :]
    assert "Alex Otherclub" in find
    assert "1990" in find and "456" in find
    assert theirs.email not in text
    assert "Test Contact" not in text
    assert "Group B private note" not in text
    assert "Test Group B" not in text


def test_req_reg_12_add_from_search_creates_membership_and_entry(
    client, org, event, group_a, theirs
):
    client.force_login(org)

    response = client.post(_url("event_swimmers_add_found", event), {"swimmer_id": theirs.pk})

    assert response.url == _url("event_swimmers", event)
    membership = GroupMembership.objects.get(swimmer=theirs, group=group_a)
    assert membership.added_by == org
    entry = EventEntry.objects.get(event=event, swimmer=theirs)
    assert entry.added_by == org
    # Now group A's organizers see the full record (REQ-PRV-02).
    page = client.get(reverse("organizer:swimmer", args=[group_a.pk, theirs.pk]))
    assert page.status_code == 200


def test_add_from_search_twice_adds_once(client, org, event, theirs):
    client.force_login(org)

    client.post(_url("event_swimmers_add_found", event), {"swimmer_id": theirs.pk})
    response = client.post(
        _url("event_swimmers_add_found", event), {"swimmer_id": theirs.pk}, follow=True
    )

    assert "is already entered" in response.content.decode()
    assert EventEntry.objects.filter(event=event, swimmer=theirs).count() == 1


def test_already_entered_result_is_marked(client, org, event, theirs):
    client.force_login(org)
    client.post(_url("event_swimmers_add_found", event), {"swimmer_id": theirs.pk})

    response = client.get(_url("event_swimmers", event, q="otherclub"))

    assert "Already entered" in response.content.decode()


def test_req_reg_17_only_my_groups_swimmer_not_found_or_added(client, org, event, theirs):
    theirs.only_my_groups = True
    theirs.save()
    client.force_login(org)

    search = client.get(_url("event_swimmers", event, q="alex"))
    add = client.post(_url("event_swimmers_add_found", event), {"swimmer_id": theirs.pk})

    assert search.context["found"] == []
    assert add.status_code == 404
    assert not GroupMembership.objects.filter(swimmer=theirs, group=event.group).exists()
    assert not EventEntry.objects.exists()


def test_req_reg_09_add_from_search_while_running(client, org, event, theirs):
    start_event(open_event(event, org), org)
    client.force_login(org)

    client.post(_url("event_swimmers_add_found", event), {"swimmer_id": theirs.pk})

    assert EventEntry.objects.filter(event=event, swimmer=theirs).exists()


def test_closed_event_adds_nothing_from_search(client, org, event, theirs):
    close_event(start_event(open_event(event, org), org), org)
    client.force_login(org)

    response = client.post(
        _url("event_swimmers_add_found", event), {"swimmer_id": theirs.pk}, follow=True
    )

    assert "The event is closed" in response.content.decode()
    assert not GroupMembership.objects.filter(swimmer=theirs, group=event.group).exists()
    assert not EventEntry.objects.exists()


def test_req_sec_02_other_groups_event_not_reachable(
    client, make_organizer, group_b, event, theirs
):
    client.force_login(make_organizer("org_b", group_b))

    response = client.post(_url("event_swimmers_add_found", event), {"swimmer_id": theirs.pk})

    assert response.status_code == 404
    assert not EventEntry.objects.exists()
