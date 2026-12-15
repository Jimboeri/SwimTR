"""Swimmer list and add swimmer (P4-02): REQ-REG-01/13/17, REQ-SEC-02.
All personal data is obviously fake."""

import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from registry.models import GroupMembership, Swimmer
from registry.services import add_existing_swimmer, register_swimmer

pytestmark = pytest.mark.django_db


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


def _url(name, group, **query):
    url = reverse(f"organizer:{name}", args=[group.pk])
    if query:
        url += "?" + "&".join(f"{k}={v}" for k, v in query.items())
    return url


def _form(**overrides):
    data = {
        "first_name": "Test",
        "last_name": "Newswimmer",
        "email": "test.newswimmer@example.com",
        "emergency_contact_name": "Test Contact",
        "emergency_contact_phone": "000 000 0456",
        "birth_month": "",
        "birth_year": "",
        "group_swimmer_id": "",
        "notes": "",
    }
    data.update(overrides)
    return data


# --- List -----------------------------------------------------------------------


def test_list_shows_the_groups_swimmers_only(client, org, group_a, group_b, make_swimmer, join):
    mine = make_swimmer("Alice", "Mine")
    join(mine, group_a, group_swimmer_id="A7")
    theirs = make_swimmer("Bob", "Theirs")
    join(theirs, group_b)
    client.force_login(org)

    response = client.get(_url("group_swimmers", group_a))

    text = response.content.decode()
    assert "Mine, Alice" in text
    assert "A7" in text
    assert "Theirs" not in text
    assert response.context["total"] == 1


def test_list_filter_by_name_or_group_id(client, org, group_a, make_swimmer, join):
    join(make_swimmer("Alice", "Mine"), group_a, group_swimmer_id="A7")
    join(make_swimmer("Carol", "Other"), group_a)
    client.force_login(org)

    by_name = client.get(_url("group_swimmers", group_a, q="ali"))
    by_id = client.get(_url("group_swimmers", group_a, q="a7"))

    assert [m.swimmer.first_name for m in by_name.context["memberships"]] == ["Alice"]
    assert [m.swimmer.first_name for m in by_id.context["memberships"]] == ["Alice"]


def test_req_sec_02_other_groups_swimmer_pages_not_found(client, make_organizer, group_a, group_b):
    outsider = make_organizer("outsider", group_b)
    client.force_login(outsider)

    assert client.get(_url("group_swimmers", group_a)).status_code == 404
    assert client.get(_url("swimmer_add", group_a)).status_code == 404
    assert client.post(_url("swimmer_add", group_a), _form()).status_code == 404
    assert not Swimmer.objects.exists()


# --- Add (REQ-REG-01) -------------------------------------------------------------


def test_req_reg_01_add_new_swimmer_with_required_fields_only(client, org, group_a):
    client.force_login(org)

    response = client.post(_url("swimmer_add", group_a), _form())

    assert response.url == _url("group_swimmers", group_a)
    swimmer = Swimmer.objects.get()
    assert swimmer.full_name == "Test Newswimmer"
    membership = GroupMembership.objects.get()
    assert (membership.group, membership.added_by) == (group_a, org)


def test_add_with_optional_fields(client, org, group_a):
    client.force_login(org)

    client.post(
        _url("swimmer_add", group_a),
        _form(
            birth_month="3",
            birth_year="1990",
            group_swimmer_id=" A12 ",
            notes="Prefers the short course.",
            only_my_groups="on",
        ),
    )

    swimmer = Swimmer.objects.get()
    assert (swimmer.birth_month, swimmer.birth_year, swimmer.only_my_groups) == (3, 1990, True)
    membership = GroupMembership.objects.get()
    assert (membership.group_swimmer_id, membership.notes) == ("A12", "Prefers the short course.")


@pytest.mark.parametrize(
    "field",
    ["first_name", "last_name", "email", "emergency_contact_name", "emergency_contact_phone"],
)
def test_req_reg_01_required_fields(client, org, group_a, field):
    client.force_login(org)

    response = client.post(_url("swimmer_add", group_a), _form(**{field: ""}))

    assert response.context["form"].errors[field]
    assert not Swimmer.objects.exists()


def test_birth_month_needs_a_year(client, org, group_a):
    client.force_login(org)

    response = client.post(_url("swimmer_add", group_a), _form(birth_month="3"))

    assert response.status_code == 200
    assert response.context["form"].errors
    assert not Swimmer.objects.exists()


