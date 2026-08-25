"""Annotated debug overlay: the aligned scan with every sampled bubble
circled. The single most valuable debugging tool in an OMR system, per the
project brief - always available, never gated behind other stages working.

At this stage (before the Decide layer exists) bubbles are coloured on a
continuous blue-to-red scale by raw fill ratio, not by accept/reject
status; the export module will switch to green/red/yellow accept-status
colouring once Decide is wired in.
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy.typing as npt

from omr.models import AlignmentResult, MarkMeasurement, Template

Image = npt.NDArray[Any]

_FIDUCIAL_COLOR = (0, 0, 255)  # red, BGR
_TEXT_COLOR = (255, 255, 255)


def draw_debug_overlay(
    aligned_bgr: Image,
    template: Template,
    measurements: dict[str, list[MarkMeasurement]],
    alignment: AlignmentResult,
) -> Image:
    overlay = aligned_bgr.copy()
    if overlay.ndim == 2:
        overlay = cv2.cvtColor(overlay, cv2.COLOR_GRAY2BGR)

    for name, field in template.fields.items():
        for bubble, measurement in zip(field.bubbles, measurements.get(name, [])):
            fill = measurement.fill_ratio
            color = (int(255 * (1 - fill)), 0, int(255 * fill))  # blue -> red, BGR
            cv2.circle(
                overlay,
                (int(round(bubble.x)), int(round(bubble.y))),
                int(round(bubble.r)),
                color,
                1,
            )

    for mark in template.alignment.marks:
        half_w = (mark.w or 40.0) / 2
        half_h = (mark.h or 40.0) / 2
        top_left = (int(mark.x - half_w), int(mark.y - half_h))
        bottom_right = (int(mark.x + half_w), int(mark.y + half_h))
        cv2.rectangle(overlay, top_left, bottom_right, _FIDUCIAL_COLOR, 2)

    status_text = (
        f"{alignment.strategy}  residual={alignment.residual:.2f}px  "
        f"{'ACCEPTED' if alignment.accepted else 'REJECTED: ' + (alignment.reason or '')}"
    )
    banner_color = (0, 160, 0) if alignment.accepted else (0, 0, 200)
    cv2.rectangle(overlay, (0, 0), (overlay.shape[1], 28), banner_color, -1)
    cv2.putText(
        overlay, status_text, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, _TEXT_COLOR, 1, cv2.LINE_AA
    )
    return overlay


def encode_png(image: Image) -> bytes:
    ok, buf = cv2.imencode(".png", image)
    if not ok:
        raise RuntimeError("failed to encode debug overlay as PNG")
    return bytes(buf)
