"""answers: N independent question groups -> per-question answers."""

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


@DECIDE.register("answers")
def decide_answers(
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
    value = {g.group_key: g.value for g in groups}
    status, confidence = aggregate_field(groups)
    return FieldResult(
        field_name=field_name,
        type="answers",
        value=value,
        status=status,
        confidence=confidence,
        groups=groups,
    )
