"""Handing out pool bands in an event (P4-06a): REQ-REG-05/06, REQ-WRB-03/04, REQ-SEC-02.
All personal data is obviously fake."""

import datetime
import uuid

import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.utils import timezone

from events.entries import EntryChangeRefused, add_swimmers
from events.models import Event, EventEntry
from events.pool_bands import (
    available_pool_bands,
    can_undo_hand_out,
    hand_out_pool_band,
    undo_hand_out,
)
from registry.models import BandChange, Wristband
from tagging.models import Device, TagEvent
from tagging.roster import band_owners

pytestmark = pytest.mark.django_db

Status = Wristband.Status
Kind = Wristband.Kind


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def event(group_a):
    return Event.objects.create(
        group=group_a,
        name="Test Swim",
        date=datetime.date(2027, 1, 9),
        mode=Event.Mode.SINGLE_TAG_IN,
    )


@pytest.fixture
def make_entry(make_swimmer, join, group_a, org, event):
    def _make(first="Alex", ev=None):
        swimmer = make_swimmer(first, "Testperson")
        join(swimmer, group_a)
        ev = ev or event
        return add_swimmers(org, ev, [swimmer])[0]

    return _make


@pytest.fixture
def pool(group_a):
    return Wristband.objects.create(
        issuing_group=group_a, tag_uid="04A1B2C3", label="P12", kind=Kind.POOL
    )


def _band_url(entry):
    return reverse("organizer:event_entry_band", args=[entry.event_id, entry.pk])


def test_req_reg_05_hand_out_by_label_any_case(org, make_entry, pool):
    entry = make_entry()
    band = hand_out_pool_band(org, entry, " p12 ")
    entry.refresh_from_db()
    pool.refresh_from_db()
    assert band == pool and entry.pool_band == pool
    assert pool.status == Status.HANDED_OUT
    change = pool.changes.get(change=BandChange.Change.HANDED_OUT)
    assert change.new_swimmer == entry.swimmer and change.changed_by == org


def test_req_reg_05_hand_out_by_scanned_uid(org, make_entry, pool):
    """A USB reader types the UID with separators or in lower case."""
    entry = make_entry()
    hand_out_pool_band(org, entry, "04:a1:b2:c3")
    entry.refresh_from_db()
    assert entry.pool_band == pool


def test_req_reg_05_roster_shows_handed_out_band(org, make_entry, pool, event):
    entry = make_entry()
    hand_out_pool_band(org, entry, "P12")
    owner, band = band_owners(event)[pool.tag_uid]
    assert owner == entry and band == pool


def test_req_wrb_04_band_handed_out_elsewhere_is_refused(org, make_entry, pool, group_a):
    other_event = Event.objects.create(
        group=group_a, name="Other Swim", date=datetime.date(2027, 1, 10)
    )
    first = make_entry("Alex", other_event)
    hand_out_pool_band(org, first, "P12")
    second = make_entry("Blair")
    with pytest.raises(EntryChangeRefused) as exc:
        hand_out_pool_band(org, second, "P12")
    assert exc.value.code == "handed_out"
    assert "Other Swim" in exc.value.messages[0]
    second.refresh_from_db()
    assert second.pool_band is None


def test_req_wrb_04_band_on_another_swimmer_in_same_event_is_refused(org, make_entry, pool):
    hand_out_pool_band(org, make_entry("Alex"), "P12")
    with pytest.raises(EntryChangeRefused):
        hand_out_pool_band(org, make_entry("Blair"), "04A1B2C3")


def test_req_wrb_03_collected_band_can_be_handed_out_again(org, make_entry, pool):
    first = make_entry("Alex")
    hand_out_pool_band(org, first, "P12")
    # Collection (P4-06b / device sync) marks the entry collected and the band available.
    EventEntry.objects.filter(pk=first.pk).update(band_collected_at=timezone.now())
    Wristband.objects.filter(pk=pool.pk).update(status=Status.AVAILABLE)
    second = make_entry("Blair")
    hand_out_pool_band(org, second, "P12")
    second.refresh_from_db()
    assert second.pool_band == pool


def test_entry_with_a_pool_band_gets_no_second(org, make_entry, pool, group_a):
    Wristband.objects.create(issuing_group=group_a, tag_uid="04A1B2C4", label="P13", kind=Kind.POOL)
    entry = make_entry()
    hand_out_pool_band(org, entry, "P12")
    with pytest.raises(EntryChangeRefused) as exc:
        hand_out_pool_band(org, entry, "P13")
    assert exc.value.code == "has_band"


