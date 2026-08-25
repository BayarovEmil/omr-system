"""The primary Python API. A thin orchestrator over the pipeline stages -
no sheet-specific or field-type-specific logic lives here."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy.typing as npt

from omr.models import (
    AlignmentResult,
    DecisionStatus,
    FieldResult,
    MarkMeasurement,
    SheetResult,
    Template,
)
from omr.pipeline.align import ALIGN
from omr.pipeline.decide import decide_template
from omr.pipeline.decide.calibration import calibrate_sheet
from omr.pipeline.preprocess import run_preprocess
from omr.pipeline.sample import sample_template
from omr.templates.loader import discover_templates

# OpenCV's type stubs don't preserve dtype precision across calls (a
# threshold or warp can come back typed as int/float even though it's
# uint8 at runtime), so we type images as "an ndarray", not "a uint8
# ndarray" - that's the honest contract cv2 actually gives us.
Image = npt.NDArray[Any]

_FIELD_SEVERITY = {
    DecisionStatus.OK: 0,
    DecisionStatus.LOW_CONFIDENCE: 1,
    DecisionStatus.ERASURE_SUSPECTED: 2,
    DecisionStatus.MULTIPLE: 3,
}

# On a genuine sheet, only a small fraction of all bubbles are ever
# actually marked (~7% is typical for this exam layout). If calibration
# says a quarter or more of the whole page is "marked", that's not a
# heavily-answered sheet - it's the blank/marked split collapsing, and the
# resulting decisions shouldn't be trusted without a human looking first.
_MARKED_FRACTION_WARNING_THRESHOLD = 0.25


class EngineError(Exception):
    """Raised for usage errors: unknown template, unreadable image, etc."""


class DebugResult:
    def __init__(
        self,
        overlay_bgr: Image,
        alignment: AlignmentResult,
        measurements: dict[str, list[MarkMeasurement]],
    ) -> None:
        self.overlay_bgr = overlay_bgr
        self.alignment = alignment
        self.measurements = measurements


def _overall_status(fields: dict[str, FieldResult], template: Template) -> DecisionStatus:
    """A required field that came back entirely BLANK is worth surfacing
    as BLANK; a required field is defined per-template via `required`, so
    that judgement call lives in the template, not here."""
    worst = DecisionStatus.OK
    worst_rank = 0
    for name, result in fields.items():
        if result.status == DecisionStatus.BLANK:
            if template.fields[name].required and worst_rank < 1:
                worst, worst_rank = DecisionStatus.BLANK, 1
            continue
        rank = _FIELD_SEVERITY.get(result.status, 0)
        if rank > worst_rank:
            worst, worst_rank = result.status, rank
    return worst


class Engine:
    def __init__(self, templates: dict[str, Template]) -> None:
        self.templates = templates

    @classmethod
    def from_templates(cls, directory: str | Path) -> "Engine":
        return cls(discover_templates(directory))

    def _template(self, template_id: str) -> Template:
        try:
            return self.templates[template_id]
        except KeyError as exc:
            available = ", ".join(sorted(self.templates)) or "<none>"
            raise EngineError(
                f"Unknown template '{template_id}'. Loaded templates: {available}"
            ) from exc

    def _extract(
        self, image_path: str | Path, template: Template
    ) -> tuple[AlignmentResult, dict[str, list[MarkMeasurement]], Image]:
        """Preprocess -> Align -> Sample. Returns the alignment result, the
        per-field measurements (empty if alignment was rejected), and the
        aligned colour image (for anyone drawing on it, e.g. the debug
        overlay). Never raises on a badly aligned sheet - that's reported
        via ``alignment.accepted`` so the caller can still see *why*."""
        raw = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if raw is None:
            raise EngineError(f"Could not read image: {image_path}")

        trace = run_preprocess(raw, template.preprocess)
        trace_by_name = dict(trace)
        gray = trace_by_name.get("channel_select", trace[min(1, len(trace) - 1)][1])
        binary = trace[-1][1]

        align_fn = ALIGN.get(template.alignment.strategy)
        alignment, homography = align_fn(binary, template)

        canonical_size = (template.page.width_px, template.page.height_px)
        if homography is not None:
            aligned_color = cv2.warpPerspective(raw, homography, canonical_size)
            aligned_gray = cv2.warpPerspective(gray, homography, canonical_size)
            aligned_binary = cv2.warpPerspective(binary, homography, canonical_size)
        else:
            aligned_color = cv2.resize(raw, canonical_size)
            aligned_gray = cv2.resize(gray, canonical_size)
            aligned_binary = cv2.resize(binary, canonical_size)

        if alignment.accepted:
            measurements = sample_template(aligned_gray, aligned_binary, template)
        else:
            measurements = {}

        return alignment, measurements, aligned_color

    def debug(self, image_path: str | Path, template_id: str) -> DebugResult:
        """Preprocess -> Align -> Sample, returned as an annotated overlay."""
        from omr.export.annotate import draw_debug_overlay

        template = self._template(template_id)
        alignment, measurements, aligned_color = self._extract(image_path, template)
        overlay = draw_debug_overlay(aligned_color, template, measurements, alignment)
        return DebugResult(overlay, alignment, measurements)

    def read(self, image_path: str | Path, template_id: str) -> SheetResult:
        """Preprocess -> Align -> Sample -> Decide: what was actually
        marked on the sheet, field by field, with a status and confidence
        for each. If alignment is rejected, every field comes back BLANK
        with a warning explaining why - it never guesses on a bad sheet."""
        template = self._template(template_id)
        alignment, measurements, _aligned_color = self._extract(image_path, template)

        if alignment.accepted:
            fields = decide_template(template, measurements)
            overall_status = _overall_status(fields, template)
            warnings: list[str] = []
            calibration = calibrate_sheet(measurements)
            if (
                calibration.is_well_separated
                and calibration.marked_fraction > _MARKED_FRACTION_WARNING_THRESHOLD
            ):
                warnings.append(
                    f"{calibration.marked_fraction:.1%} of all bubbles calibrated as "
                    "marked - unusually high (a valid sheet is typically well under "
                    "25%). The blank/marked split may have collapsed; treat this "
                    "sheet's decisions with caution."
                )
        else:
            fields = {
                name: FieldResult(
                    field_name=name,
                    type=field.type,
                    value=None,
                    status=DecisionStatus.BLANK,
                    confidence=0.0,
                    groups=[],
                )
                for name, field in template.fields.items()
            }
            overall_status = DecisionStatus.BLANK
            warnings = [alignment.reason or "alignment rejected"]

        return SheetResult(
            template_id=template.template_id,
            template_version=template.version,
            source_file=str(image_path),
            timestamp=datetime.now(timezone.utc).isoformat(),
            alignment=alignment,
            fields=fields,
            overall_status=overall_status,
            warnings=warnings,
        )
