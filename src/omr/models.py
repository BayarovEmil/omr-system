"""Pydantic models for the OMR template contract and pipeline outputs.

Nothing in this module knows about any specific sheet. A template is data;
these are the shapes that data must take.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictModel(BaseModel):
    """Base model: unknown keys are a hard error, not silently ignored."""

    model_config = ConfigDict(extra="forbid", frozen=False)


# --------------------------------------------------------------------------
# Template document
# --------------------------------------------------------------------------


class PageSpec(StrictModel):
    width_px: int = Field(gt=0)
    height_px: int = Field(gt=0)
    dpi: int = Field(gt=0, default=300)


class RegionBox(StrictModel):
    """A rectangular region in the template's canonical pixel space."""

    x: float
    y: float
    w: float = Field(gt=0)
    h: float = Field(gt=0)


class AlignmentMark(StrictModel):
    """One physical alignment reference point (a corner square, a timing
    mark tick, an ArUco marker, ...). The strategy interprets `role` and
    `params`; this model just carries the geometry generically."""

    role: str
    x: float
    y: float
    w: float | None = None
    h: float | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class AlignmentSpec(StrictModel):
    strategy: str
    marks: list[AlignmentMark] = Field(default_factory=list)
    tolerance: float = Field(gt=0, default=4.0)
    params: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _marks_required_for_fiducial_strategies(self) -> "AlignmentSpec":
        if self.strategy == "corner_fiducials" and len(self.marks) < 3:
            raise ValueError(
                "alignment.strategy 'corner_fiducials' requires at least 3 marks"
            )
        return self


class PreprocessStep(StrictModel):
    name: str
    params: dict[str, Any] = Field(default_factory=dict)


class FiducialSignatureSpec(StrictModel):
    corner_count: int = Field(gt=0)
    page_aspect_ratio: float = Field(gt=0)
    aspect_ratio_tolerance: float = Field(gt=0, default=0.02)


class IdentifySpec(StrictModel):
    barcode_region: RegionBox | None = None
    fiducial_signature: FiducialSignatureSpec | None = None


class DecisionConfig(StrictModel):
    accept_threshold: float = Field(ge=0, le=1, default=0.35)
    margin_threshold: float = Field(ge=0, le=1, default=0.15)


class Bubble(StrictModel):
    """One fillable circle: which group it belongs to, what value it
    represents if filled, and where to find it in canonical pixel space."""

    group_key: str
    value: str
    x: float
    y: float
    r: float = Field(gt=0)
    label: str | None = None


class FieldSpec(StrictModel):
    type: str
    required: bool = True
    group_by: str | None = None
    group_order: list[str] | None = None
    options: list[str] | None = None
    decision: DecisionConfig = Field(default_factory=DecisionConfig)
    bubbles: list[Bubble]
    extra: dict[str, Any] = Field(default_factory=dict)

    @field_validator("bubbles")
    @classmethod
    def _non_empty(cls, v: list[Bubble]) -> list[Bubble]:
        if not v:
            raise ValueError("field must declare at least one bubble")
        return v

    @model_validator(mode="after")
    def _group_order_covers_groups(self) -> "FieldSpec":
        if self.group_order is not None:
            declared = set(self.group_order)
            present = {b.group_key for b in self.bubbles}
            missing = present - declared
            if missing:
                raise ValueError(
                    f"group_order is missing group_key(s) present in bubbles: {sorted(missing)}"
                )
        return self


class Template(StrictModel):
    template_id: str
    name: str = ""
    version: str
    description: str = ""
    page: PageSpec
    alignment: AlignmentSpec
    preprocess: list[PreprocessStep] = Field(default_factory=list)
    identify: IdentifySpec = Field(default_factory=IdentifySpec)
    fields: dict[str, FieldSpec]

    @field_validator("fields")
    @classmethod
    def _non_empty_fields(cls, v: dict[str, FieldSpec]) -> dict[str, FieldSpec]:
        if not v:
            raise ValueError("template must declare at least one field")
        return v


# --------------------------------------------------------------------------
# Pipeline outputs
# --------------------------------------------------------------------------


class DecisionStatus(str, Enum):
    OK = "OK"
    BLANK = "BLANK"
    MULTIPLE = "MULTIPLE"
    LOW_CONFIDENCE = "LOW_CONFIDENCE"
    ERASURE_SUSPECTED = "ERASURE_SUSPECTED"


class MarkMeasurement(StrictModel):
    """Output of the Sample stage for a single bubble. Dumb and uniform:
    no notion of "correct" or "question" lives here."""

    group_key: str
    value: str
    fill_ratio: float = Field(ge=0, le=1)
    mean_intensity: float = Field(ge=0, le=1)
    centroid_dx: float
    centroid_dy: float


class GroupResult(StrictModel):
    """The Decide stage's output for one group (one question, one grid
    column, the single group of a single_choice field, ...)."""

    group_key: str
    value: str | None
    status: DecisionStatus
    confidence: float = Field(ge=0, le=1)
    winner_fill: float | None = None
    runner_up_fill: float | None = None
    measurements: list[MarkMeasurement] = Field(default_factory=list)


class FieldResult(StrictModel):
    field_name: str
    type: str
    value: Any
    status: DecisionStatus
    confidence: float = Field(ge=0, le=1)
    groups: list[GroupResult] = Field(default_factory=list)


class AlignmentResult(StrictModel):
    strategy: str
    residual: float = Field(ge=0)
    accepted: bool
    reason: str | None = None
    homography: list[list[float]] | None = None


class IdentifyResult(StrictModel):
    template_id: str
    confidence: float = Field(ge=0, le=1)
    method: str


class SheetResult(StrictModel):
    template_id: str
    template_version: str
    source_file: str
    timestamp: str
    alignment: AlignmentResult
    fields: dict[str, FieldResult]
    overall_status: DecisionStatus
    identify: IdentifyResult | None = None
    warnings: list[str] = Field(default_factory=list)