@pytest.mark.parametrize("status", [Status.LOST, Status.RETIRED])
def test_lost_or_retired_band_is_refused(org, make_entry, pool, status):
    Wristband.objects.filter(pk=pool.pk).update(status=status)
    with pytest.raises(EntryChangeRefused) as exc:
        hand_out_pool_band(org, make_entry(), "P12")
    assert exc.value.code == "inactive"


def test_req_reg_06_personal_band_is_not_handed_out(org, make_entry, group_a):
    entry = make_entry()
    band = Wristband.objects.create(
        issuing_group=group_a,
        tag_uid="04D4E5F6",
        label="A1",
        kind=Kind.PERSONAL,
        status=Status.ALLOCATED,
        allocated_swimmer=entry.swimmer,
    )
    with pytest.raises(EntryChangeRefused) as exc:
        hand_out_pool_band(org, entry, "A1")
    assert exc.value.code == "personal"
    band.refresh_from_db()
    assert band.status == Status.ALLOCATED


def test_unknown_band_and_other_groups_band_are_not_found(org, make_entry, group_b):
    Wristband.objects.create(issuing_group=group_b, tag_uid="04B0B0B0", label="B1", kind=Kind.POOL)
    entry = make_entry()
    for code in ["NOPE", "B1", "04B0B0B0"]:
        with pytest.raises(EntryChangeRefused) as exc:
            hand_out_pool_band(org, entry, code)
        assert exc.value.code == "not_found"


def test_closed_event_refuses_hand_out(org, make_entry, pool, event):
    entry = make_entry()
    Event.objects.filter(pk=event.pk).update(state=Event.State.CLOSED)
    with pytest.raises(EntryChangeRefused):
        hand_out_pool_band(org, entry, "P12")


def test_other_groups_organizer_cannot_hand_out(make_organizer, group_b, make_entry, pool):
    with pytest.raises(PermissionDenied):
        hand_out_pool_band(make_organizer("org_b", group_b), make_entry(), "P12")


def test_undo_hand_out_before_any_scan(org, make_entry, pool, event):
    entry = make_entry()
    hand_out_pool_band(org, entry, "P12")
    undo_hand_out(org, entry)
    entry.refresh_from_db()
    pool.refresh_from_db()
    assert entry.pool_band is None and pool.status == Status.AVAILABLE
    assert pool.changes.filter(change=BandChange.Change.HANDED_BACK).exists()
    assert pool.tag_uid not in band_owners(event)


def test_req_reg_07_undo_refused_once_band_is_scanned(org, make_entry, pool, event):
    entry = make_entry()
    hand_out_pool_band(org, entry, "P12")
    device = Device.objects.create(event=event, label="Entry 1", token_hash="0" * 64)
    TagEvent.objects.create(
        scan_uuid=uuid.uuid4(),
        device=device,
        event=event,
        tag_uid=pool.tag_uid,
        entry=entry,
        action="in",
        outcome="matched",
        device_time=timezone.now(),
    )
    entry.refresh_from_db()
    assert not can_undo_hand_out(entry)
    with pytest.raises(EntryChangeRefused) as exc:
        undo_hand_out(org, entry)
    assert exc.value.code == "scanned"


# --- The event Swimmers page --------------------------------------------------


def test_swimmers_page_hands_out_and_shows_bands(client, org, make_entry, pool, group_a):
    entry = make_entry()
    Wristband.objects.create(
        issuing_group=group_a,
        tag_uid="04D4E5F6",
        label="A1",
        kind=Kind.PERSONAL,
        status=Status.ALLOCATED,
        allocated_swimmer=entry.swimmer,
    )
    client.force_login(org)
    response = client.post(_band_url(entry), {"band": "04A1B2C3"}, follow=True)
    assert "Band P12 handed out to Alex Testperson." in response.content.decode()
    page = response.content.decode()
    assert "P12" in page and "A1" in page  # pool and personal band both shown
    entry.refresh_from_db()
    assert entry.pool_band == pool


def test_swimmers_page_shows_refusal(client, org, make_entry, pool):
    hand_out_pool_band(org, make_entry("Alex"), "P12")
    second = make_entry("Blair")
    client.force_login(org)
    response = client.post(_band_url(second), {"band": "P12"}, follow=True)
    assert "already handed out" in response.content.decode()


def test_swimmers_page_undo(client, org, make_entry, pool):
    entry = make_entry()
    hand_out_pool_band(org, entry, "P12")
    client.force_login(org)
    response = client.post(_band_url(entry), {"action": "undo"}, follow=True)
    assert "Band P12 taken back from Alex Testperson." in response.content.decode()
    entry.refresh_from_db()
    assert entry.pool_band is None


