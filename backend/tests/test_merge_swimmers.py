"""Merge duplicate swimmers (P4-18): REQ-REG-15, REQ-REG-07. All data is obviously fake."""

import datetime
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.utils import timezone

from events.models import Event, EventEntry
from registry.merge import MergeRefused, check, merge
from registry.models import BandChange, GroupMembership, Swimmer, SwimmerChange, Wristband
from registry.services import update_swimmer_details
from registry.visibility import search_swimmers
from tagging.models import Device, TagEvent

pytestmark = pytest.mark.django_db

State = Event.State


@pytest.fixture
def admin_user(db):
    return get_user_model().objects.create_superuser(
        "super", email="super@example.com", password="x-test-pass-1"
    )


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def pair(make_swimmer, group_a, group_b, join):
    keep = make_swimmer("Ann", "Test", email="ann.one@example.com")
    drop = make_swimmer("Anne", "Test", email="ann.two@example.com")
    join(keep, group_a, notes="Keeps time well")
    join(drop, group_a, notes="Likes cold water")
    join(drop, group_b, notes="Group B note")
    return keep, drop


def _event(group, name, state=State.CLOSED):
    return Event.objects.create(group=group, name=name, date=datetime.date(2026, 3, 1), state=state)


def _scan(entry):
    device = Device.objects.create(
        event=entry.event, label="Test phone", token_hash=uuid.uuid4().hex
    )
    return TagEvent.objects.create(
        scan_uuid=uuid.uuid4(),
        device=device,
        event=entry.event,
        entry=entry,
        tag_uid="04A1B2C3",
        action=TagEvent.Action.TAG_IN,
        outcome=TagEvent.Outcome.MATCHED,
        device_time=timezone.now(),
    )


def test_req_reg_15_everything_moves(admin_user, org, pair, group_a, group_b):
    keep, drop = pair
    update_swimmer_details(org, drop, email="ann.three@example.com")
    entry = EventEntry.objects.create(event=_event(group_a, "Closed swim"), swimmer=drop)
    scan = _scan(entry)
    band = Wristband.objects.create(
        issuing_group=group_a,
        tag_uid="04D4E5F6",
        label="P7",
        kind=Wristband.Kind.PERSONAL,
        status=Wristband.Status.ALLOCATED,
        allocated_swimmer=drop,
    )

    merge(admin_user, keep, drop)

    entry.refresh_from_db()
    assert entry.swimmer == keep
    scan.refresh_from_db()
    assert scan.entry_id == entry.pk  # REQ-REG-07: the TagEvent keeps its entry
    assert set(keep.groups.all()) == {group_a, group_b}
    notes = GroupMembership.objects.get(swimmer=keep, group=group_a).notes
    assert notes == "Keeps time well\nLikes cold water"
    assert not GroupMembership.objects.filter(swimmer=drop).exists()
    band.refresh_from_db()
    assert band.allocated_swimmer == keep
    assert BandChange.objects.filter(band=band, old_swimmer=drop, new_swimmer=keep).exists()
    fields = set(SwimmerChange.objects.filter(swimmer=keep).values_list("field", flat=True))
    assert {"email", "merged_from"} <= fields

    stub = Swimmer.objects.get(pk=drop.pk)
    assert stub.merged_into == keep
    assert stub.full_name == f"Merged into swimmer {keep.pk}"
    assert "ann.two" not in stub.email and stub.emergency_contact_phone == ""
    assert [s.swimmer_id for s in search_swimmers(admin_user, "Merged")] == []


def test_req_reg_15_conflict_with_history_refused(admin_user, pair, group_a):
    keep, drop = pair
    event = _event(group_a, "Shared swim")
    keep_entry = EventEntry.objects.create(event=event, swimmer=keep)
    drop_entry = EventEntry.objects.create(event=event, swimmer=drop)
    _scan(keep_entry)
    _scan(drop_entry)
    result = check(keep, drop)
    assert [c.event for c in result.blocking] == [event]
    assert not result.ok
    with pytest.raises(MergeRefused, match="Shared swim"):
        merge(admin_user, keep, drop)
    assert EventEntry.objects.get(pk=drop_entry.pk).swimmer == drop
    assert Swimmer.objects.get(pk=drop.pk).merged_into is None


def test_req_reg_15_empty_duplicate_entry_removed(admin_user, pair, group_a):
    keep, drop = pair
    event = _event(group_a, "Next swim", state=State.DRAFT)
    keep_entry = EventEntry.objects.create(event=event, swimmer=keep)
    drop_entry = EventEntry.objects.create(event=event, swimmer=drop)
    result = check(keep, drop)
    assert result.ok and result.conflicts[0].remove == drop_entry
    merge(admin_user, keep, drop)
    assert list(EventEntry.objects.filter(event=event)) == [keep_entry]


def test_req_reg_15_empty_entry_in_started_event_blocks(admin_user, pair, group_a):
    keep, drop = pair
    event = _event(group_a, "Running swim", state=State.RUNNING)
    EventEntry.objects.create(event=event, swimmer=keep)
    EventEntry.objects.create(event=event, swimmer=drop)
    assert check(keep, drop).blocking


def test_req_reg_15_super_user_only_and_not_twice(admin_user, org, pair):
    keep, drop = pair
    with pytest.raises(PermissionDenied):
        merge(org, keep, drop)
    merge(admin_user, keep, drop)
    with pytest.raises(MergeRefused):
        merge(admin_user, keep, Swimmer.objects.get(pk=drop.pk))
    with pytest.raises(MergeRefused):
        merge(admin_user, keep, keep)


def test_req_reg_15_only_my_groups_kept(admin_user, pair):
    keep, drop = pair
    Swimmer.objects.filter(pk=drop.pk).update(only_my_groups=True)
    drop.refresh_from_db()
    merge(admin_user, keep, drop)
    assert Swimmer.objects.get(pk=keep.pk).only_my_groups


def test_req_reg_15_admin_flow(admin_user, pair, client):
    keep, drop = pair
    client.force_login(admin_user)
    changelist = reverse("admin:registry_swimmer_changelist")
    response = client.post(
        changelist,
        {"action": "merge_two", "_selected_action": [keep.pk, drop.pk]},
    )
    assert response.status_code == 302
    page = client.get(response["Location"])
    assert page.status_code == 200
    assert "Likes cold water" not in page.content.decode()  # group notes not shown
    url = reverse("admin:registry_swimmer_merge")
    done = client.post(url, {"a": keep.pk, "b": drop.pk, "keep": drop.pk})
    assert done.status_code == 302
    assert Swimmer.objects.get(pk=keep.pk).merged_into_id == drop.pk  # kept the chosen one


def test_req_reg_15_merge_page_refused_to_organizers(org, pair, client):
    keep, drop = pair
    org.is_staff = True
    org.save()
    client.force_login(org)
    url = reverse("admin:registry_swimmer_merge")
    client.post(url, {"a": keep.pk, "b": drop.pk, "keep": keep.pk})
    assert Swimmer.objects.get(pk=drop.pk).merged_into is None


def test_merged_history_shows_on_swimmer_page(admin_user, org, pair, client, group_a):
    keep, drop = pair
    merge(admin_user, keep, drop)
    client.force_login(org)
    page = client.get(reverse("organizer:swimmer", args=[group_a.pk, keep.pk]))
    assert page.status_code == 200
    assert "Merged from swimmer" in page.content.decode()
