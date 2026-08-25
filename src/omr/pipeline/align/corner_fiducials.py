"""corner_fiducials alignment strategy.

Finds four solid square marks near the four corners of a preprocessed
(binary) scan and fits a homography into the template's canonical pixel
space.

Candidates are matched to a role (top_left, top_right, ...) by proximity to
that role's *expected* position - derived from the template's own declared
mark position, normalized by the template's page size, then projected onto
the scan's actual dimensions. This is deliberately not "biggest dark
squarish blob in this quadrant of the image": on a real, hand-filled,
photographed sheet there are dozens of similarly-sized, similarly-dark,
squarish blobs (pen-filled bubbles) scattered across the page, and a
quadrant-only heuristic readily locks onto one of those instead of the
actual fiducial. Position-proximity to the template-declared corner is a
far more reliable signal in practice, especially since photo blur/JPEG
artefacts degrade shape crispness (contour "extent") to the point that a
true fiducial and a filled bubble can become hard to tell apart by shape
alone.

Corner extraction uses each candidate's minimum-area (rotated) bounding
rectangle rather than an axis-aligned bounding box, so a sheet photographed
at a mild angle doesn't feed a systematically wrong set of corner points
into the homography solve.
"""

from __future__ import annotations

from typing import Any, NamedTuple

import cv2
import numpy as np
import numpy.typing as npt

from omr.models import AlignmentMark, AlignmentResult, Template
from omr.pipeline.align import ALIGN

Image = npt.NDArray[Any]

_ROLES = ("top_left", "top_right", "bottom_left", "bottom_right")

# Progressively widen the search radius (as a fraction of the scan's own
# width/height) around each role's expected position until a candidate is
# found - tight first, so an interior pen mark that happens to be roughly
# the right size never outranks the true fiducial sitting close to where
# the template says it should be.
_SEARCH_MARGIN_STEPS = (0.10, 0.20, 0.35)

_MIN_EXTENT = 0.15
_AREA_FLOOR_FRACTION = 2e-5
_AREA_CEIL_FRACTION = 0.01
_ASPECT_RANGE = (0.6, 1.4)

_UNRECOVERABLE_RESIDUAL = 1.0e6


class _Candidate(NamedTuple):
    x: int
    y: int
    w: int
    h: int
    area: float
    contour: Any = None

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.w / 2.0, self.y + self.h / 2.0)

    def rotated_corners(self) -> list[tuple[float, float]]:
        """The candidate's 4 corners in [top_left, top_right, bottom_right,
        bottom_left] order, using the minimum-area rotated rectangle so a
        mildly rotated square still yields the right corner points."""
        cx, cy = self.center
        default = {
            ("top", "left"): (float(self.x), float(self.y)),
            ("top", "right"): (float(self.x + self.w), float(self.y)),
            ("bottom", "right"): (float(self.x + self.w), float(self.y + self.h)),
            ("bottom", "left"): (float(self.x), float(self.y + self.h)),
        }
        if self.contour is not None:
            box = cv2.boxPoints(cv2.minAreaRect(self.contour))
            for px, py in box:
                key = ("top" if py < cy else "bottom", "left" if px < cx else "right")
                default[key] = (float(px), float(py))
        return [
            default[("top", "left")],
            default[("top", "right")],
            default[("bottom", "right")],
            default[("bottom", "left")],
        ]


def _find_square_candidates(binary: Image) -> list[_Candidate]:
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    image_area = float(binary.shape[0] * binary.shape[1])
    candidates = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        area = float(w * h)
        if area < image_area * _AREA_FLOOR_FRACTION or area > image_area * _AREA_CEIL_FRACTION:
            continue
        aspect = w / h if h else 0.0
        if not (_ASPECT_RANGE[0] <= aspect <= _ASPECT_RANGE[1]):
            continue
        extent = cv2.contourArea(contour) / area if area else 0.0
        if extent < _MIN_EXTENT:
            continue
        candidates.append(_Candidate(x, y, w, h, area, contour))
    return candidates


