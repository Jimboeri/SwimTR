"""Swimmer forms show the swimmer's and the emergency contact's details in separate
sections (P4-02d, REQ-REG-01). All personal data is obviously fake."""

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db

SWIMMER = ["first_name", "last_name", "email", "birth_month", "birth_year"]
CONTACT = ["emergency_contact_name", "emergency_contact_phone"]


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


def _sections(form) -> dict[str, list[str]]:
    return {heading: [f.name for f in fields] for heading, fields in form.sections()}


def _assert_birth_before_contact(html: str) -> None:
    """Birth month/year are under Swimmer, before the Emergency contact heading."""
    contact = html.index("<legend>Emergency contact</legend>")
    assert html.index('name="birth_year"') < contact < html.index('name="emergency_contact_name"')


def test_add_swimmer_form_has_separate_sections(client, org, group_a):
    client.force_login(org)

    response = client.get(reverse("organizer:swimmer_add", args=[group_a.pk]))

    assert _sections(response.context["form"]) == {
        "Swimmer": SWIMMER,
        "Emergency contact": CONTACT,
        "Privacy": ["only_my_groups"],
        "Your group only": ["notes"],
    }
    _assert_birth_before_contact(response.content.decode())


def test_edit_swimmer_form_has_separate_sections(client, org, group_a, make_swimmer, join):
    swimmer = make_swimmer("Alex", "Testperson")
    join(swimmer, group_a)
    client.force_login(org)

    response = client.get(reverse("organizer:swimmer_edit", args=[group_a.pk, swimmer.pk]))

    assert _sections(response.context["details_form"]) == {
        "Swimmer": SWIMMER,
        "Emergency contact": CONTACT,
        "Privacy": ["only_my_groups"],
    }
    html = response.content.decode()
    _assert_birth_before_contact(html)
    assert "<legend>Test Group A only</legend>" in html


def test_every_form_field_is_in_a_section(client, org, group_a):
    client.force_login(org)

    form = client.get(reverse("organizer:swimmer_add", args=[group_a.pk])).context["form"]

    shown = [name for names in _sections(form).values() for name in names]
    assert sorted(shown) == sorted(form.fields)
