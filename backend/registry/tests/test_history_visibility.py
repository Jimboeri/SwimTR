"""Swimmer change history and cross-group visibility (spec §5.1)."""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError

from registry.models import SwimmerChange, Wristband
from registry.services import update_swimmer_details
from registry.visibility import (
    can_see_full_record,
    search_swimmers,
    visible_memberships,
    visible_personal_bands,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def setup(make_swimmer, make_organizer, group_a, group_b, join):
    """Swimmer `shared` is in groups A and B; `only_b` is only in group B."""
    shared = make_swimmer(
        "Alex", "Testperson", phone="000 000 0123", birth_month=3, birth_year=1990
    )
    only_b = make_swimmer("Alexis", "Testerson", phone="000 000 0456")
    join(shared, group_a, notes="Group A note")
    join(shared, group_b, notes="Group B note")
    join(only_b, group_b)
    org_a = make_organizer("org_a", group_a)
    org_b = make_organizer("org_b", group_b)
    return {"shared": shared, "only_b": only_b, "org_a": org_a, "org_b": org_b}


# --- REQ-REG-14 change history ----------------------------------------------------


def test_req_reg_14_change_records_who_what_and_previous_value(setup):
    swimmer, org_a = setup["shared"], setup["org_a"]

    changes = update_swimmer_details(
        org_a, swimmer, emergency_contact_phone="000 000 0999", first_name="Alex"
    )

    assert len(changes) == 1  # first_name unchanged, not recorded
    change = SwimmerChange.objects.get(swimmer=swimmer)
    assert change.field == "emergency_contact_phone"
    assert change.old_value == "000 000 0123"
    assert change.new_value == "000 000 0999"
    assert change.changed_by == org_a
    assert change.changed_at is not None
    swimmer.refresh_from_db()
    assert swimmer.emergency_contact_phone == "000 000 0999"


def test_req_reg_14_any_group_of_the_swimmer_can_edit_shared_details(setup):
    update_swimmer_details(setup["org_b"], setup["shared"], last_name="Testperson-Smith")
    setup["shared"].refresh_from_db()
    assert setup["shared"].last_name == "Testperson-Smith"


def test_req_reg_14_organizer_of_another_group_cannot_edit(setup):
    with pytest.raises(PermissionDenied):
        update_swimmer_details(setup["org_a"], setup["only_b"], first_name="Changed")
    setup["only_b"].refresh_from_db()
    assert setup["only_b"].first_name == "Alexis"
    assert not SwimmerChange.objects.exists()


def test_req_reg_14_group_notes_are_not_shared_details(setup):
    with pytest.raises(ValueError):
        update_swimmer_details(setup["org_a"], setup["shared"], notes="x")


def test_invalid_change_is_not_saved_or_recorded(setup):
    with pytest.raises(ValidationError):
        update_swimmer_details(setup["org_a"], setup["shared"], birth_month=13)
    setup["shared"].refresh_from_db()
    assert setup["shared"].birth_month == 3
    assert not SwimmerChange.objects.exists()


def test_change_history_is_append_only(setup):
    (change,) = update_swimmer_details(setup["org_a"], setup["shared"], first_name="Al")
    change.new_value = "tampered"
    with pytest.raises(ValueError):
        change.save()
    with pytest.raises(ValueError):
        change.delete()


# --- REQ-PRV-02 full record -------------------------------------------------------


def test_req_prv_02_full_record_only_for_organizers_of_the_swimmers_groups(setup):
    assert can_see_full_record(setup["org_a"], setup["shared"])
    assert can_see_full_record(setup["org_b"], setup["only_b"])
    assert not can_see_full_record(setup["org_a"], setup["only_b"])


def test_req_prv_02_super_user_sees_everything(setup):
    admin = get_user_model().objects.create_superuser("admin", password="x-test-pass-9")
    assert can_see_full_record(admin, setup["only_b"])


def test_anonymous_user_sees_nothing(setup):
    anon = AnonymousUser()
    assert not can_see_full_record(anon, setup["shared"])
    assert search_swimmers(anon, "Alex") == []


# --- REQ-REG-10 / 11 search -------------------------------------------------------


def test_req_reg_10_search_finds_swimmers_in_all_groups(setup):
    results = search_swimmers(setup["org_a"], "ale")
    assert {r.name for r in results} == {"Alex Testperson", "Alexis Testerson"}


def test_req_reg_10_every_search_word_must_match(setup):
    results = search_swimmers(setup["org_a"], "alex testerson")
    assert [r.name for r in results] == ["Alexis Testerson"]


def test_req_reg_11_results_show_only_limited_fields(setup):
    (result,) = search_swimmers(setup["org_a"], "Alexis")

    assert result.name == "Alexis Testerson"
    assert result.phone_last3 == "456"
    assert result.in_my_groups is False
    fields = set(vars(result))
    assert fields == {
        "swimmer_id",
        "name",
        "birth_month",
        "birth_year",
        "phone_last3",
        "in_my_groups",
    }


def test_req_reg_11_results_flag_swimmers_in_my_groups(setup):
    results = {r.name: r for r in search_swimmers(setup["org_a"], "Alex")}
    assert results["Alex Testperson"].in_my_groups is True
    assert results["Alexis Testerson"].in_my_groups is False


def test_empty_search_returns_nothing(setup):
    assert search_swimmers(setup["org_a"], "   ") == []


# --- REQ-REG-11 other groups and notes stay hidden --------------------------------


def test_req_reg_11_organizer_sees_only_own_groups_memberships_and_notes(setup):
    memberships = list(visible_memberships(setup["org_a"], setup["shared"]))
    assert [m.notes for m in memberships] == ["Group A note"]


def test_req_reg_11_organizer_of_unrelated_group_sees_no_memberships(setup):
    assert not visible_memberships(setup["org_a"], setup["only_b"]).exists()


# --- REQ-WRB-11 personal bands of shared swimmers ---------------------------------


def test_req_wrb_11_other_group_sees_band_label_and_issuing_group(setup, group_a):
    Wristband.objects.create(
        issuing_group=group_a,
        tag_uid="DEADBEEF",
        label="A-23",
        kind="personal",
        allocated_swimmer=setup["shared"],
        status="allocated",
    )

    (band,) = visible_personal_bands(setup["org_b"], setup["shared"])
    assert (band.label, band.issuing_group.name) == ("A-23", "Test Group A")


def test_personal_bands_hidden_from_unrelated_organizers(setup, group_b):
    Wristband.objects.create(
        issuing_group=group_b,
        tag_uid="CAFEF00D",
        kind="personal",
        allocated_swimmer=setup["only_b"],
        status="allocated",
    )
    assert not visible_personal_bands(setup["org_a"], setup["only_b"]).exists()
