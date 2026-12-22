"""Live dashboard counts (P4-09): REQ-MON-01, REQ-REG-08, REQ-WRB-07, REQ-SEC-02.
All personal data is obviously fake."""

import datetime
import re
import uuid

import pytest
from django.urls import reverse
from django.utils import timezone

from events.entries import add_swimmers, set_active
from events.loan_bands import hand_out_loan_band
from events.models import Event, EventEntry
from registry.models import Wristband
from tagging.models import Device, TagEvent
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
    """Five entered swimmers, all waiting to start."""
    swimmers = []
    for name in ["Alex", "Blair", "Casey", "Drew", "Emery"]:
        swimmer = make_swimmer(name, "Testperson")
        join(swimmer, group_a)
        swimmers.append(swimmer)
    return {e.swimmer.first_name: e for e in add_swimmers(org, event, swimmers)}


@pytest.fixture
def page(client, org, event):
    client.force_login(org)

    def _get():
        return client.get(reverse("organizer:event_dashboard", args=[event.pk])).content.decode()

    return _get


def _count(html, label):
    match = re.search(rf"<dt>(?:<a[^>]*>)?{label}(?:</a>)?</dt><dd>(\d+)</dd>", html)
    assert match, label
    return int(match.group(1))


def _headline(html):
    return int(re.search(r'class="headline-number">(\d+)<', html).group(1))


def test_req_mon_01_leads_with_not_confirmed_safe_in_red(org, entries, page):
    record_review(org, entries["Alex"], Status.IN_WATER, "Test: seen swimming")
    record_review(org, entries["Blair"], Status.IN_WATER, "Test: seen swimming")
    record_review(org, entries["Casey"], Status.OUT, "Test: seen on the beach")
    EventEntry.objects.filter(pk=entries["Drew"].pk).update(needs_review=True)
    html = page()
    assert html.index("Not confirmed safe") < html.index("Registered")
    assert "headline-danger" in html
    assert _headline(html) == 3  # two in the water + one flagged
    assert _count(html, "Registered") == 5
    assert _count(html, "In the water") == 2
    assert _count(html, "Out") == 1
    assert _count(html, "Waiting to start") == 2
    assert _count(html, "Needs review") == 1


def test_all_confirmed_safe_is_green(entries, page):
    html = page()
    assert "headline-ok" in html and "Everyone is confirmed safe." in html
    assert _headline(html) == 0


def test_no_swimmers_is_neutral(page):
    html = page()
    assert "No swimmers entered yet." in html
    assert "headline-ok" not in html and "headline-danger" not in html


def test_req_reg_08_inactive_in_water_still_counts(org, entries, page):
    record_review(org, entries["Alex"], Status.IN_WATER, "Test: seen swimming")
    set_active(org, entries["Alex"], False, "Test: told us they left")
    set_active(org, entries["Blair"], False)
    html = page()
    assert _headline(html) == 1  # Alex is inactive but still in the water
    assert _count(html, "Registered") == 4  # Blair (safe, inactive) is left out


def test_unknown_band_scans_counted(event, page):
    device = Device.objects.create(event=event, label="Entry 1", token_hash="0" * 64)
    TagEvent.objects.create(
        scan_uuid=uuid.uuid4(),
        device=device,
        event=event,
        tag_uid="DEADBEEF",
        action="in",
        outcome=TagEvent.Outcome.UNKNOWN_BAND,
        device_time=timezone.now(),
    )
    assert _count(page(), "Unknown band scans") == 1


def test_req_wrb_07_uncollected_loan_bands_linked(org, entries, page, group_a, event):
    Wristband.objects.create(
        issuing_group=group_a, tag_uid="04A1B2C3", label="P12", kind=Wristband.Kind.LOAN
    )
    hand_out_loan_band(org, entries["Alex"], "P12")
    html = page()
    assert _count(html, "Loan bands not collected") == 1
    assert reverse("organizer:event_loan_bands", args=[event.pk]) in html


def test_event_page_links_to_dashboard(client, org, event):
    client.force_login(org)
    html = client.get(reverse("organizer:event", args=[event.pk])).content.decode()
    assert reverse("organizer:event_dashboard", args=[event.pk]) in html


def test_req_sec_02_other_groups_dashboard_is_404(client, make_organizer, group_b, event):
    client.force_login(make_organizer("org_b", group_b))
    assert client.get(reverse("organizer:event_dashboard", args=[event.pk])).status_code == 404