def test_req_sec_02_band_url_for_other_groups_event_is_404(
    client, make_organizer, group_b, make_entry
):
    entry = make_entry()
    client.force_login(make_organizer("org_b", group_b))
    assert client.post(_band_url(entry), {"band": "P12"}).status_code == 404


def test_band_page_history_names_the_swimmer(client, org, make_entry, pool):
    entry = make_entry()
    hand_out_pool_band(org, entry, "P12")
    undo_hand_out(org, entry)
    client.force_login(org)
    page = client.get(reverse("organizer:band", args=[pool.issuing_group_id, pool.pk]))
    text = page.content.decode()
    assert "Handed out" in text and "To Alex Testperson" in text
    assert "Hand-out undone" in text and "From Alex Testperson" in text


def _pool(group, uid, label, status=Status.AVAILABLE):
    return Wristband.objects.create(
        issuing_group=group, tag_uid=uid, label=label, kind=Kind.POOL, status=status
    )


def test_drop_down_lists_available_pool_bands_in_label_order(
    org, make_entry, group_a, group_b, pool
):
    p2 = _pool(group_a, "04000002", "P2")
    _pool(group_a, "04000003", "P3", Status.LOST)
    _pool(group_b, "04000004", "B1")
    Wristband.objects.create(
        issuing_group=group_a, tag_uid="04000005", label="P1", kind=Kind.PERSONAL
    )
    hand_out_pool_band(org, make_entry(), "P12")
    p100 = _pool(group_a, "04000006", "P100")
    assert available_pool_bands(group_a) == [p2, p100]  # P12 is out; natural order


def test_hand_out_chosen_from_drop_down(client, org, make_entry, pool):
    entry = make_entry()
    client.force_login(org)
    page = client.get(reverse("organizer:event_swimmers", args=[entry.event_id])).content.decode()
    assert f'<option value="{pool.pk}">P12</option>' in page
    response = client.post(_band_url(entry), {"band_id": pool.pk, "band": ""}, follow=True)
    assert "Band P12 handed out to Alex Testperson." in response.content.decode()
    entry.refresh_from_db()
    assert entry.pool_band == pool


def test_scanned_band_wins_over_drop_down(client, org, make_entry, pool, group_a):
    other = _pool(group_a, "04000002", "P2")
    entry = make_entry()
    client.force_login(org)
    client.post(_band_url(entry), {"band_id": other.pk, "band": "04A1B2C3"})
    entry.refresh_from_db()
    assert entry.pool_band == pool


def test_req_sec_02_drop_down_cannot_pick_another_groups_band(org, make_entry, group_b):
    band = _pool(group_b, "04000004", "B1")
    with pytest.raises(EntryChangeRefused) as exc:
        hand_out_pool_band(org, make_entry(), band_id=band.pk)
    assert exc.value.code == "not_found"


def test_nothing_chosen_asks_for_a_band(client, org, make_entry, pool):
    entry = make_entry()
    client.force_login(org)
    response = client.post(_band_url(entry), {"band_id": "", "band": ""}, follow=True)
    assert "Choose or scan a pool band" in response.content.decode()


def test_req_reg_06_own_band_swimmers_last_with_optional_pool_band(
    client, org, make_entry, pool, group_a
):
    """Swimmers with a personal band need no pool band: listed last, pool band optional."""
    aaron = make_entry("Aaron")  # has own band; sorts first by name otherwise
    zoe = make_entry("Zoe")
    Wristband.objects.create(
        issuing_group=group_a,
        tag_uid="04D4E5F6",
        label="A1",
        kind=Kind.PERSONAL,
        status=Status.ALLOCATED,
        allocated_swimmer=aaron.swimmer,
    )
    client.force_login(org)
    page = client.get(reverse("organizer:event_swimmers", args=[aaron.event_id])).content.decode()
    zoe_at, heading_at, aaron_at = (
        page.index(f'id="entry-{zoe.pk}"'),
        page.index("With their own band"),
        page.index(f'id="entry-{aaron.pk}"'),
    )
    assert zoe_at < heading_at < aaron_at
    assert "Forgot their band? Give a pool band" in page[aaron_at:]
    assert "Forgot their band?" not in page[zoe_at:heading_at]
    # The optional pool band still works for them.
    hand_out_pool_band(org, aaron, "P12")
    aaron.refresh_from_db()
    assert aaron.pool_band == pool
