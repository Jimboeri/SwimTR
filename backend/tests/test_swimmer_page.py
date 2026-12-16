"""Swimmer page: view and edit (P4-02b): REQ-REG-14/17, REQ-SEC-02, REQ-WRB-11.
All personal data is obviously fake."""

import pytest
from django.urls import reverse

from registry.models import SwimmerChange, Wristband

pytestmark = pytest.mark.django_db


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def swimmer(make_swimmer, group_a, group_b, join):
    """In groups A and B, with a note in each group."""
    s = make_swimmer("Alex", "Testperson", birth_month=3, birth_year=1990)
    join(s, group_a, group_swimmer_id="A7", notes="Group A note")
    join(s, group_b, group_swimmer_id="B9", notes="Group B note")
    return s


def _url(name, group, swimmer):
    return reverse(f"organizer:{name}", args=[group.pk, swimmer.pk])


def _form(swimmer, **overrides):
    data = {
        "first_name": swimmer.first_name,
        "last_name": swimmer.last_name,
        "email": swimmer.email,
        "emergency_contact_name": swimmer.emergency_contact_name,
        "emergency_contact_phone": swimmer.emergency_contact_phone,
        "birth_month": swimmer.birth_month or "",
        "birth_year": swimmer.birth_year or "",
        "group_swimmer_id": "A7",
        "notes": "Group A note",
    }
    if swimmer.only_my_groups:
        data["only_my_groups"] = "on"
    data.update(overrides)
    return data


# --- View -----------------------------------------------------------------------


def test_page_shows_shared_details_and_this_groups_fields_only(client, org, group_a, swimmer):
    client.force_login(org)

    response = client.get(_url("swimmer", group_a, swimmer))

    text = response.content.decode()
    assert response.status_code == 200
    assert "alex.testperson@example.com" in text
    assert "Test Contact" in text
    assert "A7" in text and "Group A note" in text
    # Other groups' memberships and notes are not revealed (REQ-REG-11).
    assert "B9" not in text
    assert "Group B note" not in text
    assert "Test Group B" not in text


def test_list_links_to_swimmer_page(client, org, group_a, swimmer):
    client.force_login(org)

    response = client.get(reverse("organizer:group_swimmers", args=[group_a.pk]))

    assert _url("swimmer", group_a, swimmer) in response.content.decode()


def test_req_wrb_11_page_shows_personal_bands_with_issuing_group(
    client, org, group_a, group_b, swimmer
):
    Wristband.objects.create(
        issuing_group=group_b,
        tag_uid="04A23B1C",
        label="B-12",
        kind=Wristband.Kind.PERSONAL,
        allocated_swimmer=swimmer,
        status=Wristband.Status.ALLOCATED,
    )
    client.force_login(org)

    response = client.get(_url("swimmer", group_a, swimmer))

    assert [b.label for b in response.context["bands"]] == ["B-12"]
    assert "Test Group B" in response.content.decode()


def test_req_reg_14_page_shows_change_history(client, org, group_a, swimmer):
    client.force_login(org)
    client.post(_url("swimmer_edit", group_a, swimmer), _form(swimmer, last_name="Renamed"))

    response = client.get(_url("swimmer", group_a, swimmer))

    text = response.content.decode()
    assert "Testperson" in text and "Renamed" in text
    [row] = response.context["changes"]
    assert row["label"] == "Last name"
    assert row["change"].changed_by == org


# --- Edit -----------------------------------------------------------------------


def test_req_reg_14_edit_shared_details_records_each_change(client, org, group_a, swimmer):
    client.force_login(org)

    response = client.post(
        _url("swimmer_edit", group_a, swimmer),
        _form(swimmer, email="alex.new@example.com", emergency_contact_phone="000 000 0999"),
    )

    assert response.status_code == 302
    assert response.url == _url("swimmer", group_a, swimmer)
    swimmer.refresh_from_db()
    assert swimmer.email == "alex.new@example.com"
    changes = {c.field: c for c in SwimmerChange.objects.filter(swimmer=swimmer)}
    assert set(changes) == {"email", "emergency_contact_phone"}
    assert changes["email"].old_value == "alex.testperson@example.com"
    assert changes["email"].new_value == "alex.new@example.com"
    assert changes["email"].changed_by == org


