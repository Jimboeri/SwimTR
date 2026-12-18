"""In-water intervals and totals (P4-14): REQ-TIM-01/02.

Engine and totals are pure (no database), except the last tests through entry_times.
"""

import datetime
import uuid
from types import SimpleNamespace

import pytest

from tagging.status import Correction, Scan, Source, compute_status
from tagging.times import duration_text, entry_times, phase_of, times_from

T0 = datetime.datetime(2026, 1, 10, 9, 0, tzinfo=datetime.UTC)


def at(minutes: float) -> datetime.datetime:
    return T0 + datetime.timedelta(minutes=minutes)


def scan(i: int, action: str, minutes: float) -> Scan:
    return Scan(id=i, action=action, time=at(minutes))


def mins(n: float) -> datetime.timedelta:
    return datetime.timedelta(minutes=n)


# --- Intervals from the engine (REQ-TIM-01) ----------------------------------------


def test_req_tim_01_tag_in_to_tag_out_is_one_interval():
    result = compute_status([scan(1, "in", 0), scan(2, "out", 42)])
    [interval] = result.intervals
    assert (interval.start, interval.end) == (at(0), at(42))
    assert (interval.start_source, interval.end_source) == (Source.SCAN, Source.SCAN)


def test_req_tim_01_open_interval_while_in_the_water():
    result = compute_status([scan(1, "in", 0)])
    [interval] = result.intervals
    assert interval.end is None and interval.duration is None
    assert result.in_water_since == interval.start


def test_req_tim_01_repeated_tag_in_keeps_the_first_start():
    result = compute_status([scan(1, "in", 0), scan(2, "in", 5), scan(3, "out", 30)])
    assert [(i.start, i.end) for i in result.intervals] == [(at(0), at(30))]
    assert result.needs_review  # still flagged (REQ-STA-03)


def test_req_tim_01_tag_out_without_tag_in_has_no_interval():
    result = compute_status([scan(1, "out", 10)])
    assert result.intervals == () and result.needs_review


def test_req_tim_01_re_entry_starts_a_second_interval():
    result = compute_status(
        [scan(1, "in", 0), scan(2, "out", 20), scan(3, "in", 25), scan(4, "out", 40)]
    )
    assert [(i.start, i.end) for i in result.intervals] == [(at(0), at(20)), (at(25), at(40))]


def test_req_tim_01_mass_start_to_tag_out():
    result = compute_status([scan(1, "out", 50)], auto_start_at=at(0))
    [interval] = result.intervals
    assert (interval.start, interval.start_source, interval.end) == (
        at(0),
        Source.MASS_START,
        at(50),
    )


def test_req_tim_01_review_ends_an_interval_at_review_time():
    result = compute_status([scan(1, "in", 0)], [Correction(new_status="out", time=at(90), id=1)])
    [interval] = result.intervals
    assert (interval.end, interval.end_source) == (at(90), Source.REVIEW)


def test_req_tim_01_flagged_gap_late_tag_out_after_review():
    # The organizer set Out at 90; a tag-out made at 60 arrives later and agrees.
    late = Scan(id=2, action="out", time=at(60), received=at(95))
    result = compute_status(
        [scan(1, "in", 0), late], [Correction(new_status="out", time=at(90), id=1)]
    )
    assert [(i.start, i.end, i.end_source) for i in result.intervals] == [
        (at(0), at(60), Source.SCAN)
    ]
    assert not result.needs_review


# --- Totals (REQ-TIM-02) -----------------------------------------------------------


def test_req_tim_02_total_counts_finished_intervals_only():
    result = compute_status(
        [
            scan(1, "in", 0),
            scan(2, "out", 20),
            scan(3, "in", 25),
            scan(4, "out", 40),
            scan(5, "in", 50),
        ]
    )
    times = times_from(result.intervals)
    assert times.total == mins(35)
    assert times.in_water_since == at(50)
    assert not times.approximate


def test_req_tim_02_review_makes_total_approximate():
    result = compute_status([scan(1, "in", 0)], [Correction(new_status="out", time=at(90), id=1)])
    times = times_from(result.intervals)
    assert times.total == mins(90) and times.approximate


def _phase(number, start, end=None):
    return SimpleNamespace(number=number, started_at=at(start), ended_at=end and at(end))


def test_req_tim_02_per_phase_totals_by_start():
    phases = [_phase(1, 0, 60), _phase(2, 60)]
    result = compute_status(
        [scan(1, "in", 1), scan(2, "out", 30), scan(3, "in", 61), scan(4, "out", 80)],
        multi_leg=True,
    )
    times = times_from(result.intervals, phases)
    assert times.per_phase == {1: mins(29), 2: mins(19)}
    assert times.total == mins(48)


def test_phase_of_before_phase_one_is_none():
    assert phase_of(at(-5), [_phase(1, 0)]) is None


def test_duration_text():
    assert duration_text(mins(42.9)) == "42 min"
    assert duration_text(mins(65)) == "1 h 05 min"


# --- Through the database ----------------------------------------------------------


@pytest.mark.django_db
def test_req_tim_02_entry_times_multi_leg(make_organizer, make_swimmer, join, group_a):
    from django.utils import timezone

    from events.entries import add_swimmers
    from events.models import Event
    from events.services import open_event, start_event, start_next_phase
    from tagging.models import Device, TagEvent

    org = make_organizer("org_a", group_a)
    event = Event.objects.create(
        group=group_a, name="Test Legs", date=datetime.date(2027, 1, 9), mode=Event.Mode.MULTI_LEG
    )
    event = start_event(open_event(event, org), org)
    swimmer = make_swimmer("Alex", "Testperson")
    join(swimmer, group_a)
    [entry] = add_swimmers(org, event, [swimmer])
    device = Device.objects.create(event=event, label="Exit 1", token_hash="0" * 64)
    hour_ago = timezone.now() - mins(60)
    event.phases.filter(number=1).update(started_at=hour_ago)
    phase1 = event.phases.get(number=1)

    def tag(action, when):
        TagEvent.objects.create(
            scan_uuid=uuid.uuid4(),
            device=device,
            event=event,
            tag_uid="04A1B2C3",
            entry=entry,
            action=action,
            outcome=TagEvent.Outcome.MATCHED,
            device_time=when,
        )

    tag("in", phase1.started_at + mins(1))
    tag("out", phase1.started_at + mins(11))
    start_next_phase(event, org)
    tag("in", timezone.now() + mins(1))  # phase 2, still in the water
    entry.refresh_from_db()

    times = entry_times(entry)
    assert times.per_phase == {1: mins(10)}
    assert times.total == mins(10) and times.in_water_since is not None
