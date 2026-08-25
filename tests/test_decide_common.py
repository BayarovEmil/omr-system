from __future__ import annotations

from omr.models import DecisionConfig, DecisionStatus, GroupResult, MarkMeasurement
from omr.pipeline.decide.calibration import SheetCalibration
from omr.pipeline.decide.common import (
    aggregate_field,
    group_measurements,
    ordered_group_keys,
    decide_group,
)

DEFAULT = DecisionConfig()


def _m(group_key: str, value: str, fill: float, intensity: float | None = None) -> MarkMeasurement:
    return MarkMeasurement(
        group_key=group_key,
        value=value,
        fill_ratio=fill,
        mean_intensity=fill if intensity is None else intensity,
        centroid_dx=0.0,
        centroid_dy=0.0,
    )


def test_decide_group_no_measurements_is_blank() -> None:
    result = decide_group("0", [], DEFAULT)
    assert result.status == DecisionStatus.BLANK
    assert result.value is None
    assert result.confidence == 1.0


def test_decide_group_all_below_threshold_is_blank() -> None:
    measurements = [_m("0", "A", 0.05), _m("0", "B", 0.03), _m("0", "C", 0.02)]
    result = decide_group("0", measurements, DEFAULT)
    assert result.status == DecisionStatus.BLANK
    assert result.value is None


def test_decide_group_clear_winner_is_ok() -> None:
    measurements = [_m("0", "A", 0.05), _m("0", "B", 0.9), _m("0", "C", 0.02)]
    result = decide_group("0", measurements, DEFAULT)
    assert result.status == DecisionStatus.OK
    assert result.value == "B"
    assert result.confidence > 0.5


def test_decide_group_close_race_below_accept_is_low_confidence() -> None:
    # winner clears accept_threshold(0.35) but only barely beats a
    # runner-up that itself never even reached the floor
    measurements = [_m("0", "A", 0.36), _m("0", "B", 0.32)]
    result = decide_group("0", measurements, DEFAULT)
    assert result.status == DecisionStatus.LOW_CONFIDENCE
    assert result.value == "A"  # still reports a best guess


def test_decide_group_two_dark_marks_is_multiple() -> None:
    measurements = [_m("0", "A", 0.95), _m("0", "B", 0.93), _m("0", "C", 0.05)]
    result = decide_group("0", measurements, DEFAULT)
    assert result.status == DecisionStatus.MULTIPLE
    assert result.value is None


def test_decide_group_one_dark_one_partial_is_erasure_suspected() -> None:
    # close race (small relative margin) where the runner-up clears the
    # floor but isn't "deliberately" dark like the winner
    measurements = [_m("0", "A", 0.60), _m("0", "B", 0.55), _m("0", "C", 0.05)]
    result = decide_group("0", measurements, DEFAULT)
    assert result.status == DecisionStatus.ERASURE_SUSPECTED
    assert result.value is None


def test_decide_group_uses_calibrated_score_not_raw_fill_ratio() -> None:
    # fill_ratio (the old, unreliable signal) says A is the clear winner;
    # mean_intensity (what decide_group actually scores) says B is - and
    # after calibration, B should win.
    calibration = SheetCalibration(blank_level=0.1, marked_level=0.6, cut=0.35, marked_fraction=0.07)
    measurements = [
        _m("0", "A", fill=0.9, intensity=0.12),  # high fill_ratio, but near blank_level
        _m("0", "B", fill=0.4, intensity=0.62),  # lower fill_ratio, but genuinely marked
    ]
    result = decide_group("0", measurements, DEFAULT, calibration)
    assert result.value == "B"
    assert result.status == DecisionStatus.OK


def test_decide_group_printed_baseline_does_not_read_as_marked() -> None:
    # every bubble sits at a printed (non-zero) baseline; none is truly
    # marked. Without calibration, DEFAULT.accept_threshold(0.35) would be
    # cleared by raw intensity 0.4 - with calibration, it correctly isn't.
    calibration = SheetCalibration(blank_level=0.38, marked_level=0.85, cut=0.6, marked_fraction=0.07)
    measurements = [_m("0", "A", fill=0.4, intensity=0.40), _m("0", "B", fill=0.4, intensity=0.41)]
    result = decide_group("0", measurements, DEFAULT, calibration)
    assert result.status == DecisionStatus.BLANK
    assert result.value is None


def test_group_measurements_groups_by_key() -> None:
    measurements = [_m("1", "A", 0.1), _m("1", "B", 0.9), _m("2", "A", 0.5)]
    grouped = group_measurements(measurements)
    assert set(grouped) == {"1", "2"}
    assert len(grouped["1"]) == 2
    assert len(grouped["2"]) == 1


def test_ordered_group_keys_natural_sorts_numeric_strings() -> None:
    grouped = {"10": [], "2": [], "1": []}
    assert ordered_group_keys(None, grouped) == ["1", "2", "10"]


def test_ordered_group_keys_uses_explicit_order_when_given() -> None:
    grouped = {"a": [], "b": []}
    assert ordered_group_keys(["b", "a"], grouped) == ["b", "a"]


def _gr(status: DecisionStatus, confidence: float = 0.8) -> GroupResult:
    return GroupResult(group_key="k", value="A", status=status, confidence=confidence)


def test_aggregate_field_all_ok_is_ok() -> None:
    status, confidence = aggregate_field([_gr(DecisionStatus.OK), _gr(DecisionStatus.OK)])
    assert status == DecisionStatus.OK


def test_aggregate_field_ignores_blank_among_ok() -> None:
    groups = [_gr(DecisionStatus.OK), _gr(DecisionStatus.BLANK, 1.0), _gr(DecisionStatus.OK)]
    status, confidence = aggregate_field(groups)
    assert status == DecisionStatus.OK


def test_aggregate_field_all_blank_is_blank() -> None:
    groups = [_gr(DecisionStatus.BLANK, 1.0), _gr(DecisionStatus.BLANK, 1.0)]
    status, confidence = aggregate_field(groups)
    assert status == DecisionStatus.BLANK
    assert confidence == 1.0


def test_aggregate_field_surfaces_worst_non_blank_status() -> None:
    groups = [
        _gr(DecisionStatus.OK),
        _gr(DecisionStatus.LOW_CONFIDENCE, 0.1),
        _gr(DecisionStatus.MULTIPLE, 0.05),
    ]
    status, confidence = aggregate_field(groups)
    assert status == DecisionStatus.MULTIPLE


def test_aggregate_field_empty_groups_is_blank() -> None:
    status, confidence = aggregate_field([])
    assert status == DecisionStatus.BLANK
    assert confidence == 1.0
