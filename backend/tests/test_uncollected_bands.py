"""Uncollected pool bands (P4-06b): REQ-WRB-05/06/07/09/13, REQ-SEC-02.
All personal data is obviously fake."""

import datetime
from urllib.parse import unquote

import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.utils import timezone

from events.entries import EntryChangeRefused, add_swimmers
from events.models import Event, EventEntry
from events.pool_bands import (
    collect_pool_band,
    hand_out_pool_band,
    mark_pool_band_lost,
    uncollected,
)
from events.services import open_event, start_event
from registry import bands as band_changes
from registry.models import BandChange, Wristband
from tagging.reviews import record_review
from tagging.roster import band_owners
from tagging.sync import _collect

pytestmark = pytest.mark.django_db

Status = Wristband.Status
Kind = Wristband.Kind


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def event(group_a):
    return Event.objects.create(group=group_a, name="Test Swim", date=datetime.date(2027, 1, 9))


@pytest.fixture
def make_entry(make_swimmer, join, group_a, org, event):
    def _make(first="Alex"):
        swimmer = make_swimmer(first, "Testperson", email=f"{first.lower()}@example.invalid")
        join(swimmer, group_a)
        return add_swimmers(org, event, [swimmer])[0]

    return _make


@pytest.fixture
def make_pool(group_a):
    def _make(label="P12", uid="04A1B2C3"):
        return Wristband.objects.create(
            issuing_group=group_a, tag_uid=uid, label=label, kind=Kind.POOL
        )

    return _make


@pytest.fixture
def handed(org, make_entry, make_pool):
    """Alex has pool band P12."""
    entry = make_entry()
    band = make_pool()
    hand_out_pool_band(org, entry, "P12")
    entry.refresh_from_db()
    return entry, band


def _return_url(entry):
    return reverse("organizer:event_band_return", args=[entry.event_id, entry.pk])


def test_req_wrb_07_list_holds_only_uncollected_bands(org, make_entry, make_pool, event):
    entries = {}
    for i, name in enumerate(["Alex", "Blair", "Casey"]):
        entries[name] = make_entry(name)
        make_pool(f"P{i}", f"04A1B2C{i}")
        hand_out_pool_band(org, entries[name], f"P{i}")
    collect_pool_band(org, entries["Blair"])
    mark_pool_band_lost(org, entries["Casey"])
    assert list(uncollected(event)) == [entries["Alex"]]


def test_req_wrb_05_collected_band_is_available_and_off_the_roster(org, handed, event):
    entry, band = handed
    collect_pool_band(org, entry)
    entry.refresh_from_db()
    band.refresh_from_db()
    assert entry.band_collected_at is not None and entry.band_collected_by == org
    assert band.status == Status.AVAILABLE
    assert band.tag_uid not in band_owners(event)
    change = band.changes.get(change=BandChange.Change.COLLECTED)
    assert change.old_swimmer == entry.swimmer and change.changed_by == org


def test_req_wrb_06_tick_off_refused_until_confirmed_safe(org, handed):
    entry, band = handed
    record_review(org, entry, EventEntry.Status.IN_WATER, "Test: seen swimming")
    with pytest.raises(EntryChangeRefused) as exc:
        collect_pool_band(org, entry)
    assert exc.value.code == "not_safe"
    entry.refresh_from_db()
    band.refresh_from_db()
    assert entry.status == EventEntry.Status.IN_WATER  # status never changed
    assert entry.holds_pool_band and band.status == Status.HANDED_OUT


def test_req_wrb_07_tick_off_after_close(org, handed, event):
    entry, band = handed
    Event.objects.filter(pk=event.pk).update(state=Event.State.CLOSED)
    collect_pool_band(org, entry)
    band.refresh_from_db()
    assert band.status == Status.AVAILABLE


