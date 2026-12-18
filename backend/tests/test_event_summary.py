"""Event summary, print view and CSV (P4-15): REQ-RPT-01/02, REQ-EVT-12, REQ-PRV-02,
REQ-SEC-02. All personal data is obviously fake."""

import csv
import datetime
import io
import uuid

import pytest
from django.urls import reverse
from django.utils import timezone

from events.entries import add_swimmers, set_active
from events.models import Event, EventEntry
from events.pool_bands import hand_out_pool_band
from events.services import open_event, start_event
from registry.models import Wristband
from tagging import closing, summary
from tagging.models import Device, TagEvent
from tagging.reviews import record_review
from tagging.status import Correction, Reason, Scan, compute_status, recalculate_entry

pytestmark = pytest.mark.django_db

Status = EventEntry.Status
NOW = timezone.now()


def ago(minutes: float) -> datetime.datetime:
    return NOW - datetime.timedelta(minutes=minutes)


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def event(org, group_a):
    event = Event.objects.create(
        group=group_a,
        name="Test Swim",
        date=datetime.date(2027, 1, 9),
        site="Test Beach",
        mode=Event.Mode.SINGLE_TAG_IN,
        created_by=org,
    )
    return start_event(open_event(event, org), org)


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
    return Device.objects.create(
        event=event, label="Exit 1", token_hash="0" * 64, last_sync_at=NOW, unsent_scans=0
    )


def _scan(device, entry, action, when, outcome=TagEvent.Outcome.MATCHED, uid="04A1B2C3"):
    TagEvent.objects.create(
        scan_uuid=uuid.uuid4(),
        device=device,
        event=device.event,
        tag_uid=uid,
        entry=entry,
        action=action,
        outcome=outcome,
        device_time=when,
    )
    if entry is not None:
        recalculate_entry(entry)
        entry.refresh_from_db()


@pytest.fixture
def swim(org, event, entries, device, group_a):
    """Alex swims 40 min; Blair tags out without tagging in, then is reviewed; Casey is
    still in the water; Drew did not start. One unknown band and one pool band out."""
    _scan(device, entries["Alex"], "in", ago(60))
    _scan(device, entries["Alex"], "out", ago(20))
    _scan(device, entries["Blair"], "out", ago(30))
    record_review(org, entries["Blair"], Status.OUT, "Test: swam without tagging in")
    _scan(device, entries["Casey"], "in", ago(10))
    set_active(org, entries["Drew"], False, "")
    _scan(device, None, "in", ago(5), outcome=TagEvent.Outcome.UNKNOWN_BAND, uid="0BADBAD0")
    Wristband.objects.create(
        issuing_group=group_a, tag_uid="04D4E5F6", label="P7", kind=Wristband.Kind.POOL
    )
    hand_out_pool_band(org, entries["Alex"], code="P7")


def _rows(event):
    return {r.entry.swimmer.first_name: r for r in summary.build(event).rows}


# --- Content (REQ-RPT-01) ----------------------------------------------------------


def test_req_rpt_01_counts(event, swim):
    s = summary.build(event)
    assert (s.registered, s.did_not_start) == (3, 1)
    assert (s.tagged_in, s.tagged_out) == (2, 2)
    assert s.not_safe_now == 1  # Casey
    assert not s.final
    assert [t.tag_uid for t in s.unknown_scans] == ["0BADBAD0"]
    assert [e.swimmer.first_name for e in s.uncollected] == ["Alex"]


def test_req_rpt_01_per_swimmer_times(event, swim):
    rows = _rows(event)
    assert rows["Alex"].times.total == datetime.timedelta(minutes=40)
    assert rows["Alex"].bands == ["P7"]
    assert rows["Blair"].times.intervals == ()
    assert rows["Casey"].times.in_water_since is not None
    assert "Drew" not in rows  # did not start, confirmed safe


def test_req_rpt_01_anomaly_with_its_resolution(event, swim):
    [anomaly] = summary.build(event).anomalies
    assert anomaly.entry.swimmer.first_name == "Blair"
    assert anomaly.reason == "Tagged out without tagging in"
    assert anomaly.resolution.reason == "Test: swam without tagging in"


