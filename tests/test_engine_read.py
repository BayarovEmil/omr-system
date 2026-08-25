from __future__ import annotations

from pathlib import Path

import cv2

from conftest import render_synthetic_scan
from omr.engine import Engine
from omr.models import DecisionStatus, Template
from omr.templates.loader import load_template_file

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"


def test_read_decodes_marked_values_on_real_template(tmp_path: Path) -> None:
    template: Template = load_template_file(TEMPLATES_DIR / "asagi_sinifler_90_v1.json")
    scan = render_synthetic_scan(template, {"variant": {"C"}, "sinif": {"5"}, "suallar": {"B"}})
    scan_path = tmp_path / "scan.png"
    cv2.imwrite(str(scan_path), scan)

    engine = Engine.from_templates(TEMPLATES_DIR)
    result = engine.read(scan_path, "asagi_sinifler_90_v1")

    assert result.template_id == "asagi_sinifler_90_v1"
    assert result.alignment.accepted
    assert result.fields["variant"].value == "C"
    assert result.fields["variant"].status == DecisionStatus.OK
    assert result.fields["sinif"].value == "5"
    assert result.fields["suallar"].value["1"] == "B"
    assert result.fields["suallar"].value["90"] == "B"
    # required "ad" field was never filled in this scan -> genuinely blank
    assert result.fields["ad"].status == DecisionStatus.BLANK
    assert result.overall_status == DecisionStatus.BLANK


def test_read_normal_sheet_has_no_marked_fraction_warning(tmp_path: Path) -> None:
    template: Template = load_template_file(TEMPLATES_DIR / "asagi_sinifler_90_v1.json")
    scan = render_synthetic_scan(template, {"variant": {"B"}, "sinif": {"3"}})
    scan_path = tmp_path / "scan.png"
    cv2.imwrite(str(scan_path), scan)

    engine = Engine.from_templates(TEMPLATES_DIR)
    result = engine.read(scan_path, "asagi_sinifler_90_v1")
    assert result.warnings == []


def test_read_warns_when_marked_fraction_is_implausibly_high(tmp_path: Path) -> None:
    template: Template = load_template_file(TEMPLATES_DIR / "asagi_sinifler_90_v1.json")
    # mark roughly half of every field's options, everywhere - nothing
    # like a real sheet, and calibration should say so via a warning
    # rather than silently returning a pile of MULTIPLE/OK guesses.
    filled = {
        name: set(list(field.options)[: max(1, len(field.options) // 2)])
        for name, field in template.fields.items()
        if field.options
    }
    scan = render_synthetic_scan(template, filled)
    scan_path = tmp_path / "overmarked.png"
    cv2.imwrite(str(scan_path), scan)

    engine = Engine.from_templates(TEMPLATES_DIR)
    result = engine.read(scan_path, "asagi_sinifler_90_v1")
    assert result.alignment.accepted
    assert any("marked" in w.lower() for w in result.warnings)


def test_read_rejected_alignment_returns_blank_fields_with_warning(tmp_path: Path) -> None:
    template: Template = load_template_file(TEMPLATES_DIR / "asagi_sinifler_90_v1.json")
    import numpy as np

    blank = np.full((template.page.height_px, template.page.width_px, 3), 255, dtype=np.uint8)
    scan_path = tmp_path / "blank.png"
    cv2.imwrite(str(scan_path), blank)

    engine = Engine.from_templates(TEMPLATES_DIR)
    result = engine.read(scan_path, "asagi_sinifler_90_v1")

    assert not result.alignment.accepted
    assert result.overall_status == DecisionStatus.BLANK
    assert all(f.status == DecisionStatus.BLANK for f in result.fields.values())
    assert result.warnings
