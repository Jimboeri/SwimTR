"""Status engine part 2 (spec §8.2, §8.4): duplicates, mass start, collection,
skipped phases. Pure function tests, no database."""

import datetime

from tagging.status import (
    IN_WATER,
    NOT_EXPECTED,
    OUT,
    Correction,
    Reason,
    Scan,
    compute_status,
    tagged_in_during,
)

T0 = datetime.datetime(2026, 1, 10, 9, 0, tzinfo=datetime.UTC)
WINDOW = datetime.timedelta(seconds=30)


def at(seconds: float) -> datetime.datetime:
    return T0 + datetime.timedelta(seconds=seconds)


def reasons(result) -> list[str]:
    return [f.reason for f in result.flags]


# --- Duplicate reads --------------------------------------------------------------


def test_double_tap_on_same_device_within_window_is_a_duplicate():
    result = compute_status(
        [Scan(1, "in", at(0), device_id=1), Scan(2, "in", at(5), device_id=1)],
        duplicate_window=WINDOW,
    )
    assert (result.status, result.needs_review) == (IN_WATER, False)
    assert result.duplicates == (2,)


def test_repeat_after_the_window_is_not_a_duplicate():
    result = compute_status(
        [Scan(1, "in", at(0), device_id=1), Scan(2, "in", at(31), device_id=1)],
        duplicate_window=WINDOW,
    )
    assert reasons(result) == [Reason.REPEATED_TAG_IN]
    assert result.duplicates == ()


def test_same_action_on_a_different_device_is_not_a_duplicate():
    # Two staff tagging the same swimmer out is worth a look.
    result = compute_status(
        [
            Scan(1, "in", at(0), device_id=1),
            Scan(2, "out", at(60), device_id=1),
            Scan(3, "out", at(65), device_id=2),
        ],
        duplicate_window=WINDOW,
    )
    assert reasons(result) == [Reason.REPEATED_TAG_OUT]


def test_duplicate_must_follow_immediately():
    # in (A), out (B), in (A) within 30s: the second tag-in is a real re-entry.
    result = compute_status(
        [
            Scan(1, "in", at(0), device_id=1),
            Scan(2, "out", at(10), device_id=2),
            Scan(3, "in", at(20), device_id=1),
        ],
        duplicate_window=WINDOW,
    )
    assert result.duplicates == ()
    assert reasons(result) == [Reason.RE_ENTRY]


def test_window_is_measured_from_the_previous_scan_not_the_first():
    # Taps every 20s: each is a duplicate of the one before it.
    scans = [Scan(i, "in", at(i * 20), device_id=1) for i in range(1, 5)]
    result = compute_status(scans, duplicate_window=WINDOW)
    assert result.duplicates == (2, 3, 4)
    assert result.needs_review is False


def test_no_window_means_no_duplicates():
    result = compute_status([Scan(1, "in", at(0)), Scan(2, "in", at(1))])
    assert reasons(result) == [Reason.REPEATED_TAG_IN]


# --- REQ-STA-11 every scan is kept ------------------------------------------------


def test_req_sta_11_duplicates_are_reported_not_discarded():
    scans = [Scan(1, "out", at(0), device_id=1), Scan(2, "out", at(3), device_id=1)]
    result = compute_status(scans, duplicate_window=WINDOW)
    assert result.duplicates == (2,)
    assert [f.scan_id for f in result.flags] == [1]  # the anomaly itself still flagged


# --- REQ-STA-08 mass start ------------------------------------------------------


def test_req_sta_08_auto_start_puts_not_expected_swimmer_in_the_water():
    result = compute_status([], auto_start_at=at(0))
    assert (result.status, result.needs_review) == (IN_WATER, False)


def test_req_sta_08_tag_out_after_auto_start_is_normal():
    result = compute_status([Scan(1, "out", at(600))], auto_start_at=at(0))
    assert (result.status, result.needs_review) == (OUT, False)


def test_req_sta_08_tag_in_before_auto_start_is_not_doubled():
    # REQ-EVT-05: warm-up tag-in while Open; the start doesn't flag it.
    result = compute_status([Scan(1, "in", at(-300))], auto_start_at=at(0))
    assert (result.status, result.needs_review) == (IN_WATER, False)


def test_req_sta_08_optional_tag_in_after_auto_start_is_not_an_anomaly():
    # REQ-EVT-02: tag-in is optional in mass start mode.
    result = compute_status([Scan(1, "in", at(60))], auto_start_at=at(0))
    assert (result.status, result.needs_review) == (IN_WATER, False)


def test_without_auto_start_nobody_is_in_the_water():
    assert compute_status([]).status == NOT_EXPECTED


