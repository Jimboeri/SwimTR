"""Group-scoped access for organizers (P2-10): REQ-ROL-02, REQ-SEC-02, REQ-REG-11."""

import datetime
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.urls import reverse

from events.models import Event, EventEntry
from events.visibility import can_manage_event, entries_for_user, events_for_user
from registry.models import GroupMembership, SwimGroup, Wristband
from registry.visibility import (
    can_manage_group,
    groups_for_user,
    search_swimmers,
    swimmers_for_user,
    wristbands_for_user,
)
from tagging.models import Device, Review, TagEvent
from tagging.visibility import devices_for_user, reviews_for_user, tag_events_for_user

pytestmark = pytest.mark.django_db

T0 = datetime.datetime(2026, 1, 10, 9, 0, tzinfo=datetime.UTC)


def populate(group, swimmer, n):
    """One of everything for a group, all linked to the given swimmer."""
    GroupMembership.objects.get_or_create(swimmer=swimmer, group=group)
    band = Wristband.objects.create(issuing_group=group, tag_uid=f"0000000{n}", label=str(n))
    event = Event.objects.create(group=group, name=f"Event {n}", date=T0.date())
    entry = EventEntry.objects.create(event=event, swimmer=swimmer)
    _, token_hash = Device.new_token()
    device = Device.objects.create(event=event, label="Exit", token_hash=token_hash)
    tag = TagEvent.objects.create(
        scan_uuid=uuid.uuid4(),
        device=device,
        event=event,
        tag_uid=band.tag_uid,
        entry=entry,
        action="in",
        outcome="matched",
        device_time=T0,
    )
    review = Review.objects.create(
        entry=entry,
        previous_status="in_water",
        previous_needs_review=False,
        new_status="out",
        reason="Checked",
    )
    return {"band": band, "event": event, "entry": entry, "device": device, "tag": tag,
            "review": review}  # fmt: skip


@pytest.fixture
def world(group_a, group_b, make_swimmer, make_organizer):
    group_c = SwimGroup.objects.create(name="Test Group C")
    swimmer_a = make_swimmer("Alex", "Alpha", phone="000 000 0001")
    swimmer_b = make_swimmer("Bo", "Bravo", phone="000 000 0002")
    swimmer_c = make_swimmer("Cam", "Charlie", phone="000 000 0003")
    shared = make_swimmer("Sam", "Shared", phone="000 000 0004")  # swims with A and C
    data = {
        "a": populate(group_a, swimmer_a, 1),
        "b": populate(group_b, swimmer_b, 2),
        "c": populate(group_c, swimmer_c, 3),
    }
    GroupMembership.objects.create(swimmer=shared, group=group_a)
    GroupMembership.objects.create(swimmer=shared, group=group_c)
    shared_c_entry = EventEntry.objects.create(event=data["c"]["event"], swimmer=shared)
    return {
        "groups": (group_a, group_b, group_c),
        "swimmers": (swimmer_a, swimmer_b, swimmer_c, shared),
        "data": data,
        "shared_c_entry": shared_c_entry,
        "org_ab": make_organizer("org_ab", group_a, group_b),  # two groups
        "org_a2": make_organizer("org_a2", group_a),  # co-organizer of A
        "org_c": make_organizer("org_c", group_c),
    }


def scoped(world, key, *groups):
    return {world["data"][g][key] for g in groups}


SCOPES = [
    ("band", wristbands_for_user),
    ("event", events_for_user),
    ("entry", entries_for_user),
    ("device", devices_for_user),
    ("tag", tag_events_for_user),
    ("review", reviews_for_user),
]


@pytest.mark.parametrize(("key", "scope"), SCOPES)
def test_req_sec_02_organizer_in_two_groups_sees_both_and_not_a_third(world, key, scope):
    assert set(scope(world["org_ab"])) == scoped(world, key, "a", "b")


@pytest.mark.parametrize(("key", "scope"), SCOPES)
def test_req_rol_02_co_organizers_see_the_same_group_data(world, key, scope):
    assert set(scope(world["org_a2"])) == scoped(world, key, "a")


@pytest.mark.parametrize(("key", "scope"), SCOPES)
def test_req_sec_02_anonymous_sees_nothing(world, key, scope):
    assert not scope(AnonymousUser()).exists()


@pytest.mark.parametrize(("key", "scope"), SCOPES)
def test_super_user_sees_everything(world, key, scope):
    admin = get_user_model().objects.create_superuser("admin", password="x-test-pass-1")
    assert scoped(world, key, "a", "b", "c") <= set(scope(admin))


def test_req_sec_02_groups_for_organizer_in_two_groups(world):
    group_a, group_b, _ = world["groups"]
    assert set(groups_for_user(world["org_ab"])) == {group_a, group_b}


def test_req_rol_02_can_manage_group_and_event(world):
    group_a, group_b, group_c = world["groups"]
    for org in (world["org_ab"], world["org_a2"]):  # equal access
        assert can_manage_group(org, group_a)
        assert can_manage_event(org, world["data"]["a"]["event"])
        assert not can_manage_group(org, group_c)
        assert not can_manage_event(org, world["data"]["c"]["event"])
    assert can_manage_group(world["org_ab"], group_b)
    assert not can_manage_group(world["org_a2"], group_b)
    assert not can_manage_group(AnonymousUser(), group_a)


def test_req_prv_02_full_swimmer_records_only_for_own_groups(world):
    swimmer_a, swimmer_b, swimmer_c, shared = world["swimmers"]
    assert set(swimmers_for_user(world["org_ab"])) == {swimmer_a, swimmer_b, shared}
    assert set(swimmers_for_user(world["org_c"])) == {swimmer_c, shared}
    assert not swimmers_for_user(AnonymousUser()).exists()


def test_req_reg_16_shared_swimmer_entries_stay_with_the_running_group(world):
    # The shared swimmer's entry in group C's event is not visible to group A.
    assert world["shared_c_entry"] not in entries_for_user(world["org_a2"])
    assert world["shared_c_entry"] in entries_for_user(world["org_c"])


def test_req_reg_11_search_is_the_only_window_on_other_groups(world):
    # org_c can find group A's swimmer by search (limited summary) but has no full record.
    swimmer_a = world["swimmers"][0]
    [summary] = search_swimmers(world["org_c"], "Alex")
    assert (summary.swimmer_id, summary.in_my_groups) == (swimmer_a.id, False)
    assert swimmer_a not in swimmers_for_user(world["org_c"])


def test_organizers_cannot_open_the_admin(client, world):
    client.force_login(world["org_ab"])
    response = client.get(reverse("admin:index"))
    assert response.status_code == 302  # redirected to the admin login
    assert "/admin/login/" in response["Location"]