def test_engine_keeps_resolved_flags_in_raised():
    t0 = datetime.datetime(2026, 1, 10, 9, tzinfo=datetime.UTC)
    result = compute_status(
        [Scan(id=1, action="out", time=t0)],
        [Correction(new_status="out", time=t0 + datetime.timedelta(minutes=5), id=1)],
    )
    assert result.flags == () and not result.needs_review
    assert [f.reason for f in result.raised] == [Reason.TAG_OUT_WITHOUT_TAG_IN]


def test_req_rpt_01_not_safe_at_close_with_reason(org, event, entries, swim):
    casey = entries["Casey"]
    closing.close(org, event, not_safe_reason="Test: seen on the beach", seen_entries=[casey.pk])
    event.refresh_from_db()
    s = summary.build(event)
    assert s.final
    assert [n.entry for n in s.not_safe_at_close] == [casey]
    assert _rows(event)["Casey"].not_safe_at_close is not None


# --- Page (REQ-RPT-02) ------------------------------------------------------------


def test_req_rpt_02_page(client, org, event, swim):
    client.force_login(org)
    html = client.get(reverse("organizer:event_summary", args=[event.pk])).content.decode()
    assert "Provisional" in html
    assert "Testperson, Alex" in html and "40 min" in html
    assert "Tagged out without tagging in" in html and "Test: swam without tagging in" in html
    assert "0BADBAD0" in html and "P7" in html
    assert "window.print()" in html
    assert "000 000 0123" not in html  # no emergency contacts on the summary


def test_req_rpt_02_page_after_close(client, org, event, entries, swim):
    closing.close(
        org, event, not_safe_reason="Test: seen on the beach", seen_entries=[entries["Casey"].pk]
    )
    client.force_login(org)
    html = client.get(reverse("organizer:event_summary", args=[event.pk])).content.decode()
    assert "Provisional" not in html
    assert "Test: seen on the beach" in html


def test_summary_linked_from_event_page(client, org, event):
    client.force_login(org)
    page = client.get(reverse("organizer:event", args=[event.pk])).content.decode()
    assert reverse("organizer:event_summary", args=[event.pk]) in page


# --- CSV (REQ-RPT-02, REQ-PRV-02) -------------------------------------------------


def _csv(client, event):
    response = client.get(reverse("organizer:event_summary_csv", args=[event.pk]))
    assert response["Content-Type"].startswith("text/csv")
    assert "2027-01-09-test-swim.csv" in response["Content-Disposition"]
    text = response.content.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text)))


def test_req_rpt_02_csv_columns_and_rows(client, org, event, swim):
    client.force_login(org)
    header, *rows = _csv(client, event)
    assert header[:3] == ["Last name", "First name", "Swimmer ID"]
    assert "Total minutes" in header and "Phase 1 minutes" not in header
    by_name = {r[1]: dict(zip(header, r, strict=True)) for r in rows}
    assert by_name["Alex"]["Total minutes"] == "40"
    assert by_name["Alex"]["Bands"] == "P7"
    assert by_name["Casey"]["Still in the water since"] != ""
    assert by_name["Blair"]["Total minutes"] == ""


def test_req_prv_02_csv_has_no_contact_details(client, org, event, swim, entries):
    client.force_login(org)
    text = "\n".join(",".join(r) for r in _csv(client, event))
    swimmer = entries["Alex"].swimmer
    for private in (swimmer.email, swimmer.emergency_contact_phone, swimmer.emergency_contact_name):
        assert private not in text
    assert "Emergency" not in text and "Email" not in text


def test_csv_escapes_formulas(client, org, event, entries):
    swimmer = entries["Alex"].swimmer
    type(swimmer).objects.filter(pk=swimmer.pk).update(last_name="=HYPERLINK(1)")
    client.force_login(org)
    _, *rows = _csv(client, event)
    assert "'=HYPERLINK(1)" in [r[0] for r in rows]


# --- Access ------------------------------------------------------------------------


def test_req_sec_02_other_group_gets_404(client, make_organizer, group_b, event):
    client.force_login(make_organizer("org_b", group_b))
    assert client.get(reverse("organizer:event_summary", args=[event.pk])).status_code == 404
    assert client.get(reverse("organizer:event_summary_csv", args=[event.pk])).status_code == 404
