from __future__ import annotations

import numpy as np

from omr.export.annotate import draw_debug_overlay, encode_png
from omr.models import AlignmentResult, Template


def test_draw_debug_overlay_accepts_grayscale_input(minimal_template_dict) -> None:
    template = Template.model_validate(minimal_template_dict)
    gray = np.zeros((template.page.height_px, template.page.width_px), dtype=np.uint8)
    alignment = AlignmentResult(strategy="corner_fiducials", residual=1.0, accepted=True)

    overlay = draw_debug_overlay(gray, template, {}, alignment)
    assert overlay.ndim == 3
    assert overlay.shape[2] == 3


def test_draw_debug_overlay_shows_rejection_banner(minimal_template_dict) -> None:
    template = Template.model_validate(minimal_template_dict)
    color = np.full((template.page.height_px, template.page.width_px, 3), 255, dtype=np.uint8)
    alignment = AlignmentResult(
        strategy="corner_fiducials", residual=99.0, accepted=False, reason="too skewed"
    )

    overlay = draw_debug_overlay(color, template, {}, alignment)
    # the rejection banner is painted red (BGR) across the top strip
    assert tuple(overlay[5, 5]) == (0, 0, 200)


def test_encode_png_round_trips() -> None:
    img = np.zeros((10, 10, 3), dtype=np.uint8)
    png_bytes = encode_png(img)
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