# --- REQ-WRB-06 collecting bands --------------------------------------------------


def test_req_wrb_06_collect_after_tag_out_changes_nothing():
    # The normal flow: tag out at the exit, hand the band back later. Not a repeated tag-out.
    result = compute_status(
        [Scan(1, "in", at(0)), Scan(2, "out", at(60)), Scan(3, "collect", at(90))]
    )
    assert (result.status, result.needs_review) == (OUT, False)
    assert result.intervals[-1].end == at(60)  # the tag-out stays the out time


def test_req_wrb_06_collect_from_swimmer_in_the_water_takes_them_out():
    result = compute_status([Scan(1, "in", at(0)), Scan(2, "collect", at(60))])
    assert (result.status, result.needs_review) == (OUT, False)
    assert result.intervals[-1].end == at(60)


def test_req_wrb_06_collect_without_tag_in_is_flagged_like_a_tag_out():
    result = compute_status([Scan(1, "collect", at(0))])
    assert result.status == OUT
    assert reasons(result) == [Reason.TAG_OUT_WITHOUT_TAG_IN]


def test_req_wrb_06_collect_from_flagged_swimmer_adds_nothing():
    result = compute_status([Scan(1, "out", at(0)), Scan(2, "collect", at(60))])
    assert reasons(result) == [Reason.TAG_OUT_WITHOUT_TAG_IN]


def test_req_wrb_06_collect_after_mass_start_takes_them_out():
    result = compute_status([Scan(1, "collect", at(60))], auto_start_at=at(0))
    assert (result.status, result.needs_review) == (OUT, False)


def test_req_wrb_06_multi_leg_collect_ends_the_phase_swim():
    scans = [Scan(1, "in", at(0)), Scan(2, "collect", at(60)), Scan(3, "in", at(120))]
    result = compute_status(scans, multi_leg=True)
    assert (result.status, result.needs_review) == (IN_WATER, False)


def test_req_wrb_06_tag_in_after_collect_is_a_re_entry():
    result = compute_status(
        [Scan(1, "in", at(0)), Scan(2, "collect", at(60)), Scan(3, "in", at(90))]
    )
    assert result.status == IN_WATER
    assert reasons(result) == [Reason.RE_ENTRY]


# --- REQ-STA-09 skipped phases ----------------------------------------------------


def test_req_sta_09_skipping_a_phase_leaves_swimmer_out():
    phase2_start = at(3600)
    scans = [Scan(1, "in", at(0)), Scan(2, "out", at(1800))]
    result = compute_status(scans, multi_leg=True)
    assert (result.status, result.needs_review) == (OUT, False)
    assert not tagged_in_during(scans, phase2_start, None)  # "not swimming this phase"


def test_tagged_in_during_a_phase():
    scans = [Scan(1, "in", at(0)), Scan(2, "out", at(100)), Scan(3, "in", at(4000))]
    assert tagged_in_during(scans, at(0), at(3600))
    assert tagged_in_during(scans, at(3600), None)
    assert not tagged_in_during(scans, at(200), at(3600))


# --- §8.4 worked example (multi-leg) ----------------------------------------------


def test_section_8_4_worked_example():
    phase2 = at(3600)
    a = [Scan(1, "in", at(0), 1), Scan(2, "out", at(1800), 2)]
    b = [Scan(3, "in", at(0), 1), Scan(4, "out", at(1700), 2)]
    c = [
        Scan(5, "in", at(0), 1),
        Scan(6, "out", at(1750), 2),
        # forgets to tag in for phase 2, then tagged out twice a minute apart on two devices
        Scan(7, "out", at(5000), 2),
        Scan(8, "out", at(5060), 3),
    ]

    swimmer_a = compute_status(a, multi_leg=True, duplicate_window=WINDOW)
    swimmer_b = compute_status(b, multi_leg=True, duplicate_window=WINDOW)
    swimmer_c = compute_status(c, multi_leg=True, duplicate_window=WINDOW)

    assert (swimmer_a.status, swimmer_a.needs_review) == (OUT, False)  # confirmed safe
    assert (swimmer_b.status, swimmer_b.needs_review) == (OUT, False)
    assert not tagged_in_during(b, phase2, None)  # not swimming this phase
    assert (swimmer_c.status, swimmer_c.needs_review) == (OUT, True)  # REQ-STA-05
    assert set(reasons(swimmer_c)) == {Reason.REPEATED_TAG_OUT}


def test_review_still_clears_flags_from_part_2_rules():
    result = compute_status(
        [Scan(1, "in", at(0)), Scan(2, "collect", at(60))],
        [Correction(new_status=OUT, time=at(120))],
    )
    assert (result.status, result.needs_review) == (OUT, False)
