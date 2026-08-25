"""digit_grid: C columns x 0-9 -> a digit string (per-column blanks allowed).

Position matters for a numeric ID (a blank column can't just be dropped -
that would shift every digit after it), so a blank column is rendered as
"_" rather than skipped, keeping the string's length equal to the column
count.
"""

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


@DECIDE.register("digit_grid")
def decide_digit_grid(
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
    value = "".join(g.value if g.value is not None else BLANK_CHAR for g in groups)
    status, confidence = aggregate_field(groups)
    return FieldResult(
        field_name=field_name,
        type="digit_grid",
        value=value,
        status=status,
        confidence=confidence,
        groups=groups,
    )