def test_req_reg_14_unchanged_save_records_nothing(client, org, group_a, swimmer):
    client.force_login(org)

    client.post(_url("swimmer_edit", group_a, swimmer), _form(swimmer))

    assert not SwimmerChange.objects.exists()


def test_req_reg_17_only_my_groups_tick_is_recorded(client, org, group_a, swimmer):
    client.force_login(org)

    client.post(_url("swimmer_edit", group_a, swimmer), _form(swimmer, only_my_groups="on"))
    swimmer.refresh_from_db()
    assert swimmer.only_my_groups is True

    data = _form(swimmer)
    data.pop("only_my_groups")
    client.post(_url("swimmer_edit", group_a, swimmer), data)
    swimmer.refresh_from_db()
    assert swimmer.only_my_groups is False
    history = SwimmerChange.objects.filter(swimmer=swimmer, field="only_my_groups")
    assert sorted((c.old_value, c.new_value) for c in history) == [
        ("False", "True"),
        ("True", "False"),
    ]


def test_edit_group_fields_changes_this_group_only(client, org, group_a, swimmer):
    client.force_login(org)

    client.post(
        _url("swimmer_edit", group_a, swimmer),
        _form(swimmer, group_swimmer_id=" A8 ", notes="  New A note "),
    )

    memberships = {m.group.name: m for m in swimmer.memberships.select_related("group")}
    assert memberships["Test Group A"].group_swimmer_id == "A8"
    assert memberships["Test Group A"].notes == "New A note"
    assert memberships["Test Group B"].group_swimmer_id == "B9"
    assert memberships["Test Group B"].notes == "Group B note"
    # Group fields are not shared details, so they aren't in the shared history.
    assert not SwimmerChange.objects.exists()


def test_edit_group_swimmer_id_must_be_unique_in_group(
    client, org, group_a, swimmer, make_swimmer, join
):
    join(make_swimmer("Carol", "Other"), group_a, group_swimmer_id="A9")
    client.force_login(org)

    response = client.post(
        _url("swimmer_edit", group_a, swimmer), _form(swimmer, group_swimmer_id="A9")
    )

    assert response.status_code == 200
    assert "Another swimmer in this group has this ID." in response.content.decode()
    assert swimmer.memberships.get(group=group_a).group_swimmer_id == "A7"


def test_edit_keeps_own_group_swimmer_id(client, org, group_a, swimmer):
    client.force_login(org)

    response = client.post(_url("swimmer_edit", group_a, swimmer), _form(swimmer, notes="x"))

    assert response.status_code == 302


def test_invalid_shared_details_save_nothing(client, org, group_a, swimmer):
    client.force_login(org)

    response = client.post(
        _url("swimmer_edit", group_a, swimmer),
        _form(swimmer, email="", notes="Should not save"),
    )

    assert response.status_code == 200
    assert swimmer.memberships.get(group=group_a).notes == "Group A note"
    assert not SwimmerChange.objects.exists()


# --- Scoping (REQ-SEC-02) -----------------------------------------------------------


def test_req_sec_02_other_groups_swimmer_not_reachable(
    client, make_organizer, group_a, group_b, make_swimmer, join
):
    """A swimmer only in group A can't be reached by group B's organizer, neither
    through group A (not theirs) nor through group B (swimmer not in it)."""
    only_a = make_swimmer("Dana", "Onlya")
    join(only_a, group_a)
    org_b = make_organizer("org_b", group_b)
    client.force_login(org_b)

    for group in (group_a, group_b):
        assert client.get(_url("swimmer", group, only_a)).status_code == 404
        assert client.get(_url("swimmer_edit", group, only_a)).status_code == 404
        response = client.post(_url("swimmer_edit", group, only_a), _form(only_a, last_name="X"))
        assert response.status_code == 404
    only_a.refresh_from_db()
    assert only_a.last_name == "Onlya"


def test_login_required(client, group_a, swimmer):
    response = client.get(_url("swimmer", group_a, swimmer))

    assert response.status_code == 302
    assert "login" in response.url
