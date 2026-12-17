"""Event pairing QR page (P4-08): REQ-DEV-01/02, REQ-SEC-02, REQ-SEC-05."""

import datetime
from urllib.parse import parse_qs, urlsplit

import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from events.entries import EntryChangeRefused
from events.models import Event
from events.pairing import pairing_uri, qr_svg, regenerate
from events.services import open_event

pytestmark = pytest.mark.django_db

State = Event.State


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def event(group_a, org):
    event = Event.objects.create(group=group_a, name="Test Swim", date=datetime.date(2027, 1, 9))
    return open_event(event, org)


def _qr_url(event):
    return reverse("organizer:event_qr", args=[event.pk])


def test_req_dev_02_qr_holds_server_event_and_secret(event):
    uri = pairing_uri(event, "https://swimtr.example.org/")
    parts = urlsplit(uri)
    query = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert (parts.scheme, parts.netloc) == ("swimtr", "pair")
    assert query == {
        "v": "1",
        "server": "https://swimtr.example.org/",
        "event": str(event.pk),
        "secret": event.pairing_secret,
    }


def test_req_dev_01_page_shows_qr_of_pairing_uri(client, org, event):
    client.force_login(org)
    response = client.get(_qr_url(event))
    expected = qr_svg(pairing_uri(event, "http://testserver/"))
    assert expected in response.content.decode()
    assert "Print" in response.content.decode()


def test_req_dev_02_qr_pairs_a_phone(client, org, event):
    """The link in the QR is enough for the app to pair (end to end with P3-01)."""
    query = parse_qs(urlsplit(pairing_uri(event, "http://testserver/")).query)
    response = client.post(
        reverse("api-pair"),
        {"event_id": query["event"][0], "secret": query["secret"][0], "label": "Exit 1"},
        content_type="application/json",
    )
    assert response.status_code == 201


def test_req_sec_05_regenerate_stops_old_qr(client, org, event):
    old = event.pairing_secret
    client.force_login(org)
    response = client.post(reverse("organizer:event_qr_regenerate", args=[event.pk]), follow=True)
    assert "New QR code made." in response.content.decode()
    event.refresh_from_db()
    assert event.pairing_secret != old
    refused = client.post(
        reverse("api-pair"),
        {"event_id": event.pk, "secret": old, "label": "Exit 2"},
        content_type="application/json",
    )
    assert refused.status_code == 403


def test_req_sec_05_closed_event_shows_no_qr_and_cannot_regenerate(client, org, event):
    Event.objects.filter(pk=event.pk).update(state=State.CLOSED)
    event.refresh_from_db()
    client.force_login(org)
    text = client.get(_qr_url(event)).content.decode()
    assert "<svg" not in text and "no longer pairs phones" in text
    with pytest.raises(EntryChangeRefused):
        regenerate(org, event)


def test_draft_event_says_open_first(client, org, group_a):
    draft = Event.objects.create(group=group_a, name="Draft Swim", date=datetime.date(2027, 2, 1))
    client.force_login(org)
    text = client.get(_qr_url(draft)).content.decode()
    assert "<svg" not in text and "Open the event first" in text


def test_secret_not_on_page_as_text(client, org, event):
    client.force_login(org)
    assert event.pairing_secret not in client.get(_qr_url(event)).content.decode()


def test_req_sec_02_other_group_cannot_see_or_regenerate(client, make_organizer, group_b, event):
    other = make_organizer("org_b", group_b)
    client.force_login(other)
    assert client.get(_qr_url(event)).status_code == 404
    assert client.post(reverse("organizer:event_qr_regenerate", args=[event.pk])).status_code == 404
    with pytest.raises(PermissionDenied):
        regenerate(other, event)
