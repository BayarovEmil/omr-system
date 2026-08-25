"""Second, structurally different template - the required proof that the
engine isn't specialized to the first sheet. Exercises three things a
naive engine could get wrong without any new code: a non-contiguous
question list (1-22, 31-52, 61-82), an `answers`-type field that isn't
named "suallar" (dispatch must be on field.type, never on field name),
and multi-character single_choice values ("10", "11", "III", "IV")."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from conftest import _INK_COLOR_BGR, _PRINT_COLOR_BGR
from omr.engine import Engine
from omr.models import DecisionStatus, Template
from omr.templates.loader import load_template_file

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"


def _render_targeted_scan(template: Template, targets: dict[tuple[str, str], str]) -> np.ndarray:
    """Mark specific (field, group_key) pairs with a specific value - more
    precise than conftest's render_synthetic_scan, which marks a value
    across every group in a field."""
    canvas = np.full((template.page.height_px, template.page.width_px, 3), 255, dtype=np.uint8)
    for mark in template.alignment.marks:
        half_w, half_h = mark.w / 2, mark.h / 2
        cv2.rectangle(
            canvas,
            (int(mark.x - half_w), int(mark.y - half_h)),
            (int(mark.x + half_w), int(mark.y + half_h)),
            (0, 0, 0),
            -1,
        )
    for field_name, field in template.fields.items():
        for bubble in field.bubbles:
            cv2.circle(canvas, (int(bubble.x), int(bubble.y)), int(bubble.r), _PRINT_COLOR_BGR, -1)
            if targets.get((field_name, bubble.group_key)) == bubble.value:
                cv2.circle(
                    canvas,
                    (int(bubble.x), int(bubble.y)),
                    int(bubble.r * 0.85),
                    _INK_COLOR_BGR,
                    -1,
                )
    return canvas


def test_template_loads_with_expected_shape() -> None:
    template = load_template_file(TEMPLATES_DIR / "buraxilis_imtahani_90_v2.json")
    assert template.template_id == "buraxilis_imtahani_90_v2"
    assert len(template.fields) == 28
    assert sum(len(f.bubbles) for f in template.fields.values()) == 1882


def test_non_contiguous_questions_and_type_dispatch_and_multichar_choice(tmp_path: Path) -> None:
    template = load_template_file(TEMPLATES_DIR / "buraxilis_imtahani_90_v2.json")
    targets = {
        ("suallar", "1"): "C",
        ("suallar", "22"): "C",
        ("suallar", "31"): "C",
        ("suallar", "52"): "C",
        ("suallar", "61"): "C",
        ("suallar", "82"): "C",
        # question 7 deliberately left unmarked -> must decode BLANK, not KeyError
        ("uygunluq_27", "1"): "B",
        ("uygunluq_27", "2"): "D",
        ("uygunluq_27", "3"): "A",
        ("sinif", "0"): "10",
        ("qrup", "0"): "III",
    }
    scan = _render_targeted_scan(template, targets)
    scan_path = tmp_path / "scan.png"
    cv2.imwrite(str(scan_path), scan)

    engine = Engine.from_templates(TEMPLATES_DIR)
    result = engine.read(scan_path, "buraxilis_imtahani_90_v2")

    assert result.alignment.accepted, result.alignment.reason

    # non-contiguous question list: every boundary of every contiguous run
    suallar = result.fields["suallar"].value
    assert suallar["1"] == "C"
    assert suallar["22"] == "C"
    assert suallar["31"] == "C"
    assert suallar["52"] == "C"
    assert suallar["61"] == "C"
    assert suallar["82"] == "C"
    assert suallar["7"] is None  # left blank, must not crash or be invented
    assert set(suallar) == {
        str(q) for q in list(range(1, 23)) + list(range(31, 53)) + list(range(61, 83))
    }

    # answers-type field NOT named "suallar" - proves dispatch is on field.type
    uygunluq = result.fields["uygunluq_27"]
    assert uygunluq.value == {"1": "B", "2": "D", "3": "A"}
    assert uygunluq.status == DecisionStatus.OK

    # multi-character single_choice values
    assert result.fields["sinif"].value == "10"
    assert result.fields["sinif"].status == DecisionStatus.OK
    assert result.fields["qrup"].value == "III"
    assert result.fields["qrup"].status == DecisionStatus.OK
