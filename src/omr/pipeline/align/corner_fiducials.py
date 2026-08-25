"""corner_fiducials alignment strategy.

Finds four solid square marks near the four corners of a preprocessed
(binary) scan and fits a homography into the template's canonical pixel
space.

Candidates are selected by internal geometric consistency, not by any
assumption about where they "should" sit relative to the photo's own
dimensions: the four true fiducials, wherever they land in the photo,
form a near-perfect rectangle with four mutually similar-sized squares.
Concretely, every 4-candidate subset is scored on how rectangular its
quadrilateral is (equal diagonals, equal opposite sides) and how close
its four areas are to each other; the best-scoring subset under a
threshold is taken as the fiducials.

This is deliberately independent of the input image's overall size,
aspect ratio, or how the sheet is framed within it - an earlier version
anchored each candidate to "the position the template says this corner
should be, as a fraction of the whole input image," which implicitly
assumed the photo was proportional to the canonical page. That breaks the
moment the photo has any extra margin, crop, or embedding that violates
that proportionality - exactly the situations fiducials exist to make
irrelevant. A later version selected the 4 candidates nearest the corners
of the convex hull of *every* candidate's centre - but a single stray
dark object anywhere in the photo (inside the sheet or out in the
background) can single-handedly skew that hull's bounding rectangle
enough to knock out a real fiducial, since one outlier corrupts a
whole-set hull. Scoring individual 4-subsets in isolation means one
outlier only ever costs its own candidate slot, never the other three.

It also, as a side effect, still avoids the naive "biggest dark
squarish blob" failure mode (locking onto a pen-filled bubble on a real,
hand-filled sheet): a pen-filled bubble sits deep in the page interior,
so any subset containing it forms a badly skewed quadrilateral against
the three real corners and loses to the true 4-subset's near-perfect
rectangle, no matter how big or dark it is.

Corner extraction uses each candidate's minimum-area (rotated) bounding
rectangle rather than an axis-aligned bounding box, so a sheet photographed
at a mild angle doesn't feed a systematically wrong set of corner points
into the homography solve.
"""

from __future__ import annotations

import itertools
import math
from typing import Any, NamedTuple

import cv2
import numpy as np
import numpy.typing as npt

from omr.models import AlignmentMark, AlignmentResult, Template
from omr.pipeline.align import ALIGN

Image = npt.NDArray[Any]

_ROLES = ("top_left", "top_right", "bottom_left", "bottom_right")

_MIN_EXTENT = 0.15
_AREA_FLOOR_FRACTION = 2e-5
_AREA_CEIL_FRACTION = 0.01
_ASPECT_RANGE = (0.6, 1.4)

# A filled circle (an answer bubble) and a filled square (a fiducial) can
# have nearly identical bounding-box aspect ratio and extent once the
# square is even mildly rotated by camera angle - extent alone doesn't
# reliably tell them apart. Approximating the contour's polygon does: a
# square-ish mark reduces to ~4 vertices regardless of rotation, while a
# circle reduces to many. This is what actually keeps the fiducial search
# from also treating every answer bubble on the sheet as a candidate.
_MAX_POLY_VERTICES = 6

# The four true fiducials are printed identically, so their detected areas
# should be close to each other. If a candidate 4-subset's areas differ by
# more than this factor, at least one of them is probably not a real
# fiducial (a stray dark region elsewhere in the photo, say) - discard
# that subset rather than let it win the rectangularity search.
_MAX_AREA_RATIO = 3.0

# A perfect rectangle scores 0 (see _rectangularity_error). Real photos
# have some perspective skew, so this must tolerate that - but a subset
# that includes a stray point instead of a real fiducial produces a
# grossly skewed quadrilateral, scoring far above this threshold.
_MAX_RECTANGULARITY_ERROR = 0.35