def _expected_position(
    mark: AlignmentMark, template: Template, image_shape: tuple[int, int]
) -> tuple[float, float]:
    height, width = image_shape
    return (
        (mark.x / template.page.width_px) * width,
        (mark.y / template.page.height_px) * height,
    )


def _match_fiducials(
    candidates: list[_Candidate],
    marks_by_role: dict[str, AlignmentMark],
    template: Template,
    image_shape: tuple[int, int],
) -> dict[str, _Candidate]:
    height, width = image_shape
    expected = {
        role: _expected_position(marks_by_role[role], template, image_shape) for role in _ROLES
    }
    matched: dict[str, _Candidate] = {}
    used: set[int] = set()
    for margin in _SEARCH_MARGIN_STEPS:
        radius_x, radius_y = margin * width, margin * height
        for role in _ROLES:
            if role in matched:
                continue
            expected_x, expected_y = expected[role]
            best: _Candidate | None = None
            best_dist = 0.0
            for candidate in candidates:
                if id(candidate) in used:
                    continue
                cx, cy = candidate.center
                if abs(cx - expected_x) > radius_x or abs(cy - expected_y) > radius_y:
                    continue
                dist = (cx - expected_x) ** 2 + (cy - expected_y) ** 2
                if best is None or dist < best_dist:
                    best, best_dist = candidate, dist
            if best is not None:
                matched[role] = best
                used.add(id(best))
    return matched


def _mark_corners(mark: AlignmentMark) -> list[tuple[float, float]]:
    half_w = (mark.w or 40.0) / 2
    half_h = (mark.h or 40.0) / 2
    return [
        (mark.x - half_w, mark.y - half_h),
        (mark.x + half_w, mark.y - half_h),
        (mark.x + half_w, mark.y + half_h),
        (mark.x - half_w, mark.y + half_h),
    ]


@ALIGN.register("corner_fiducials")
def align_corner_fiducials(
    binary: Image, template: Template
) -> tuple[AlignmentResult, Image | None]:
    marks_by_role = {m.role: m for m in template.alignment.marks}
    required_roles = set(_ROLES)
    missing_roles = required_roles - set(marks_by_role)
    if missing_roles:
        return (
            AlignmentResult(
                strategy="corner_fiducials",
                residual=_UNRECOVERABLE_RESIDUAL,
                accepted=False,
                reason=f"template is missing alignment marks for role(s): {sorted(missing_roles)}",
            ),
            None,
        )

    candidates = _find_square_candidates(binary)
    matched = _match_fiducials(candidates, marks_by_role, template, binary.shape[:2])
    missing = required_roles - set(matched)
    if missing:
        return (
            AlignmentResult(
                strategy="corner_fiducials",
                residual=_UNRECOVERABLE_RESIDUAL,
                accepted=False,
                reason=(
                    f"could not find a corner fiducial for: {sorted(missing)} "
                    f"(found {len(matched)} of 4)"
                ),
            ),
            None,
        )

    src_points: list[tuple[float, float]] = []
    dst_points: list[tuple[float, float]] = []
    for role in required_roles:
        src_points.extend(matched[role].rotated_corners())
        dst_points.extend(_mark_corners(marks_by_role[role]))

    src = np.array(src_points, dtype=np.float64)
    dst = np.array(dst_points, dtype=np.float64)
    homography, _ = cv2.findHomography(src, dst, method=0)
    if homography is None:
        return (
            AlignmentResult(
                strategy="corner_fiducials",
                residual=_UNRECOVERABLE_RESIDUAL,
                accepted=False,
                reason="homography solve failed (degenerate fiducial geometry)",
            ),
            None,
        )

    projected = cv2.perspectiveTransform(src.reshape(-1, 1, 2), homography).reshape(-1, 2)
    residual = float(np.max(np.linalg.norm(projected - dst, axis=1)))
    accepted = residual <= template.alignment.tolerance
    reason = (
        None
        if accepted
        else f"corner fiducial residual {residual:.2f}px exceeds tolerance "
        f"{template.alignment.tolerance:.2f}px"
    )
    result = AlignmentResult(
        strategy="corner_fiducials",
        residual=residual,
        accepted=accepted,
        reason=reason,
        homography=homography.tolist(),
    )
    return result, homography