def test_group_swimmer_id_must_be_unique_in_the_group(client, org, group_a, make_swimmer, join):
    join(make_swimmer("Alice", "Mine"), group_a, group_swimmer_id="A7")
    client.force_login(org)

    response = client.post(_url("swimmer_add", group_a), _form(group_swimmer_id="A7"))

    assert response.context["form"].errors["group_swimmer_id"]
    assert Swimmer.objects.count() == 1


# --- Match check (REQ-REG-13) -----------------------------------------------------


@pytest.fixture
def existing(make_swimmer, join, group_b):
    swimmer = make_swimmer("Test", "Newswimmer", phone="000 000 0789", birth_year=1985)
    join(swimmer, group_b, notes="Group B private note")
    return swimmer


def test_req_reg_13_same_name_shows_matches_with_limited_details(client, org, group_a, existing):
    client.force_login(org)

    # The existing swimmer's contact is "Test Contact" (fixture); the new one differs.
    response = client.post(
        _url("swimmer_add", group_a),
        _form(email="different@example.com", emergency_contact_name="New Contact"),
    )

    assert response.status_code == 200
    [match] = response.context["matches"]
    assert match.swimmer_id == existing.pk
    text = response.content.decode()
    assert "789" in text and "1985" in text
    assert existing.email not in text
    assert "Test Contact" not in text
    assert "Group B private note" not in text
    assert Swimmer.objects.count() == 1  # nothing created yet


def test_req_reg_13_same_email_shows_match_without_revealing_it(client, org, group_a, existing):
    client.force_login(org)

    response = client.post(
        _url("swimmer_add", group_a), _form(first_name="Other", email=existing.email.upper())
    )

    assert [m.swimmer_id for m in response.context["matches"]] == [existing.pk]


def test_req_reg_13_use_existing_adds_membership(client, org, group_a, existing):
    client.force_login(org)

    response = client.post(
        _url("swimmer_add_existing", group_a),
        {**_form(group_swimmer_id="A9", notes="Joined from match"), "swimmer_id": existing.pk},
    )

    assert response.url == _url("group_swimmers", group_a)
    assert Swimmer.objects.count() == 1
    membership = GroupMembership.objects.get(group=group_a)
    assert membership.swimmer == existing
    assert (membership.group_swimmer_id, membership.notes, membership.added_by) == (
        "A9",
        "Joined from match",
        org,
    )


def test_req_reg_13_create_new_anyway(client, org, group_a, existing):
    client.force_login(org)

    response = client.post(_url("swimmer_add", group_a), {**_form(), "confirm_new": "1"})

    assert response.url == _url("group_swimmers", group_a)
    assert Swimmer.objects.count() == 2


def test_match_already_in_group_is_marked(client, org, group_a, existing, join):
    join(existing, group_a)
    client.force_login(org)

    response = client.post(_url("swimmer_add", group_a), _form())

    assert response.context["members"] == {existing.pk}
    assert "Already in" in response.content.decode()


def test_using_a_swimmer_already_in_the_group_changes_nothing(client, org, group_a, existing, join):
    join(existing, group_a, group_swimmer_id="A1")
    client.force_login(org)

    response = client.post(
        _url("swimmer_add_existing", group_a),
        {**_form(group_swimmer_id="A2"), "swimmer_id": existing.pk},
        follow=True,
    )

    assert "already in" in response.content.decode()
    assert GroupMembership.objects.get(group=group_a).group_swimmer_id == "A1"


# --- Only my groups (REQ-REG-17) --------------------------------------------------


def test_req_reg_17_hidden_swimmer_not_matched_and_cannot_be_added(client, org, group_a, existing):
    existing.only_my_groups = True
    existing.save()
    client.force_login(org)

    response = client.post(_url("swimmer_add", group_a), _form())
    assert response.status_code == 302  # no matches shown, created straight away
    assert Swimmer.objects.count() == 2

    sneaky = client.post(
        _url("swimmer_add_existing", group_a), {**_form(), "swimmer_id": existing.pk}
    )
    assert sneaky.status_code == 404
    assert not GroupMembership.objects.filter(group=group_a, swimmer=existing).exists()


def test_services_check_the_group(org, group_b, existing):
    with pytest.raises(PermissionDenied):
        register_swimmer(
            org,
            group_b,
            first_name="Test",
            last_name="Blocked",
            email="test.blocked@example.com",
            emergency_contact_name="Test Contact",
            emergency_contact_phone="000",
        )
    with pytest.raises(PermissionDenied):
        add_existing_swimmer(org, group_b, existing)
