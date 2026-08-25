"""End-to-end smoke test: synthetic scan -> Preprocess -> Align -> Sample ->
Annotate, using the real asagi_sinifler_90_v1 template. Proves the pipeline wiring
works before anything (CLI, API) is built on top of it."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from conftest import render_synthetic_scan
from omr.engine import Engine
from omr.export.annotate import encode_png
from omr.models import DecisionStatus, Template
from omr.templates.loader import load_template_file

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"
ASAGI_SINIFLER_90_PATH = TEMPLATES_DIR / "asagi_sinifler_90_v1.json"


@pytest.fixture(scope="module")
def asagi_sinifler_90() -> Template:
    return load_template_file(ASAGI_SINIFLER_90_PATH)


def test_full_pipeline_on_synthetic_scan(tmp_path: Path, asagi_sinifler_90: Template) -> None:
    scan = render_synthetic_scan(asagi_sinifler_90, {"variant": {"B"}})
    scan_path = tmp_path / "scan.png"
    cv2.imwrite(str(scan_path), scan)

    engine = Engine.from_templates(TEMPLATES_DIR)
    result = engine.debug(scan_path, "asagi_sinifler_90_v1")

    assert result.alignment.accepted, result.alignment.reason
    assert result.alignment.residual < asagi_sinifler_90.alignment.tolerance
    assert set(result.measurements) == set(asagi_sinifler_90.fields)

    assert result.overlay_bgr.shape[:2] == (asagi_sinifler_90.page.height_px, asagi_sinifler_90.page.width_px)
    png_bytes = encode_png(result.overlay_bgr)
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"

    # fill_ratio (from a per-pixel local threshold) is not the decision
    # signal - on a sheet whose bubbles are printed as solid discs, it
    # can't tell "printed, no ink" from "printed, with ink" by itself.
    # Decide (via calibrated mean_intensity) is what actually has to get
    # this right, so verify the decoded value, not the raw measurement.
    decoded = engine.read(scan_path, "asagi_sinifler_90_v1")
    assert decoded.fields["variant"].value == "B"
    assert decoded.fields["variant"].status == DecisionStatus.OK


def test_unknown_template_id_raises(tmp_path: Path) -> None:
    from omr.engine import EngineError

    engine = Engine.from_templates(TEMPLATES_DIR)
    scan_path = tmp_path / "blank.png"
    cv2.imwrite(str(scan_path), np.full((100, 100, 3), 255, dtype=np.uint8))
    with pytest.raises(EngineError, match="Unknown template"):
        engine.debug(scan_path, "does_not_exist")


def test_missing_fiducials_is_reported_not_raised(tmp_path: Path, asagi_sinifler_90: Template) -> None:
    blank = np.full((asagi_sinifler_90.page.height_px, asagi_sinifler_90.page.width_px, 3), 255, dtype=np.uint8)
    scan_path = tmp_path / "blank_no_fiducials.png"
    cv2.imwrite(str(scan_path), blank)

    engine = Engine.from_templates(TEMPLATES_DIR)
    result = engine.debug(scan_path, "asagi_sinifler_90_v1")

    assert not result.alignment.accepted
    assert result.alignment.reason is not None
    assert result.measurements == {}
