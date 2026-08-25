"""single_choice: one bubble from a flat list -> the option value."""

from __future__ import annotations

from omr.models import FieldResult, FieldSpec, MarkMeasurement
from omr.pipeline.decide import DECIDE
from omr.pipeline.decide.calibration import SheetCalibration
from omr.pipeline.decide.common import aggregate_field, decide_group


@DECIDE.register("single_choice")
def decide_single_choice(
    field_name: str,
    field: FieldSpec,
    measurements: list[MarkMeasurement],
    calibration: SheetCalibration | None = None,
) -> FieldResult:
    group_key = field.bubbles[0].group_key if field.bubbles else "0"
    group = decide_group(group_key, measurements, field.decision, calibration)
    status, confidence = aggregate_field([group])
    return FieldResult(
        field_name=field_name,
        type="single_choice",
        value=group.value,
        status=status,
        confidence=confidence,
        groups=[group],
    )
