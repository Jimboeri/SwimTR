"""When a swimmer went into the water (P4-10, REQ-MON-02). The engine only reports it:
none of these change a status. Pure function tests, no database."""

import datetime

from tagging.status import IN_WATER, OUT, Correction, Scan, compute_status

T0 = datetime.datetime(2026, 1, 10, 9, 0, tzinfo=datetime.UTC)


def at(seconds: float) -> datetime.datetime:
    return T0 + datetime.timedelta(seconds=seconds)


def test_req_mon_02_tag_in_sets_time_in_water():
    result = compute_status([Scan(1, "in", at(60))])
    assert (result.status, result.in_water_since) == (IN_WATER, at(60))


def test_repeated_tag_in_keeps_the_first_time():
    result = compute_status([Scan(1, "in", at(60)), Scan(2, "in", at(600))])
    assert result.in_water_since == at(60)
    assert result.needs_review  # the repeated tag-in is still flagged (REQ-STA-03)


def test_tag_out_clears_it():
    result = compute_status([Scan(1, "in", at(60)), Scan(2, "out", at(900))])
    assert (result.status, result.in_water_since) == (OUT, None)


def test_mass_start_counts_from_the_start():
    result = compute_status([], auto_start_at=at(0))
    assert result.in_water_since == at(0)


def test_optional_tag_in_after_mass_start_keeps_the_start_time():
    result = compute_status([Scan(1, "in", at(30))], auto_start_at=at(0))
    assert result.in_water_since == at(0)


def test_review_putting_someone_in_the_water_counts_from_the_review():
    result = compute_status([], [Correction(IN_WATER, at(300))])
    assert result.in_water_since == at(300)


def test_review_while_already_in_the_water_keeps_the_earlier_time():
    result = compute_status([Scan(1, "in", at(60))], [Correction(IN_WATER, at(300))])
    assert result.in_water_since == at(60)


def test_multi_leg_next_phase_counts_from_the_new_tag_in():
    scans = [Scan(1, "in", at(0)), Scan(2, "out", at(600)), Scan(3, "in", at(3600))]
    result = compute_status(scans, multi_leg=True)
    assert result.in_water_since == at(3600)


def test_tag_out_without_tag_in_has_no_time():
    result = compute_status([Scan(1, "out", at(60))])
    assert result.in_water_since is None