# Every square-shaped candidate is checked against every other 4 of them;
# this is only combinatorially fine because the area/aspect/extent filters
# in _find_square_candidates should already leave a handful of candidates
# on a real scan. If preprocessing noise ever leaves more than this many,
# fail closed rather than spend seconds enumerating C(n, 4) subsets.
_MAX_CANDIDATES_FOR_SEARCH = 60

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
        perimeter = cv2.arcLength(contour, True)
        if perimeter == 0:
            continue
        approx = cv2.approxPolyDP(contour, 0.03 * perimeter, True)
        if len(approx) > _MAX_POLY_VERTICES:
            continue  # too many vertices to be a square: almost certainly a bubble
        candidates.append(_Candidate(x, y, w, h, area, contour))
    return candidates


def _assign_roles(chosen: list[_Candidate]) -> dict[str, _Candidate]:
    """top/bottom, left/right relative to the *chosen four's own* centroid
    - not the image's centre or dimensions, so this stays correct no
    matter where the sheet sits within a larger or differently-shaped
    photo. Returns fewer than 4 entries if two candidates fall in the
    same quadrant (a degenerate, non-rectangular arrangement)."""
    cx = sum(c.center[0] for c in chosen) / len(chosen)
    cy = sum(c.center[1] for c in chosen) / len(chosen)
    matched: dict[str, _Candidate] = {}
    for c in chosen:
        px_, py_ = c.center
        role = ("top" if py_ < cy else "bottom") + ("_left" if px_ < cx else "_right")
        matched[role] = c
    return matched


def _rectangularity_error(quad: dict[str, _Candidate]) -> float:
    """0 for a perfect rectangle; grows with any asymmetry between the two
    diagonals or between each pair of opposite sides. Scale-invariant (all
    terms are ratios), so it never depends on the fiducials' absolute size
    or spacing - only on how rectangular their arrangement is."""
    tl, tr = quad["top_left"].center, quad["top_right"].center
    bl, br = quad["bottom_left"].center, quad["bottom_right"].center

    def dist(a: tuple[float, float], b: tuple[float, float]) -> float:
        return math.hypot(a[0] - b[0], a[1] - b[1])

    diag1, diag2 = dist(tl, br), dist(tr, bl)
    top, bottom = dist(tl, tr), dist(bl, br)
    left, right = dist(tl, bl), dist(tr, br)
    shortest = min(diag1, diag2, top, bottom, left, right)
    if shortest < 1.0:
        return math.inf  # degenerate: two candidates essentially coincide
    return (
        abs(diag1 - diag2) / max(diag1, diag2)
        + abs(top - bottom) / max(top, bottom)
        + abs(left - right) / max(left, right)
    )


def _select_extreme_candidates(candidates: list[_Candidate]) -> list[_Candidate] | None:
    """Search every 4-candidate subset for the one whose quadrilateral is
    most rectangular with mutually consistent square sizes. Scored per
    subset in isolation - unlike a single global hull, one stray dark
    object anywhere in the photo can only cost its own candidate slot in
    subsets that include it; it can never distort the subset made of the
    4 true fiducials."""
    if len(candidates) < 4 or len(candidates) > _MAX_CANDIDATES_FOR_SEARCH:
        return None

    best: list[_Candidate] | None = None
    best_error = _MAX_RECTANGULARITY_ERROR
    for combo in itertools.combinations(candidates, 4):
        areas = [c.area for c in combo]
        if max(areas) > _MAX_AREA_RATIO * min(areas):
            continue
        quad = _assign_roles(list(combo))
        if len(quad) != 4:
            continue
        error = _rectangularity_error(quad)
        if error < best_error:
            best_error = error
            best = list(combo)
    return best


def _match_fiducials(
    candidates: list[_Candidate], marks_by_role: dict[str, AlignmentMark]
) -> dict[str, _Candidate]:
    chosen = _select_extreme_candidates(candidates)
    if chosen is None:
        return {}
    matched = _assign_roles(chosen)
    if set(matched) != set(marks_by_role):
        return {}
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
    matched = _match_fiducials(candidates, marks_by_role)
    missing = required_roles - set(matched)
    if missing:
        return (
            AlignmentResult(
                strategy="corner_fiducials",
                residual=_UNRECOVERABLE_RESIDUAL,
                accepted=False,
                reason=(
                    f"could not find a corner fiducial for: {sorted(missing)} "
                    f"(found {len(candidates)} square candidates total)"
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