def test_req_wrb_07_lost_band_ends_hand_out_and_can_be_found(org, handed, make_entry, event):
    entry, band = handed
    mark_pool_band_lost(org, entry)
    entry.refresh_from_db()
    band.refresh_from_db()
    assert band.status == Status.LOST and entry.band_lost_at is not None
    assert not entry.holds_pool_band
    # Found later: marked available on the band page, then handed to someone else.
    band_changes.set_status(org, band, Status.AVAILABLE)
    other = make_entry("Blair")
    hand_out_pool_band(org, other, "P12")
    owner, _ = band_owners(event)[band.tag_uid]
    assert owner == other  # not the swimmer who lost it


def test_lost_band_swimmer_can_get_another(org, handed, make_pool):
    entry, _ = handed
    mark_pool_band_lost(org, entry)
    spare = make_pool("P13", "04A1B2C4")
    hand_out_pool_band(org, entry, "P13")
    entry.refresh_from_db()
    assert entry.pool_band == spare and entry.band_lost_at is None and entry.holds_pool_band


def test_nothing_to_return_is_refused(org, handed):
    entry, _ = handed
    collect_pool_band(org, entry)
    with pytest.raises(EntryChangeRefused):
        mark_pool_band_lost(org, entry)


def test_other_groups_organizer_cannot_tick_off(make_organizer, group_b, handed):
    entry, _ = handed
    with pytest.raises(PermissionDenied):
        collect_pool_band(make_organizer("org_b", group_b), entry)


def test_phone_collect_scan_is_recorded(handed):
    entry, band = handed
    assert _collect(entry, band, timezone.now())
    change = band.changes.get(change=BandChange.Change.COLLECTED)
    assert change.changed_by is None and change.old_swimmer == entry.swimmer


# --- Pages ---------------------------------------------------------------------


def test_req_wrb_13_page_lists_band_swimmer_email_and_mailto(client, org, handed, make_entry):
    entry, _ = handed
    make_entry("Blair")  # no band: not listed
    client.force_login(org)
    page = client.get(reverse("organizer:event_pool_bands", args=[entry.event_id]))
    text = unquote(page.content.decode())
    assert "P12" in text and "Testperson, Alex" in text and "Blair" not in text
    assert "mailto:alex@example.invalid?subject=Pool band P12 from Test Swim" in text
    assert "still have pool band P12" in text
    assert page.context["emails"] == "alex@example.invalid"


def test_page_collect_and_lost(client, org, handed, make_entry, make_pool):
    entry, band = handed
    client.force_login(org)
    response = client.post(_return_url(entry), {"action": "collect"}, follow=True)
    assert "Band P12 collected from Alex Testperson." in response.content.decode()
    other = make_entry("Blair")
    make_pool("P13", "04A1B2C4")
    hand_out_pool_band(org, other, "P13")
    response = client.post(_return_url(other), {"action": "lost"}, follow=True)
    assert "Band P13 from Blair Testperson marked lost." in response.content.decode()


def test_page_shows_refusal_when_not_safe(client, org, handed):
    entry, _ = handed
    record_review(org, entry, EventEntry.Status.IN_WATER, "Test: seen swimming")
    client.force_login(org)
    response = client.post(_return_url(entry), {"action": "collect"}, follow=True)
    assert "not confirmed safe" in response.content.decode()


def test_req_wrb_09_event_page_warns_while_running(client, org, handed, event):
    open_event(event, org)
    start_event(event, org)
    client.force_login(org)
    text = client.get(reverse("organizer:event", args=[event.pk])).content.decode()
    assert "Pool bands not collected (1)" in text
    assert "1 pool band not collected yet" in text


def test_req_sec_02_other_groups_event_is_404(client, make_organizer, group_b, handed):
    entry, _ = handed
    client.force_login(make_organizer("org_b", group_b))
    assert (
        client.get(reverse("organizer:event_pool_bands", args=[entry.event_id])).status_code == 404
    )
    assert client.post(_return_url(entry), {"action": "lost"}).status_code == 404
