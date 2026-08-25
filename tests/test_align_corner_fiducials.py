from __future__ import annotations

import cv2
import numpy as np
import pytest

from omr.models import AlignmentMark, AlignmentSpec, PageSpec, Template
from omr.pipeline.align.corner_fiducials import (
    _find_square_candidates,
    _match_fiducials,
    align_corner_fiducials,
)


def _blank(size: int = 400) -> np.ndarray:
    return np.zeros((size, size), dtype=np.uint8)


def test_find_square_candidates_accepts_a_reasonable_square() -> None:
    img = _blank()
    cv2.rectangle(img, (20, 20), (40, 40), 255, -1)  # 20x20 square, plausible fiducial
    candidates = _find_square_candidates(img)
    assert len(candidates) == 1
    assert candidates[0].w == pytest.approx(20, abs=1)


def test_find_square_candidates_rejects_too_small_and_too_large() -> None:
    img = _blank()
    cv2.rectangle(img, (5, 5), (5, 5), 255, -1)  # a single pixel: far below area floor
    cv2.rectangle(img, (100, 100), (350, 350), 255, -1)  # covers >1% of image area
    candidates = _find_square_candidates(img)
    assert candidates == []


def test_find_square_candidates_rejects_non_square_aspect() -> None:
    img = _blank()
    cv2.rectangle(img, (20, 20), (80, 30), 255, -1)  # 60x10: aspect way off from 1
    candidates = _find_square_candidates(img)
    assert candidates == []


def _template_with_corners_at(size: int = 400, inset: float = 20.0) -> Template:
    marks = [
        AlignmentMark(role="top_left", x=inset, y=inset, w=20, h=20),
        AlignmentMark(role="top_right", x=size - inset, y=inset, w=20, h=20),
        AlignmentMark(role="bottom_left", x=inset, y=size - inset, w=20, h=20),
        AlignmentMark(role="bottom_right", x=size - inset, y=size - inset, w=20, h=20),
    ]
    return Template(
        template_id="corner_test",
        version="1.0",
        page=PageSpec(width_px=size, height_px=size, dpi=300),
        alignment=AlignmentSpec(strategy="corner_fiducials", marks=marks, tolerance=4.0),
        fields={
            "x": {
                "type": "single_choice",
                "bubbles": [{"group_key": "0", "value": "A", "x": 1, "y": 1, "r": 1}],
            }
        },
    )


def test_match_fiducials_prefers_extreme_corners_over_a_bigger_interior_blob() -> None:
    template = _template_with_corners_at()
    img = _blank()
    # the true (small) top-left fiducial, at the page's actual corner
    cv2.rectangle(img, (12, 12), (28, 28), 255, -1)
    # a bigger, similarly-square, similarly-dark blob deep in the page
    # interior (stands in for a pen-filled bubble) - it can never be one
    # of the hull's extreme corners no matter how big or dark it is
    cv2.rectangle(img, (180, 180), (220, 220), 255, -1)
    # the other three real corners
    cv2.rectangle(img, (372, 12), (388, 28), 255, -1)
    cv2.rectangle(img, (12, 372), (28, 388), 255, -1)
    cv2.rectangle(img, (372, 372), (388, 388), 255, -1)

    candidates = _find_square_candidates(img)
    marks_by_role = {m.role: m for m in template.alignment.marks}
    matched = _match_fiducials(candidates, marks_by_role)

    assert set(matched) == {"top_left", "top_right", "bottom_left", "bottom_right"}
    assert matched["top_left"].center == pytest.approx((20, 20), abs=1)


def test_match_fiducials_works_when_sheet_is_offset_within_a_larger_canvas() -> None:
    """The core scenario position-anchoring couldn't handle: the sheet
    doesn't fill the frame, and isn't centred in it either. Extremity-based
    selection doesn't care - it never assumes anything about the image's
    own dimensions or the sheet's position within it."""
    template = _template_with_corners_at(size=400, inset=20.0)
    canvas = np.zeros((900, 1600), dtype=np.uint8)  # much larger, oddly-shaped frame
    offset_x, offset_y = 700, 300
    for cx, cy in [(20, 20), (380, 20), (20, 380), (380, 380)]:
        x, y = offset_x + cx - 8, offset_y + cy - 8
        cv2.rectangle(canvas, (x, y), (x + 16, y + 16), 255, -1)
    # a stray dark blob elsewhere in the larger page (e.g. unrelated content)
    cv2.rectangle(canvas, (50, 50), (90, 90), 255, -1)

    candidates = _find_square_candidates(canvas)
    marks_by_role = {m.role: m for m in template.alignment.marks}
    matched = _match_fiducials(candidates, marks_by_role)

    assert set(matched) == {"top_left", "top_right", "bottom_left", "bottom_right"}
    assert matched["top_left"].center == pytest.approx((offset_x + 20, offset_y + 20), abs=1)
    assert matched["bottom_right"].center == pytest.approx(
        (offset_x + 380, offset_y + 380), abs=1
    )


def test_match_fiducials_rejects_inconsistently_sized_candidates() -> None:
    template = _template_with_corners_at()
    img = _blank()
    cv2.rectangle(img, (12, 12), (28, 28), 255, -1)  # 16x16, real size
    cv2.rectangle(img, (372, 12), (388, 28), 255, -1)
    cv2.rectangle(img, (12, 372), (28, 388), 255, -1)
    cv2.rectangle(img, (350, 350), (395, 395), 255, -1)  # 45x45: far bigger, likely not a fiducial

    candidates = _find_square_candidates(img)
    marks_by_role = {m.role: m for m in template.alignment.marks}
    matched = _match_fiducials(candidates, marks_by_role)

    assert matched == {}


def _template_missing_bottom_right() -> Template:
    marks = [
        AlignmentMark(role="top_left", x=20, y=20, w=20, h=20),
        AlignmentMark(role="top_right", x=380, y=20, w=20, h=20),
        AlignmentMark(role="bottom_left", x=20, y=380, w=20, h=20),
    ]
    return Template(
        template_id="incomplete",
        version="1.0",
        page=PageSpec(width_px=400, height_px=400, dpi=300),
        alignment=AlignmentSpec(strategy="corner_fiducials", marks=marks, tolerance=4.0),
        fields={
            "x": {
                "type": "single_choice",
                "bubbles": [{"group_key": "0", "value": "A", "x": 1, "y": 1, "r": 1}],
            }
        },
    )


def test_align_reports_missing_template_roles_without_raising() -> None:
    template = _template_missing_bottom_right()
    result, homography = align_corner_fiducials(_blank(), template)
    assert not result.accepted
    assert homography is None
    assert "bottom_right" in (result.reason or "")


def test_align_reports_undetected_fiducials_without_raising(minimal_template_dict) -> None:
    template = Template.model_validate(minimal_template_dict)
    result, homography = align_corner_fiducials(_blank(500), template)
    assert not result.accepted
    assert homography is None
    assert result.reason is not None
