"""Status engine rules, spec §8.2 (pure function, no database).

Each rule from the transition table has a test named after it.
"""

import datetime

import pytest

from tagging.status import (
    IN_WATER,
    NOT_EXPECTED,
    OUT,
    Correction,
    Reason,
    Scan,
    compute_status,
)

T0 = datetime.datetime(2026, 1, 10, 9, 0, tzinfo=datetime.UTC)


def at(minutes: float) -> datetime.datetime:
    return T0 + datetime.timedelta(minutes=minutes)


def scans(*actions: str) -> list[Scan]:
    """Scans one minute apart, e.g. scans("in", "out")."""
    return [Scan(id=i + 1, action=a, time=at(i + 1)) for i, a in enumerate(actions)]


def result_of(*actions: str, multi_leg: bool = False):
    return compute_status(scans(*actions), multi_leg=multi_leg)


def reasons(result) -> list[str]:
    return [flag.reason for flag in result.flags]


# --- Starting point ---------------------------------------------------------------


def test_no_scans_means_not_expected_and_no_flag():
    result = compute_status([])
    assert (result.status, result.needs_review, result.flags) == (NOT_EXPECTED, False, ())


# --- §8.2 transition table --------------------------------------------------------


def test_req_sta_01_not_expected_tag_in_goes_in_the_water():
    result = result_of("in")
    assert (result.status, result.needs_review) == (IN_WATER, False)


def test_req_sta_02_tag_out_without_tag_in_is_out_and_flagged():
    result = result_of("out")
    assert (result.status, result.needs_review) == (OUT, True)
    assert reasons(result) == [Reason.TAG_OUT_WITHOUT_TAG_IN]


def test_req_sta_03_repeated_tag_in_stays_in_water_and_flagged():
    result = result_of("in", "in")
    assert (result.status, result.needs_review) == (IN_WATER, True)
    assert reasons(result) == [Reason.REPEATED_TAG_IN]


def test_req_sta_04_in_the_water_tag_out_is_out():
    result = result_of("in", "out")
    assert (result.status, result.needs_review) == (OUT, False)


def test_req_sta_05_repeated_tag_out_stays_out_and_flagged():
    result = result_of("in", "out", "out")
    assert (result.status, result.needs_review) == (OUT, True)
    assert reasons(result) == [Reason.REPEATED_TAG_OUT]


def test_req_sta_06_multi_leg_tag_in_after_tag_out_is_normal():
    result = result_of("in", "out", "in", multi_leg=True)
    assert (result.status, result.needs_review) == (IN_WATER, False)


def test_req_sta_07_single_leg_re_entry_after_finishing_is_flagged():
    result = result_of("in", "out", "in", multi_leg=False)
    assert (result.status, result.needs_review) == (IN_WATER, True)
    assert reasons(result) == [Reason.RE_ENTRY]


# --- Flags carry the scan that caused them (REQ-REV-01) ---------------------------


def test_flag_identifies_the_scan_that_caused_it():
    result = result_of("in", "out", "out")
    (flag,) = result.flags
    assert flag.scan_id == 3
    assert flag.time == at(3)


def test_flags_accumulate():
    result = result_of("out", "out")
    assert reasons(result) == [Reason.TAG_OUT_WITHOUT_TAG_IN, Reason.REPEATED_TAG_OUT]


def test_a_flag_is_not_cleared_by_later_normal_scans():
    # Safety bias: only a review clears a flag.
    result = result_of("in", "in", "out", multi_leg=True)
    assert (result.status, result.needs_review) == (OUT, True)


# --- Ordering ---------------------------------------------------------------------


def test_scans_are_applied_in_time_order_not_list_order():
    out_scan = Scan(id=1, action="out", time=at(10))
    in_scan = Scan(id=2, action="in", time=at(5))
    result = compute_status([out_scan, in_scan])
    assert (result.status, result.needs_review) == (OUT, False)


def test_same_time_scans_are_ordered_by_id():
    result = compute_status([Scan(2, "out", at(1)), Scan(1, "in", at(1))])
    assert (result.status, result.needs_review) == (OUT, False)


# --- Reviews (REQ-REV-02/03) ------------------------------------------------------


def test_req_rev_02_review_sets_status_and_clears_earlier_flags():
    result = compute_status(scans("out", "out"), [Correction(new_status=OUT, time=at(5))])
    assert (result.status, result.needs_review, result.flags) == (OUT, False, ())


def test_req_rev_03_manual_status_without_any_scan():
    # e.g. swimmer left the water by boat
    result = compute_status(scans("in"), [Correction(new_status=OUT, time=at(5))])
    assert (result.status, result.needs_review) == (OUT, False)


def test_scans_after_a_review_still_apply_and_can_flag_again():
    result = compute_status(
        scans("out", "out", "out", "out", "out", "out"),  # last scan at minute 6
        [Correction(new_status=OUT, time=at(5.5))],
    )
    assert (result.status, result.needs_review) == (OUT, True)
    assert [f.scan_id for f in result.flags] == [6]


# --- Inputs the engine must not act on --------------------------------------------


def test_collect_scans_never_change_status():
    # REQ-WRB-06 (flagging collect-while-unsafe is card P2-07)
    assert result_of("in", "collect").status == IN_WATER
    assert result_of("collect").status == NOT_EXPECTED


def test_unknown_action_is_rejected():
    with pytest.raises(ValueError):
        compute_status([Scan(1, "sideways", at(1))])


def test_engine_is_deterministic():
    data = scans("in", "in", "out", "out")
    assert compute_status(data) == compute_status(list(reversed(data)))
