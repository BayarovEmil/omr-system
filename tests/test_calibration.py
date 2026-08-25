from __future__ import annotations

from omr.models import MarkMeasurement
from omr.pipeline.decide.calibration import (
    IDENTITY_CALIBRATION,
    SheetCalibration,
    calibrate_sheet,
)


def _mm(value: float) -> MarkMeasurement:
    return MarkMeasurement(
        group_key="0", value="A", fill_ratio=value, mean_intensity=value,
        centroid_dx=0.0, centroid_dy=0.0,
    )


def test_identity_calibration_is_a_true_no_op() -> None:
    for v in [0.0, 0.146, 0.35, 0.7, 1.0]:
        assert IDENTITY_CALIBRATION.normalize(v) == v


def test_calibrate_sheet_finds_bimodal_population() -> None:
    # ~1725 "blank" bubbles clustered low (with a smooth spread of natural
    # scan noise, not exact repeats), ~131 "marked" clustered high - the
    # real proportions measured on an actual filled exam sheet.
    blanks = [_mm(0.10 + 0.08 * (i / 1725)) for i in range(1725)]
    marks = [_mm(0.60 + 0.20 * (i / 131)) for i in range(131)]
    cal = calibrate_sheet({"blanks": blanks, "marks": marks})
    assert cal.blank_level < 0.25
    assert cal.marked_level > 0.45
    assert 0.05 < cal.marked_fraction < 0.15


def test_calibrate_sheet_too_few_samples_is_identity() -> None:
    measurements = {"f": [_mm(0.1), _mm(0.9), _mm(0.2)]}
    cal = calibrate_sheet(measurements)
    assert cal == IDENTITY_CALIBRATION


def test_calibrate_sheet_no_variation_is_identity() -> None:
    measurements = {"f": [_mm(0.3) for _ in range(50)]}
    cal = calibrate_sheet(measurements)
    assert cal == IDENTITY_CALIBRATION


def test_calibrate_sheet_empty_is_identity() -> None:
    assert calibrate_sheet({}) == IDENTITY_CALIBRATION


def test_normalize_floors_denominator_on_near_degenerate_split() -> None:
    # blank/marked barely differ (0.0003 apart) - a real scenario when only
    # a couple of true marks exist against an otherwise near-identical
    # population. Tiny noise around blank_level must NOT blow up into a
    # large normalized value.
    cal = SheetCalibration(blank_level=0.1464, marked_level=0.1467, cut=0.1465, marked_fraction=0.01)
    noisy_blank = 0.1465  # 0.0001 above blank_level - just noise
    assert abs(cal.normalize(noisy_blank)) < 0.05


def test_normalize_still_recognizes_a_genuinely_marked_value() -> None:
    cal = SheetCalibration(blank_level=0.15, marked_level=0.65, cut=0.4, marked_fraction=0.07)
    assert cal.normalize(0.65) > 0.9
    assert cal.normalize(0.15) < 0.1


def test_is_well_separated_true_for_a_real_split() -> None:
    cal = SheetCalibration(blank_level=0.15, marked_level=0.65, cut=0.4, marked_fraction=0.07)
    assert cal.is_well_separated


def test_is_well_separated_false_for_a_near_degenerate_split() -> None:
    cal = SheetCalibration(blank_level=0.1464, marked_level=0.1467, cut=0.1465, marked_fraction=1.0)
    assert not cal.is_well_separated


def test_identity_calibration_has_zero_marked_fraction() -> None:
    # is_well_separated is technically true for identity (span is 1.0 by
    # construction), but marked_fraction is hardcoded to 0.0 - so a
    # fraction-based warning check never fires from identity alone.
    assert IDENTITY_CALIBRATION.marked_fraction == 0.0
