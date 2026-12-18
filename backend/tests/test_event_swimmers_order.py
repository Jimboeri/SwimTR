"""Event Swimmers page order (P4-09a): not confirmed safe first (§8.3, REQ-REV-03),
then those needing a pool band, then those with their own band (REQ-REG-06).
All personal data is obviously fake."""

import datetime

import pytest
from django.urls import reverse

from events.entries import add_swimmers
from events.models import Event, EventEntry
from registry.models import Wristband
from tagging.reviews import record_review

pytestmark = pytest.mark.django_db

Status = EventEntry.Status


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def event(group_a):
    return Event.objects.create(group=group_a, name="Test Swim", date=datetime.date(2027, 1, 9))


@pytest.fixture
def entries(org, event, make_swimmer, join, group_a):
    swimmers = []
    for name in ["Alex", "Blair", "Casey", "Drew", "Emery"]:
        swimmer = make_swimmer(name, "Testperson")
        join(swimmer, group_a)
        swimmers.append(swimmer)
    return {e.swimmer.first_name: e for e in add_swimmers(org, event, swimmers)}


def _page(client, org, event):
    client.force_login(org)
    response = client.get(reverse("organizer:event_swimmers", args=[event.pk]))
    return response, response.content.decode()


def _row(html, entry):
    return html.index(f'id="entry-{entry.pk}"')


def test_not_confirmed_safe_listed_first_in_water_before_flagged(
    client, org, event, entries, group_a
):
    Wristband.objects.create(
        issuing_group=group_a,
        tag_uid="04D4E5F6",
        label="A1",
        kind=Wristband.Kind.PERSONAL,
        status=Wristband.Status.ALLOCATED,
        allocated_swimmer=entries["Alex"].swimmer,
    )
    record_review(org, entries["Emery"], Status.IN_WATER, "Test: seen swimming")
    EventEntry.objects.filter(pk=entries["Drew"].pk).update(needs_review=True)
    response, html = _page(client, org, event)
    order = [e.swimmer.first_name for e in response.context["entries"]]
    # Emery in the water, Drew flagged; then needing a band; then Alex (own band).
    assert order == ["Emery", "Drew", "Blair", "Casey", "Alex"]
    assert html.index("Not confirmed safe (2)") < _row(html, entries["Emery"])
    assert _row(html, entries["Drew"]) < html.index("Everyone else") < _row(html, entries["Blair"])
    assert (
        _row(html, entries["Casey"])
        < html.index("With their own band")
        < _row(html, entries["Alex"])
    )


def test_mark_as_out_button_is_in_the_top_section(client, org, event, entries):
    record_review(org, entries["Casey"], Status.IN_WATER, "Test: seen swimming")
    _, html = _page(client, org, event)
    top = html[html.index("Not confirmed safe (1)") : html.index("Everyone else")]
    assert reverse("organizer:event_entry_out", args=[event.pk, entries["Casey"].pk]) in top


def test_no_not_safe_heading_when_everyone_is_safe(client, org, event, entries):
    _, html = _page(client, org, event)
    assert "Not confirmed safe (" not in html and "Everyone else" not in html


def test_marked_out_swimmer_leaves_the_top_section(client, org, event, entries):
    record_review(org, entries["Casey"], Status.IN_WATER, "Test: seen swimming")
    record_review(org, entries["Casey"], Status.OUT, "Test: seen on the beach")
    response, html = _page(client, org, event)
    assert "Not confirmed safe (" not in html
    assert [e.swimmer.first_name for e in response.context["entries"]] == [
        "Alex",
        "Blair",
        "Casey",
        "Drew",
        "Emery",
    ]
