"""Swimmer email (P2-03b): required, shared, hidden from other groups, used to find
possible duplicates. All addresses are obviously fake (example.com)."""

import dataclasses

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from registry.models import GroupMembership, SwimmerChange
from registry.services import update_swimmer_details
from registry.visibility import SwimmerSummary, possible_matches, search_swimmers

pytestmark = pytest.mark.django_db


@pytest.fixture
def org_a(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def org_b(make_organizer, group_b):
    return make_organizer("org_b", group_b)


@pytest.fixture
def swimmer(make_swimmer, group_a):
    s = make_swimmer("Alex", "Example", email="alex.example@example.com")
    GroupMembership.objects.create(swimmer=s, group=group_a)
    return s


# --- Required, not unique ---------------------------------------------------------


def test_req_reg_01_email_is_required(make_swimmer):
    # Database constraint: no input path can store a swimmer without an email.
    with pytest.raises(IntegrityError), transaction.atomic():
        make_swimmer(email="")
    with pytest.raises(IntegrityError), transaction.atomic():
        make_swimmer(email="   ")  # blank after stripping


def test_req_reg_01_email_must_be_valid(make_swimmer):
    s = make_swimmer(email="ok@example.com")
    s.email = "not-an-email"
    with pytest.raises(ValidationError):
        s.full_clean()


def test_req_prv_01_several_swimmers_can_share_an_email(make_swimmer):
    # e.g. two juniors with a parent's address
    make_swimmer("Sam", "Example", email="family@example.com")
    make_swimmer("Jo", "Example", email="family@example.com")


def test_email_is_stored_without_surrounding_spaces(make_swimmer):
    s = make_swimmer(email="  spaced@example.com ")
    s.refresh_from_db()
    assert s.email == "spaced@example.com"


# --- Shared detail with history (REQ-REG-14) --------------------------------------


def test_req_reg_14_email_change_is_recorded(swimmer, org_a):
    update_swimmer_details(org_a, swimmer, email="alex.new@example.com")

    swimmer.refresh_from_db()
    assert swimmer.email == "alex.new@example.com"
    change = SwimmerChange.objects.get(swimmer=swimmer)
    assert (change.field, change.old_value, change.new_value, change.changed_by) == (
        "email",
        "alex.example@example.com",
        "alex.new@example.com",
        org_a,
    )


def test_req_reg_14_invalid_email_change_is_rejected(swimmer, org_a):
    with pytest.raises(ValidationError):
        update_swimmer_details(org_a, swimmer, email="not-an-email")
    assert not SwimmerChange.objects.exists()


def test_req_prv_02_other_group_cannot_change_email(swimmer, org_b):
    from django.core.exceptions import PermissionDenied

    with pytest.raises(PermissionDenied):
        update_swimmer_details(org_b, swimmer, email="hijack@example.com")


# --- Hidden from other groups (REQ-REG-11, REQ-PRV-02) ----------------------------


def test_req_reg_11_search_summary_has_no_email(swimmer, org_b):
    fields = {f.name for f in dataclasses.fields(SwimmerSummary)}
    assert "email" not in fields

    [result] = search_swimmers(org_b, "Alex")
    assert "alex.example@example.com" not in repr(result)


# --- Duplicate check (REQ-REG-13) -------------------------------------------------


def test_req_reg_13_same_email_is_a_possible_match(swimmer, org_b):
    matches = possible_matches(org_b, "Alexandra", "Different", "ALEX.Example@example.com ")

    assert [m.swimmer_id for m in matches] == [swimmer.id]
    assert matches[0].in_my_groups is False
    assert "alex.example@example.com" not in repr(matches[0])  # address not revealed


def test_req_reg_13_same_name_is_a_possible_match(swimmer, org_b):
    matches = possible_matches(org_b, "alex", "EXAMPLE", "someone.else@example.com")
    assert [m.swimmer_id for m in matches] == [swimmer.id]


def test_req_reg_13_different_name_and_email_is_no_match(swimmer, org_b):
    assert possible_matches(org_b, "Robin", "Other", "robin@example.com") == []


def test_req_reg_13_blank_email_matches_on_name_only(swimmer, make_swimmer, org_a):
    make_swimmer("Robin", "Other", email="robin@example.com")
    matches = possible_matches(org_a, "Alex", "Example", "  ")
    assert [m.swimmer_id for m in matches] == [swimmer.id]
    assert matches[0].in_my_groups is True


def test_possible_matches_needs_a_logged_in_user(swimmer):
    from django.contrib.auth.models import AnonymousUser

    assert possible_matches(AnonymousUser(), "Alex", "Example", "alex.example@example.com") == []
