"""letter_grid: C columns x alphabet -> a name string, trailing blanks
trimmed (a name shorter than the grid is normal; a gap in the middle of a
name is not, so only *trailing* blanks are dropped)."""

from __future__ import annotations

from omr.models import FieldResult, FieldSpec, MarkMeasurement
from omr.pipeline.decide import DECIDE
from omr.pipeline.decide.calibration import SheetCalibration
from omr.pipeline.decide.common import (
    aggregate_field,
    decide_group,
    group_measurements,
    ordered_group_keys,
)

BLANK_CHAR = "_"


@DECIDE.register("letter_grid")
def decide_letter_grid(
    field_name: str,
    field: FieldSpec,
    measurements: list[MarkMeasurement],
    calibration: SheetCalibration | None = None,
) -> FieldResult:
    by_group = group_measurements(measurements)
    order = ordered_group_keys(field.group_order, by_group)
    groups = [
        decide_group(key, by_group.get(key, []), field.decision, calibration) for key in order
    ]
    chars = [g.value if g.value is not None else BLANK_CHAR for g in groups]
    while chars and chars[-1] == BLANK_CHAR:
        chars.pop()
    value = "".join(chars)
    status, confidence = aggregate_field(groups)
    return FieldResult(
        field_name=field_name,
        type="letter_grid",
        value=value,
        status=status,
        confidence=confidence,
        groups=groups,
    )
