"""REQ-REG-17: a swimmer can ask to be found only by their own groups."""

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied

from registry.models import GroupMembership, SwimmerChange
from registry.services import update_swimmer_details
from registry.visibility import possible_matches, search_swimmers

pytestmark = pytest.mark.django_db


@pytest.fixture
def org_a(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def org_b(make_organizer, group_b):
    return make_organizer("org_b", group_b)


@pytest.fixture
def private(make_swimmer, group_a):
    s = make_swimmer("Alex", "Example", email="alex.example@example.com", only_my_groups=True)
    GroupMembership.objects.create(swimmer=s, group=group_a)
    return s


def ids(results):
    return [r.swimmer_id for r in results]


def test_req_reg_17_default_is_findable_by_all_groups(make_swimmer, group_a, org_b):
    s = make_swimmer("Alex", "Example")
    GroupMembership.objects.create(swimmer=s, group=group_a)
    assert s.only_my_groups is False
    assert ids(search_swimmers(org_b, "Alex")) == [s.id]


def test_req_reg_17_hidden_from_other_groups_search(private, org_b):
    assert search_swimmers(org_b, "Alex") == []


def test_req_reg_17_hidden_from_other_groups_match_check(private, org_b):
    assert possible_matches(org_b, "Alex", "Example", "") == []
    assert possible_matches(org_b, "Someone", "Else", "alex.example@example.com") == []


def test_req_reg_17_own_groups_still_find_them(private, org_a):
    assert ids(search_swimmers(org_a, "Alex")) == [private.id]
    assert ids(possible_matches(org_a, "Alex", "Example", "")) == [private.id]


def test_req_reg_17_organizer_in_several_groups_finds_them_once(private, group_a, group_b):
    org = get_user_model().objects.create_user("org_ab", password="x-test-pass-1")
    group_a.organizers.add(org)
    group_b.organizers.add(org)
    GroupMembership.objects.create(swimmer=private, group=group_b)

    assert ids(search_swimmers(org, "Alex")) == [private.id]


def test_req_reg_17_super_user_finds_them(private):
    admin = get_user_model().objects.create_superuser("admin", password="x-test-pass-1")
    assert ids(search_swimmers(admin, "Alex")) == [private.id]


def test_req_reg_17_other_swimmers_still_found(private, make_swimmer, org_b):
    other = make_swimmer("Alex", "Other")
    assert ids(search_swimmers(org_b, "Alex")) == [other.id]


def test_req_reg_17_own_group_organizer_sets_flag_with_history(make_swimmer, group_a, org_a):
    s = make_swimmer("Alex", "Example")
    GroupMembership.objects.create(swimmer=s, group=group_a)

    update_swimmer_details(org_a, s, only_my_groups=True)

    s.refresh_from_db()
    assert s.only_my_groups is True
    change = SwimmerChange.objects.get(swimmer=s)
    assert (change.field, change.old_value, change.new_value) == (
        "only_my_groups",
        "False",
        "True",
    )


def test_req_reg_17_other_group_cannot_change_flag(private, org_b):
    with pytest.raises(PermissionDenied):
        update_swimmer_details(org_b, private, only_my_groups=False)
