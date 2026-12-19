"""P4-20 / REQ-TAG-07: organizers can see a swimmer was added by a tag-in at the
waterside. Test data is obviously fake."""

import datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from events.models import Event, EventEntry
from events.services import open_event, start_event
from tagging.models import Device

pytestmark = pytest.mark.django_db


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def event(group_a, org):
    event = Event.objects.create(
        group=group_a, name="Test", date=datetime.date(2026, 1, 10), mode=Event.Mode.SINGLE_TAG_IN
    )
    return start_event(open_event(event, org), org)


@pytest.fixture
def device(event):
    return Device.objects.create(event=event, label="Exit 1", token_hash="x" * 64)


@pytest.fixture
def client_org(client, org):
    client.force_login(org)
    return client


def enter(event, make_swimmer, join, last, **kwargs):
    swimmer = make_swimmer("Test", last)
    join(swimmer, event.group)
    return EventEntry.objects.create(event=event, swimmer=swimmer, **kwargs)


def pages(event):
    return [
        reverse("organizer:event_swimmers", args=[event.id]),
        reverse("organizer:event_dashboard", args=[event.id]),
    ]


def test_req_tag_07_auto_added_entry_is_marked_on_both_pages(
    client_org, event, device, make_swimmer, join, org
):
    # One in the water (dashboard: not confirmed safe), one waiting (everyone else).
    enter(event, make_swimmer, join, "Waterside", added_by_device=device, status="in_water")
    enter(event, make_swimmer, join, "Later", added_by_device=device)
    enter(event, make_swimmer, join, "Byhand", added_by=org)

    for url in pages(event):
        html = client_org.get(url).content.decode()
        assert html.count("Added by tag-in · Exit 1 · ") == 2, url


def test_req_tag_07_manual_entries_are_not_marked(client_org, event, make_swimmer, join, org):
    enter(event, make_swimmer, join, "Byhand", added_by=org)
    for url in pages(event):
        assert "Added by tag-in" not in client_org.get(url).content.decode(), url


def test_req_tag_07_marker_adds_no_queries_per_swimmer(
    client_org, event, device, make_swimmer, join
):
    enter(event, make_swimmer, join, "Aone", added_by_device=device)
    counts = []
    for extra in ("Btwo", "Cthree"):
        with CaptureQueriesContext(connection) as queries:
            for url in pages(event):
                client_org.get(url)
        counts.append(len(queries))
        enter(event, make_swimmer, join, extra, added_by_device=device)
    assert counts[0] == counts[1]
