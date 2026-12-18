"""Live dashboard list and refresh (P4-10): REQ-MON-02/03/04, REQ-REG-08, REQ-SEC-02.
All personal data is obviously fake."""

import datetime
import uuid

import pytest
from django.urls import reverse
from django.utils import timezone

from events.entries import add_swimmers, set_active
from events.models import Event, EventEntry, Phase
from events.pool_bands import hand_out_pool_band
from registry.models import Wristband
from tagging import dashboard
from tagging.models import Device, TagEvent
from tagging.reviews import record_review
from tagging.status import recalculate_entry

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
    for name in ["Alex", "Blair", "Casey", "Drew"]:
        swimmer = make_swimmer(name, "Testperson")
        join(swimmer, group_a)
        swimmers.append(swimmer)
    return {e.swimmer.first_name: e for e in add_swimmers(org, event, swimmers)}


@pytest.fixture
def device(event):
    return Device.objects.create(event=event, label="Entry 1", token_hash="0" * 64)


def _scan(device, entry, action, when, phase=None):
    TagEvent.objects.create(
        scan_uuid=uuid.uuid4(),
        device=device,
        event=entry.event,
        tag_uid="04A1B2C3",
        entry=entry,
        action=action,
        outcome=TagEvent.Outcome.MATCHED,
        device_time=when,
        phase=phase,
    )
    recalculate_entry(entry)
    entry.refresh_from_db()


def test_req_mon_02_recalculation_caches_time_in_water(entries, device):
    went_in = timezone.now() - datetime.timedelta(minutes=75)
    _scan(device, entries["Alex"], "in", went_in)
    assert entries["Alex"].in_water_since == went_in
    _scan(device, entries["Alex"], "out", timezone.now())
    assert entries["Alex"].in_water_since is None


def test_req_mon_02_not_safe_first_in_water_before_flagged(org, entries, device, event):
    now = timezone.now()
    _scan(device, entries["Drew"], "in", now - datetime.timedelta(minutes=75))
    _scan(device, entries["Blair"], "out", now)  # tag-out without tag-in: flagged, out
    board = dashboard.build(event, now)
    assert [r.entry.swimmer.first_name for r in board.not_safe] == ["Drew", "Blair"]
    assert board.not_safe[0].time_in_water == "1 h 15 min"
    assert board.not_safe[1].time_in_water == ""
    assert [r.entry.swimmer.first_name for r in board.others] == ["Alex", "Casey"]


def test_req_mon_02_rows_show_personal_and_pool_bands(org, entries, event, group_a):
    Wristband.objects.create(
        issuing_group=group_a, tag_uid="04A1B2C3", label="P12", kind=Wristband.Kind.POOL
    )
    Wristband.objects.create(
        issuing_group=group_a,
        tag_uid="04D4E5F6",
        label="A1",
        kind=Wristband.Kind.PERSONAL,
        status=Wristband.Status.ALLOCATED,
        allocated_swimmer=entries["Alex"].swimmer,
    )
    hand_out_pool_band(org, entries["Alex"], "P12")
    record_review(org, entries["Alex"], Status.IN_WATER, "Test: seen swimming")
    row = dashboard.build(event, timezone.now()).not_safe[0]
    assert [b.label for b in row.bands] == ["P12", "A1"]  # pool band first


def test_req_reg_08_inactive_safe_swimmer_left_out(org, entries, event):
    set_active(org, entries["Casey"], False)
    names = [r.entry.swimmer.first_name for r in dashboard.build(event, timezone.now()).others]
    assert "Casey" not in names


def test_req_mon_04_multi_leg_lists_who_has_not_tagged_in_for_phase(org, entries, device, event):
    Event.objects.filter(pk=event.pk).update(mode=Event.Mode.MULTI_LEG, state=Event.State.RUNNING)
    event.refresh_from_db()
    now = timezone.now()
    phase = Phase.objects.create(
        event=event, number=2, started_at=now - datetime.timedelta(hours=1)
    )
    _scan(device, entries["Alex"], "in", now - datetime.timedelta(minutes=30), phase=phase)
    set_active(org, entries["Drew"], False)
    board = dashboard.build(event, now)
    assert board.phase == phase
    assert [e.swimmer.first_name for e in board.not_in_phase] == ["Blair", "Casey"]


# --- Pages ---------------------------------------------------------------------


def test_req_mon_02_page_shows_emergency_contact_for_not_safe(client, org, entries, event):
    record_review(org, entries["Alex"], Status.IN_WATER, "Test: seen swimming")
    client.force_login(org)
    html = client.get(reverse("organizer:event_dashboard", args=[event.pk])).content.decode()
    not_safe = html[html.index("Not confirmed safe (1)") : html.index("Everyone else")]
    assert "Testperson, Alex" in not_safe
    assert "Test Contact" in not_safe and 'href="tel:000 000 0123"' in not_safe
    assert "Test Contact" not in html[html.index("Everyone else") :]


def test_req_mon_03_page_loads_htmx_and_polls_every_10_seconds(client, org, event):
    client.force_login(org)
    html = client.get(reverse("organizer:event_dashboard", args=[event.pk])).content.decode()
    assert "organizer/vendor/htmx-2.0.11.min.js" in html
    live = reverse("organizer:event_dashboard_live", args=[event.pk])
    assert f'hx-get="{live}" hx-trigger="every 10s"' in html
    assert "Not updating: lost contact with SwimTR" in html  # hidden until a refresh fails


def test_req_mon_03_live_partial_is_just_the_refreshing_part(client, org, entries, event):
    client.force_login(org)
    html = client.get(reverse("organizer:event_dashboard_live", args=[event.pk])).content.decode()
    assert html.lstrip().startswith('<div id="dashboard-live"')
    assert "<html" not in html and "Not confirmed safe" in html


def test_closed_event_stops_polling(client, org, event):
    Event.objects.filter(pk=event.pk).update(state=Event.State.CLOSED)
    client.force_login(org)
    html = client.get(reverse("organizer:event_dashboard", args=[event.pk])).content.decode()
    assert "hx-get" not in html


def test_req_sec_02_other_groups_live_partial_is_404(client, make_organizer, group_b, event):
    client.force_login(make_organizer("org_b", group_b))
    url = reverse("organizer:event_dashboard_live", args=[event.pk])
    assert client.get(url).status_code == 404
