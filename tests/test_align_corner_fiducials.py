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


def test_match_fiducials_prefers_expected_position_over_a_bigger_interior_blob() -> None:
    template = _template_with_corners_at()
    img = _blank()
    # the true (small) top-left fiducial, right where the template expects it
    cv2.rectangle(img, (12, 12), (28, 28), 255, -1)
    # a bigger, similarly-square, similarly-dark blob deep in the page interior
    # (stands in for a pen-filled bubble) - must NOT be picked for top_left
    cv2.rectangle(img, (180, 180), (220, 220), 255, -1)
    # the other three real corners
    cv2.rectangle(img, (372, 12), (388, 28), 255, -1)
    cv2.rectangle(img, (12, 372), (28, 388), 255, -1)
    cv2.rectangle(img, (372, 372), (388, 388), 255, -1)

    candidates = _find_square_candidates(img)
    marks_by_role = {m.role: m for m in template.alignment.marks}
    matched = _match_fiducials(candidates, marks_by_role, template, img.shape[:2])

    assert set(matched) == {"top_left", "top_right", "bottom_left", "bottom_right"}
    assert matched["top_left"].center == pytest.approx((20, 20), abs=1)


def test_match_fiducials_expands_search_when_nothing_is_close() -> None:
    template = _template_with_corners_at()
    img = _blank()
    # top_left fiducial shifted well outside the tightest search margin,
    # simulating a rotated/skewed photo - should still be found by
    # progressively widening the search radius.
    cv2.rectangle(img, (60, 60), (76, 76), 255, -1)
    cv2.rectangle(img, (372, 12), (388, 28), 255, -1)
    cv2.rectangle(img, (12, 372), (28, 388), 255, -1)
    cv2.rectangle(img, (372, 372), (388, 388), 255, -1)

    candidates = _find_square_candidates(img)
    marks_by_role = {m.role: m for m in template.alignment.marks}
    matched = _match_fiducials(candidates, marks_by_role, template, img.shape[:2])

    assert "top_left" in matched
    assert matched["top_left"].center == pytest.approx((68, 68), abs=1)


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
