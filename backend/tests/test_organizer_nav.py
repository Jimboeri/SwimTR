"""Organizer login and group-scoped navigation (P4-01): REQ-SEC-01/02, REQ-ROL-02."""

import datetime

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from events.models import Event
from registry.models import SwimGroup

pytestmark = pytest.mark.django_db

DATE = datetime.date(2026, 1, 10)


@pytest.fixture
def world(group_a, group_b, make_organizer):
    group_c = SwimGroup.objects.create(name="Test Group C")
    events = {
        g.name: Event.objects.create(group=g, name=f"{g.name} swim", date=DATE)
        for g in (group_a, group_b, group_c)
    }
    return {
        "groups": (group_a, group_b, group_c),
        "events": events,
        "org_ab": make_organizer("org_ab", group_a, group_b),
    }


def test_req_sec_01_pages_need_a_login(client, world):
    event = world["events"]["Test Group C"]
    for url in (
        reverse("organizer:group", args=[event.group_id]),
        reverse("organizer:event", args=[event.id]),
    ):
        response = client.get(url)
        assert response.status_code == 302
        assert response["Location"].startswith(reverse("login"))


def test_req_sec_01_login_and_logout(client, world):
    response = client.post(
        reverse("login"), {"username": "org_ab", "password": "x-test-pass-1"}, follow=True
    )
    assert response.redirect_chain[-1][0] == reverse("organizer:home")
    assert response.context["user"].username == "org_ab"

    response = client.post(reverse("logout"), follow=True)
    assert not response.context["user"].is_authenticated


def test_wrong_password_is_refused(client, world):
    response = client.post(reverse("login"), {"username": "org_ab", "password": "wrong"})
    assert response.status_code == 200
    assert b"match. Please try again" in response.content


def test_req_sec_02_home_lists_both_groups_and_not_a_third(client, world):
    client.force_login(world["org_ab"])
    response = client.get(reverse("organizer:home"))

    names = [g.name for g in response.context["groups"]]
    assert names == ["Test Group A", "Test Group B"]
    assert b"Test Group A swim" in response.content
    assert b"Test Group B swim" in response.content
    assert b"Test Group C" not in response.content


def test_req_sec_02_other_groups_pages_are_not_found(client, world):
    client.force_login(world["org_ab"])
    group_c = world["groups"][2]
    event_c = world["events"]["Test Group C"]

    assert client.get(reverse("organizer:group", args=[group_c.id])).status_code == 404
    assert client.get(reverse("organizer:event", args=[event_c.id])).status_code == 404


def test_own_group_and_event_pages(client, world):
    client.force_login(world["org_ab"])
    group_a = world["groups"][0]
    event_a = world["events"]["Test Group A"]

    response = client.get(reverse("organizer:group", args=[group_a.id]))
    assert response.status_code == 200
    assert b"Test Group A swim" in response.content
    response = client.get(reverse("organizer:event", args=[event_a.id]))
    assert response.status_code == 200
    assert b"Draft" in response.content


def test_organizer_without_groups_sees_how_to_get_access(client, make_organizer):
    client.force_login(make_organizer("new_org"))
    response = client.get(reverse("organizer:home"))
    assert b"not an organizer of any group yet" in response.content
    assert b"How to get access" in response.content


# --- Public welcome page (REQ-ROL-09) ---------------------------------------------


def test_req_rol_09_visitors_see_the_access_process(client, world):
    response = client.get(reverse("organizer:home"))

    assert response.status_code == 200
    text = response.content.decode()
    assert "How to get access" in text
    assert "no public sign-up" in text
    assert "invite link" in text
    assert reverse("login") in text
    assert "Test Group" not in text  # no data shown to visitors


def test_req_rol_09_admin_contact_comes_from_settings(client, settings):
    settings.SWIMTR_ADMIN_NAME = "Test Admin"
    settings.SWIMTR_ADMIN_EMAIL = "admin@example.com"

    text = client.get(reverse("organizer:home")).content.decode()

    assert "Test Admin" in text
    assert 'href="mailto:admin@example.com?subject=SwimTR%20access"' in text


def test_req_rol_09_generic_message_without_contact(client, settings):
    settings.SWIMTR_ADMIN_NAME = ""
    settings.SWIMTR_ADMIN_EMAIL = ""

    text = client.get(reverse("organizer:home")).content.decode()

    assert "Contact the person who runs SwimTR" in text
    assert "mailto:" not in text


def test_login_page_links_to_the_access_process(client):
    assert reverse("organizer:home").encode() in client.get(reverse("login")).content


def test_super_user_sees_every_group(client, world):
    admin = get_user_model().objects.create_superuser("admin", password="x-test-pass-1")
    client.force_login(admin)
    response = client.get(reverse("organizer:home"))
    assert len(response.context["groups"]) == 3
