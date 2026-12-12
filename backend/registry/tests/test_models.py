"""Model rules for groups, swimmers and wristbands. Test data is obviously fake."""

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError

from registry.models import GroupMembership, SwimGroup, Swimmer, Wristband

pytestmark = pytest.mark.django_db


@pytest.fixture
def group_a():
    return SwimGroup.objects.create(name="Test Group A")


@pytest.fixture
def group_b():
    return SwimGroup.objects.create(name="Test Group B")


@pytest.fixture
def swimmer():
    return Swimmer.objects.create(
        first_name="Test",
        last_name="Swimmer",
        email="test.swimmer@example.com",
        emergency_contact_name="Test Contact",
        emergency_contact_phone="000 000 0123",
    )


def make_band(group, uid, **kwargs):
    return Wristband.objects.create(issuing_group=group, tag_uid=uid, **kwargs)


# --- Organizers and groups -------------------------------------------------------


def test_req_rol_01_group_has_several_organizers_and_organizer_has_several_groups(group_a, group_b):
    user_model = get_user_model()
    org1 = user_model.objects.create_user("organizer1", password="x-test-pass-1")
    org2 = user_model.objects.create_user("organizer2", password="x-test-pass-2")

    group_a.organizers.add(org1, org2)
    group_b.organizers.add(org1)

    assert set(group_a.organizers.all()) == {org1, org2}
    assert set(org1.swim_groups.all()) == {group_a, group_b}


# --- Shared swimmer register ------------------------------------------------------


def test_swimmer_is_one_shared_record_across_groups(swimmer, group_a, group_b):
    GroupMembership.objects.create(swimmer=swimmer, group=group_a, group_swimmer_id="A-1")
    GroupMembership.objects.create(swimmer=swimmer, group=group_b, group_swimmer_id="B-7")

    assert Swimmer.objects.count() == 1
    assert set(swimmer.groups.all()) == {group_a, group_b}


def test_swimmer_can_join_a_group_only_once(swimmer, group_a):
    GroupMembership.objects.create(swimmer=swimmer, group=group_a)
    with pytest.raises(IntegrityError), transaction.atomic():
        GroupMembership.objects.create(swimmer=swimmer, group=group_a)


def test_group_swimmer_id_is_unique_within_group_but_may_be_blank(swimmer, group_a):
    other = Swimmer.objects.create(
        first_name="Other",
        last_name="Swimmer",
        email="other.swimmer@example.com",
        emergency_contact_name="Test Contact",
        emergency_contact_phone="000 000 0456",
    )
    third = Swimmer.objects.create(
        first_name="Third",
        last_name="Swimmer",
        email="third.swimmer@example.com",
        emergency_contact_name="Test Contact",
        emergency_contact_phone="000 000 0789",
    )
    GroupMembership.objects.create(swimmer=swimmer, group=group_a, group_swimmer_id="")
    GroupMembership.objects.create(swimmer=other, group=group_a, group_swimmer_id="")  # ok

    GroupMembership.objects.create(swimmer=third, group=group_a, group_swimmer_id="A-1")
    with pytest.raises(IntegrityError), transaction.atomic():
        GroupMembership.objects.filter(swimmer=other).update(group_swimmer_id="A-1")


def test_req_prv_01_birth_month_requires_birth_year(swimmer):
    swimmer.birth_month = 5
    swimmer.birth_year = None
    with pytest.raises(IntegrityError), transaction.atomic():
        swimmer.save()


def test_req_reg_11_phone_last3_ignores_formatting(swimmer):
    swimmer.emergency_contact_phone = "+64 (0)00-000-0123"
    assert swimmer.phone_last3 == "123"


# --- Wristbands -------------------------------------------------------------------


def test_tag_uid_is_normalised_on_save(group_a):
    band = make_band(group_a, "04:a2:3b:1c:5d:6e:80")
    band.refresh_from_db()
    assert band.tag_uid == "04A23B1C5D6E80"


def test_tag_uid_is_unique_regardless_of_input_format(group_a, group_b):
    make_band(group_a, "04:a2:3b:1c:5d:6e:80")
    with pytest.raises(IntegrityError), transaction.atomic():
        make_band(group_b, "04A23B1C5D6E80")


def test_req_wrb_10_swimmer_can_have_several_personal_bands_from_different_groups(
    swimmer, group_a, group_b
):
    make_band(group_a, "DEADBEEF", kind="personal", allocated_swimmer=swimmer, status="allocated")
    make_band(group_b, "CAFEF00D", kind="personal", allocated_swimmer=swimmer, status="allocated")

    bands = swimmer.personal_bands.all()
    assert bands.count() == 2
    assert {b.issuing_group for b in bands} == {group_a, group_b}


def test_req_wrb_11_band_keeps_its_issuing_group(swimmer, group_a, group_b):
    band = make_band(
        group_a, "DEADBEEF", kind="personal", allocated_swimmer=swimmer, status="allocated"
    )
    GroupMembership.objects.create(swimmer=swimmer, group=group_b)

    band.refresh_from_db()
    assert band.issuing_group == group_a


def test_req_reg_06_only_allocated_personal_bands_identify_the_swimmer(swimmer, group_a):
    active = make_band(
        group_a, "DEADBEEF", kind="personal", allocated_swimmer=swimmer, status="allocated"
    )
    lost = make_band(group_a, "CAFEF00D", kind="personal", allocated_swimmer=swimmer, status="lost")
    pool = make_band(group_a, "0BADF00D", kind="pool")

    assert active.identifies_swimmer
    assert not lost.identifies_swimmer
    assert not pool.identifies_swimmer


def test_pool_band_cannot_be_allocated_to_a_swimmer(swimmer, group_a):
    with pytest.raises(IntegrityError), transaction.atomic():
        make_band(group_a, "DEADBEEF", kind="pool", allocated_swimmer=swimmer)


def test_allocated_status_needs_personal_band_with_swimmer(group_a):
    with pytest.raises(IntegrityError), transaction.atomic():
        make_band(group_a, "DEADBEEF", kind="personal", status="allocated")


def test_available_band_is_not_linked_to_a_swimmer(swimmer, group_a):
    with pytest.raises(IntegrityError), transaction.atomic():
        make_band(
            group_a, "DEADBEEF", kind="personal", allocated_swimmer=swimmer, status="available"
        )


def test_handed_out_status_only_for_pool_bands(swimmer, group_a):
    with pytest.raises(IntegrityError), transaction.atomic():
        make_band(
            group_a, "DEADBEEF", kind="personal", allocated_swimmer=swimmer, status="handed_out"
        )


def test_group_with_wristbands_cannot_be_deleted(group_a):
    make_band(group_a, "DEADBEEF")
    with pytest.raises(ProtectedError), transaction.atomic():
        group_a.delete()
