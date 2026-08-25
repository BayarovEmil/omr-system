"""Sample stage: measure every bubble named in the template.

Dumb and uniform by design - this stage has no notion of "question" or
"correct answer". It just crops a patch at each declared bubble centre and
reports what it measured.
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy.typing as npt

from omr.models import Bubble, MarkMeasurement, Template

Image = npt.NDArray[Any]

_MARGIN = 1.2


def sample_bubble(gray: Image, binary: Image, bubble: Bubble) -> MarkMeasurement:
    half = max(int(round(bubble.r * _MARGIN)), 1)
    cx, cy = int(round(bubble.x)), int(round(bubble.y))
    h, w = binary.shape[:2]
    x0, x1 = max(cx - half, 0), min(cx + half, w)
    y0, y1 = max(cy - half, 0), min(cy + half, h)

    patch_binary = binary[y0:y1, x0:x1]
    patch_gray = gray[y0:y1, x0:x1]

    if patch_binary.size == 0:
        return MarkMeasurement(
            group_key=bubble.group_key,
            value=bubble.value,
            fill_ratio=0.0,
            mean_intensity=0.0,
            centroid_dx=0.0,
            centroid_dy=0.0,
        )

    fill_ratio = cv2.countNonZero(patch_binary) / patch_binary.size
    mean_intensity = 1.0 - float(patch_gray.mean()) / 255.0 if patch_gray.size else 0.0

    moments = cv2.moments(patch_binary, binaryImage=True)
    if moments["m00"] > 0:
        mx = moments["m10"] / moments["m00"]
        my = moments["m01"] / moments["m00"]
        centroid_dx = (mx - patch_binary.shape[1] / 2) / bubble.r
        centroid_dy = (my - patch_binary.shape[0] / 2) / bubble.r
    else:
        centroid_dx = 0.0
        centroid_dy = 0.0

    return MarkMeasurement(
        group_key=bubble.group_key,
        value=bubble.value,
        fill_ratio=min(max(fill_ratio, 0.0), 1.0),
        mean_intensity=min(max(mean_intensity, 0.0), 1.0),
        centroid_dx=centroid_dx,
        centroid_dy=centroid_dy,
    )


def sample_template(
    gray: Image, binary: Image, template: Template
) -> dict[str, list[MarkMeasurement]]:
    """Measure every bubble in every field, keyed by field name."""
    return {
        name: [sample_bubble(gray, binary, b) for b in field.bubbles]
        for name, field in template.fields.items()
    }
