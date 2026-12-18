"""Swimmers page auto-refresh (P4-10a): REQ-REG-09, REQ-SEC-02.
All personal data is obviously fake."""

import datetime

import pytest
from django.urls import reverse

from events.entries import add_swimmers
from events.models import Event

pytestmark = pytest.mark.django_db


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def event(group_a):
    return Event.objects.create(
        group=group_a, name="Test Swim", date=datetime.date(2027, 1, 9), state=Event.State.RUNNING
    )


def _live(event):
    return reverse("organizer:event_swimmers_live", args=[event.pk])


def test_req_reg_09_live_list_shows_swimmers_added_by_someone_else(
    client, org, make_organizer, event, make_swimmer, join, group_a
):
    client.force_login(org)
    assert "No swimmers entered yet" in client.get(_live(event)).content.decode()
    other = make_organizer("org_a2", group_a)
    swimmer = make_swimmer("Alex", "Testperson")
    join(swimmer, group_a)
    add_swimmers(other, event, [swimmer])  # a second organizer, elsewhere
    html = client.get(_live(event)).content.decode()
    assert "Testperson, Alex" in html and "1 entered" in html


def test_live_list_keeps_polling_until_closed(client, org, event):
    client.force_login(org)
    assert (
        'hx-trigger="every 10s [swimtrMayRefresh()]"' in client.get(_live(event)).content.decode()
    )
    Event.objects.filter(pk=event.pk).update(state=Event.State.CLOSED)
    assert "hx-trigger" not in client.get(_live(event)).content.decode()


def test_page_includes_the_live_list_and_htmx(client, org, event):
    client.force_login(org)
    html = client.get(reverse("organizer:event_swimmers", args=[event.pk])).content.decode()
    assert _live(event) in html
    assert "htmx-2.0.11.min.js" in html
    assert "function swimtrMayRefresh" in html
    assert 'id="stale"' in html


def test_live_list_is_only_the_entered_list(client, org, event, make_swimmer, join, group_a):
    swimmer = make_swimmer("Blair", "Testperson")
    join(swimmer, group_a)
    client.force_login(org)
    html = client.get(_live(event)).content.decode()
    assert "Add ticked swimmers" not in html and "Copy from a previous event" not in html
    assert "<html" not in html


def test_req_sec_02_other_group_gets_404(client, make_organizer, group_b, event):
    client.force_login(make_organizer("org_b", group_b))
    assert client.get(_live(event)).status_code == 404
