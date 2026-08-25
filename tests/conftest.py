from __future__ import annotations

import copy
from typing import Any

import cv2
import numpy as np
import pytest

from omr.models import Template


def _minimal_template_dict() -> dict[str, Any]:
    return {
        "template_id": "test_sheet_v1",
        "version": "1.0",
        "description": "A minimal template for tests.",
        "page": {"width_px": 2480, "height_px": 3508, "dpi": 300},
        "alignment": {
            "strategy": "corner_fiducials",
            "tolerance": 4.0,
            "marks": [
                {"role": "top_left", "x": 68.75, "y": 68.75, "w": 54.17, "h": 54.17},
                {"role": "top_right", "x": 2411.56, "y": 68.75, "w": 54.17, "h": 54.17},
                {"role": "bottom_left", "x": 68.75, "y": 3439.12, "w": 54.17, "h": 54.17},
                {"role": "bottom_right", "x": 2411.56, "y": 3439.12, "w": 54.17, "h": 54.17},
            ],
        },
        "preprocess": [
            {"name": "channel_select", "params": {"channel": "red"}},
            {"name": "adaptive_threshold", "params": {}},
        ],
        "identify": {},
        "fields": {
            "variant": {
                "type": "single_choice",
                "options": ["A", "B", "C", "D"],
                "bubbles": [
                    {"group_key": "variant", "value": "A", "x": 456.46, "y": 1709.58, "r": 16.46},
                    {"group_key": "variant", "value": "B", "x": 511.04, "y": 1709.58, "r": 16.46},
                    {"group_key": "variant", "value": "C", "x": 565.62, "y": 1709.58, "r": 16.46},
                    {"group_key": "variant", "value": "D", "x": 620.21, "y": 1709.58, "r": 16.46},
                ],
            },
            "suallar": {
                "type": "answers",
                "options": ["A", "B", "C", "D", "E"],
                "extra": {"count": 2, "per_block": 2},
                "bubbles": [
                    {"group_key": "1", "value": "A", "x": 140.73, "y": 2309.58, "r": 16.46},
                    {"group_key": "1", "value": "B", "x": 140.73, "y": 2355.42, "r": 16.46},
                    {"group_key": "2", "value": "A", "x": 197.18, "y": 2309.58, "r": 16.46},
                    {"group_key": "2", "value": "B", "x": 197.18, "y": 2355.42, "r": 16.46},
                ],
            },
        },
    }


@pytest.fixture
def minimal_template_dict() -> dict[str, Any]:
    return copy.deepcopy(_minimal_template_dict())


# A bright "drop-out" print colour, not paper white - every bubble is
# printed as a SOLID disc of this colour (see generate_omr_sheet.py's
# circle(..., fill=1)), whether marked or not.
_PRINT_COLOR_BGR = (200, 180, 60)
_INK_COLOR_BGR = (35, 30, 25)


def render_synthetic_scan(template: Template, filled: dict[str, set[str]]) -> np.ndarray:
    """A "scan" with black corner fiducials, every bubble printed as a
    solid drop-out-colour disc, and a dark ink mark drawn on top of every
    (field, value) pair listed in ``filled``.

    Printing *every* bubble as a filled disc - not leaving unmarked ones
    as bare white paper - is deliberate: a synthetic scan that skips this
    can't catch the class of bug where the print colour itself, not just
    ink, reads as "filled" under a badly-chosen scoring channel/threshold
    (this happened for real: red channel + fixed threshold read ~98% of
    a real blank sheet's bubbles as filled).
    """
    canvas = np.full((template.page.height_px, template.page.width_px, 3), 255, dtype=np.uint8)

    for mark in template.alignment.marks:
        half_w, half_h = (mark.w or 40) / 2, (mark.h or 40) / 2
        top_left = (int(mark.x - half_w), int(mark.y - half_h))
        bottom_right = (int(mark.x + half_w), int(mark.y + half_h))
        cv2.rectangle(canvas, top_left, bottom_right, (0, 0, 0), -1)

    for field in template.fields.values():
        for bubble in field.bubbles:
            cv2.circle(
                canvas, (int(bubble.x), int(bubble.y)), int(bubble.r), _PRINT_COLOR_BGR, -1
            )

    for field_name, values in filled.items():
        field = template.fields[field_name]
        for bubble in field.bubbles:
            if bubble.value in values:
                cv2.circle(
                    canvas,
                    (int(bubble.x), int(bubble.y)),
                    int(bubble.r * 0.85),
                    _INK_COLOR_BGR,
                    -1,
                )
    return canvas
