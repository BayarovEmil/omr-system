"""Decide stage: field-type decoders, registered by the field's `type` key.

Each decoder receives the field name, its FieldSpec (options, decision
config, bubble layout), the flat list of MarkMeasurement Sample produced
for every bubble in that field, and the sheet's calibration (see
calibration.py) - then groups those by `group_key` (one question, one grid
column, the field's single group for single_choice, ...) and assembles a
FieldResult. Nothing here knows what a "question" or a "name" means for
any specific sheet; that's entirely driven by the template's declared
field `type` and `group_key`s.
"""

from __future__ import annotations

from typing import Callable

from omr.models import FieldResult, FieldSpec, MarkMeasurement, Template
from omr.pipeline.decide.calibration import SheetCalibration, calibrate_sheet
from omr.registry import Registry

DecideFn = Callable[[str, FieldSpec, list[MarkMeasurement], "SheetCalibration | None"], FieldResult]
DECIDE: Registry[DecideFn] = Registry("field decoder")

# Importing the field-type modules registers them as a side effect.
from omr.pipeline.decide import answers, digit_grid, letter_grid, single_choice  # noqa: E402,F401


def decide_template(
    template: Template, measurements: dict[str, list[MarkMeasurement]]
) -> dict[str, FieldResult]:
    """Decide every field in the template from its Sample measurements.

    Calibration (blank/marked population levels) is computed once across
    every bubble on the sheet, then shared by every field's decision -
    it's a property of this scan, not of any one field.
    """
    calibration = calibrate_sheet(measurements)
    return {
        name: DECIDE.get(field.type)(name, field, measurements.get(name, []), calibration)
        for name, field in template.fields.items()
    }
