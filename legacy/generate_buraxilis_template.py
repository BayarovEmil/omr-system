# -*- coding: utf-8 -*-
"""Generate templates/buraxilis_imtahani_90_v2.json from first principles.

The source data for this sheet was supplied as a large, procedurally
generated coordinate dump (same style as the original vsm/ttm sheet). Its
grid spacing is perfectly regular, so rather than hand-transcribing ~1882
bubble entries (real transcription-error risk), the geometry is
reconstructed from formulas derived by inspecting the given coordinates -
and then validated against a set of spot-check points pulled directly
from the source before being trusted.

Deliberately NOT reused here: the source's own "reference_scorer.py"
decision algorithm/thresholds, or its "flatfield" preprocessing step -
this engine's own calibration-based Decide layer (see
pipeline/decide/calibration.py) already solves the same "blank isn't
zero" problem, validated against real scans of a different sheet from
the same printing family. No reason to run two different fixes for one
problem.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DPI = 300
PT2PX = DPI / 72.0
PAGE_W_PT = 595.28
PAGE_H_PT = 841.89
BUBBLE_R_PX = 16.46

ALPHABET = list("ABCÇDEƏFGĞHXIİJKQLMNOÖPRSŞTUÜVYZ")
DIGITS = list("0123456789")

OUT_PATH = Path(__file__).parent.parent / "templates" / "buraxilis_imtahani_90_v2.json"


def px(x_pt: float, y_pt: float) -> tuple[float, float]:
    return round(x_pt * PT2PX, 2), round((PAGE_H_PT - y_pt) * PT2PX, 2)


def letter_grid_bubbles(x0: float, y0: float, col_pitch: float, row_pitch: float, cols: int) -> list[dict[str, Any]]:
    out = []
    for col in range(cols):
        x_pt = x0 + col * col_pitch
        for row, ch in enumerate(ALPHABET):
            y_pt = y0 - row * row_pitch
            x_px, y_px = px(x_pt, y_pt)
            out.append({"group_key": str(col), "value": ch, "x": x_px, "y": y_px, "r": BUBBLE_R_PX})
    return out


def digit_grid_bubbles(x0: float, y0: float, col_pitch: float, row_pitch: float, cols: int) -> list[dict[str, Any]]:
    out = []
    for col in range(cols):
        x_pt = x0 + col * col_pitch
        for row, d in enumerate(DIGITS):
            y_pt = y0 - row * row_pitch
            x_px, y_px = px(x_pt, y_pt)
            out.append({"group_key": str(col), "value": d, "x": x_px, "y": y_px, "r": BUBBLE_R_PX})
    return out


def single_choice_bubbles_row(x0: float, y_pt: float, col_pitch: float, options: list[str]) -> list[dict[str, Any]]:
    out = []
    for col, val in enumerate(options):
        x_pt = x0 + col * col_pitch
        x_px, y_px = px(x_pt, y_pt)
        out.append({"group_key": "0", "value": val, "x": x_px, "y": y_px, "r": BUBBLE_R_PX})
    return out


def single_choice_bubbles_col(x_pt: float, y0: float, row_pitch: float, options: list[tuple[str, str]]) -> list[dict[str, Any]]:
    out = []
    for row, (val, label) in enumerate(options):
        y_pt = y0 - row * row_pitch
        x_px, y_px = px(x_pt, y_pt)
        out.append({"group_key": "0", "value": val, "label": label, "x": x_px, "y": y_px, "r": BUBBLE_R_PX})
    return out


def spot_check(actual: tuple[float, float], expected: tuple[float, float], label: str) -> None:
    if abs(actual[0] - expected[0]) > 0.05 or abs(actual[1] - expected[1]) > 0.05:
        raise AssertionError(f"spot check failed for {label}: got {actual}, expected {expected}")


def main() -> None:
    fields: dict[str, dict[str, Any]] = {}

    # --- ad: letter_grid, 8 cols ---
    spot_check(px(25.9, 768.89), (107.92, 304.17), "ad col0 A")
    spot_check(px(108.5, 458.89), (452.08, 1595.83), "ad col7 Z")
    fields["ad"] = {
        "type": "letter_grid", "required": True, "options": ALPHABET,
        "extra": {"columns": 8, "writein_box_pt": [20, 779.89, 94.4, 12]},
        "bubbles": letter_grid_bubbles(25.9, 768.89, 11.8, 10.0, 8),
    }

    # --- soyad: letter_grid, 10 cols ---
    spot_check(px(240.5, 768.89), (1002.08, 304.17), "soyad col9 A")
    fields["soyad"] = {
        "type": "letter_grid", "required": True, "options": ALPHABET,
        "extra": {"columns": 10, "writein_box_pt": [128.4, 779.89, 118.0, 12]},
        "bubbles": letter_grid_bubbles(134.3, 768.89, 11.8, 10.0, 10),
    }

    # --- is_nomresi: digit_grid, 5 cols ---
    spot_check(px(73.1, 409.89), (304.58, 1800.0), "is_nomresi col4 0")
    fields["is_nomresi"] = {
        "type": "digit_grid", "required": True, "options": DIGITS,
        "extra": {"columns": 5, "writein_box_pt": [20, 420.89, 59.0, 12]},
        "bubbles": digit_grid_bubbles(25.9, 409.89, 11.8, 10.0, 5),
    }

    # --- elaqe_nomresi: digit_grid, 9 cols ---
    spot_check(px(192.3, 409.89), (801.25, 1800.0), "elaqe_nomresi col8 0")
    fields["elaqe_nomresi"] = {
        "type": "digit_grid", "required": True, "options": DIGITS,
        "extra": {"columns": 9, "writein_box_pt": [92.0, 420.89, 106.2, 12]},
        "bubbles": digit_grid_bubbles(97.9, 409.89, 11.8, 10.0, 9),
    }

    # --- mekteb: digit_grid, 4 cols ---
    spot_check(px(252.5, 409.89), (1052.08, 1800.0), "mekteb col3 0")
    fields["mekteb"] = {
        "type": "digit_grid", "required": True, "options": DIGITS,
        "extra": {"columns": 4, "writein_box_pt": [211.2, 420.89, 47.2, 12]},
        "bubbles": digit_grid_bubbles(217.1, 409.89, 11.8, 10.0, 4),
    }

    # --- sinif: single_choice, options 1..11 ---
    sinif_opts = [str(i) for i in range(1, 12)]
    spot_check(px(196.0, 278.89), (816.67, 2345.83), "sinif 11")
    fields["sinif"] = {
        "type": "single_choice", "required": True, "options": sinif_opts,
        "extra": {}, "bubbles": single_choice_bubbles_row(76.0, 278.89, 12.0, sinif_opts),
    }

    # --- variant: single_choice A-D ---
    fields["variant"] = {
        "type": "single_choice", "required": True, "options": ["A", "B", "C", "D"],
        "extra": {}, "bubbles": single_choice_bubbles_row(56.5, 249.89, 12.0, ["A", "B", "C", "D"]),
    }

    # --- qrup: single_choice I,II,III,IV ---
    spot_check(px(215.5, 241.89), (897.92, 2500.0), "qrup IV")
    fields["qrup"] = {
        "type": "single_choice", "required": True, "options": ["I", "II", "III", "IV"],
        "extra": {}, "bubbles": single_choice_bubbles_row(179.5, 241.89, 12.0, ["I", "II", "III", "IV"]),
    }

    # --- alt_qrup: single_choice 1-4 ---
    fields["alt_qrup"] = {
        "type": "single_choice", "required": True, "options": ["1", "2", "3", "4"],
        "extra": {}, "bubbles": single_choice_bubbles_row(56.5, 212.89, 12.0, ["1", "2", "3", "4"]),
    }

    # --- bolme: single_choice A,R ---
    fields["bolme"] = {
        "type": "single_choice", "required": True, "options": ["A", "R"],
        "extra": {}, "bubbles": single_choice_bubbles_row(191.5, 212.89, 12.0, ["A", "R"]),
    }

    # --- cins: single_choice K,Q ---
    fields["cins"] = {
        "type": "single_choice", "required": True, "options": ["K", "Q"],
        "extra": {}, "bubbles": single_choice_bubbles_row(68.5, 183.89, 12.0, ["K", "Q"]),
    }

    # --- xarici_dil: single_choice vertical, with labels ---
    spot_check(px(247.0, 146.39), (1029.17, 2897.92), "xarici_dil F")
    xd_options = [("İ", "İngilis"), ("R", "Rus"), ("A", "Alman"), ("F", "Fransız")]
    fields["xarici_dil"] = {
        "type": "single_choice", "required": True, "options": [o for o, _ in xd_options],
        "extra": {}, "bubbles": single_choice_bubbles_col(247.0, 183.89, 12.5, xd_options),
    }

    # --- numeric grid-in questions: sual_23/24/25/26, 53/54/55/56, 83/84/85/86 ---
    block_x0 = {0: 274.78, 1: 354.10, 2: 433.41, 3: 512.73}
    section_y0 = {1: 618.14, 2: 475.14, 3: 332.14}
    section_writebox_y = {1: 629.39, 2: 486.39, 3: 343.39}
    q_by_section_block = {
        (1, 0): 23, (1, 1): 24, (1, 2): 25, (1, 3): 26,
        (2, 0): 53, (2, 1): 54, (2, 2): 55, (2, 3): 56,
        (3, 0): 83, (3, 1): 84, (3, 2): 85, (3, 3): 86,
    }
    spot_check(px(332.54, 523.64), (1385.59, 1326.04), "sual_23 col5 9")
    spot_check(px(570.5, 237.64), (2377.08, 2517.71), "sual_86 col5 9")
    for (section, block), q in q_by_section_block.items():
        name = f"sual_{q}"
        x0 = block_x0[block]
        fields[name] = {
            "type": "digit_grid", "required": False, "options": DIGITS,
            "extra": {
                "columns": 6, "parent_question": q, "section": section,
                "writein_box_pt": [x0 - 5.78, section_writebox_y[section], 69.32, 12],
            },
            "bubbles": digit_grid_bubbles(x0, section_y0[section], 11.55, 10.5, 6),
        }

    # --- matching questions: uygunluq_27/57/87, 3 sub-answers A-E each ---
    matching = {27: (1, 203.64), 57: (2, 147.14), 87: (3, 90.64)}
    spot_check(px(497.0, 67.64), (2070.83, 3226.04), "uygunluq_87 q3 E")
    for parent_q, (section, y0) in matching.items():
        name = f"uygunluq_{parent_q}"
        bubbles = []
        for row, q in enumerate((1, 2, 3)):
            y_pt = y0 - row * 11.5
            for col, val in enumerate(["A", "B", "C", "D", "E"]):
                x_pt = 449.0 + col * 12.0
                x_px, y_px = px(x_pt, y_pt)
                bubbles.append({"group_key": str(q), "value": val, "x": x_px, "y": y_px, "r": BUBBLE_R_PX})
        fields[name] = {
            "type": "answers", "required": False, "options": ["A", "B", "C", "D", "E"],
            "extra": {"count": 3, "questions": [1, 2, 3], "parent_question": parent_q, "section": section},
            "bubbles": bubbles,
        }

    # --- suallar: MC, 4 column-blocks x 2 row-regions x 11 rows ---
    spot_check(px(286.0, 783.14), (1191.67, 244.79), "suallar q1 A")
    spot_check(px(413.0, 668.14), (1720.83, 723.96), "suallar q22 E")
    spot_check(px(449.0, 783.14), (1870.83, 244.79), "suallar q31 A")
    spot_check(px(576.0, 668.14), (2400.0, 723.96), "suallar q52 E")
    spot_check(px(286.0, 203.64), (1191.67, 2659.38), "suallar q61 A")
    spot_check(px(413.0, 88.64), (1720.83, 3138.54), "suallar q82 E")

    questions = list(range(1, 23)) + list(range(31, 53)) + list(range(61, 83))
    block_x0_suallar = [286.0, 365.0, 449.0, 528.0]
    region_y0 = [783.14, 203.64]
    bubbles = []
    # region 0 (upper) holds question-index 0..43 (blocks 0-3 x 11 rows = 44 -> q1-22,31-52)
    # region 1 (lower) holds question-index 44..65 (blocks 0-1 x 11 rows = 22 -> q61-82)
    for i, q in enumerate(questions):
        if i < 44:
            region, within_region = 0, i
        else:
            region, within_region = 1, i - 44
        block = within_region // 11
        row = within_region % 11
        x0 = block_x0_suallar[block]
        y0 = region_y0[region]
        y_pt = y0 - row * 11.5
        for col, val in enumerate(["A", "B", "C", "D", "E"]):
            x_pt = x0 + col * 12.0
            x_px, y_px = px(x_pt, y_pt)
            bubbles.append({"group_key": str(q), "value": val, "x": x_px, "y": y_px, "r": BUBBLE_R_PX})
    fields["suallar"] = {
        "type": "answers", "required": True, "options": ["A", "B", "C", "D", "E"],
        "extra": {"count": 66, "questions": questions},
        "bubbles": bubbles,
    }

    # --- assemble full template ---
    marks_pt = {
        "top_left": (16.0, 825.89), "top_right": (579.28, 825.89),
        "bottom_left": (16.0, 16.0), "bottom_right": (579.28, 16.0),
    }
    size_px = round(14 * PT2PX, 2)
    marks = []
    for role, (x_pt, y_pt) in marks_pt.items():
        x_px, y_px = px(x_pt, y_pt)
        marks.append({"role": role, "x": x_px, "y": y_px, "w": size_px, "h": size_px})

    template = {
        "template_id": "buraxilis_imtahani_90_v2",
        "name": "Buraxilis Imtahani",
        "version": "1.0",
        "description": (
            "Buraxilis Imtahani (graduation exam) OMR sheet, A4 portrait. "
            "Machine-read region only: 66 MC + 12 numeric grid-in + 3 matching "
            "(3 sub-answers each). Questions 28-30, 58-60, 88-90 are "
            "open-response, graded by teachers on a separate booklet that is "
            "never scanned - not represented in this template at all."
        ),
        "page": {"width_px": 2480, "height_px": 3508, "dpi": 300},
        "alignment": {
            "strategy": "corner_fiducials",
            # 6px was the source's own untuned default. Empirically, on a
            # different sheet from the same printing family, a real phone
            # photo needed ~40px to avoid false rejection while a clean scan
            # measured under 1px - 40px is used here for the same reason,
            # tighten it if this template is only ever fed flatbed scans.
            "tolerance": 40.0,
            "marks": marks,
        },
        "preprocess": [
            {"name": "channel_select", "params": {"channel": "green"}},
            {"name": "adaptive_threshold", "params": {}},
        ],
        "identify": {},
        "fields": fields,
    }

    for name, field in fields.items():
        if field["type"] != "single_choice":
            keys = sorted({b["group_key"] for b in field["bubbles"]}, key=int)
            field.setdefault("group_order", keys)
        else:
            field["group_order"] = None
        if field["type"] == "answers" and "questions" in field["extra"]:
            field["group_order"] = [str(q) for q in field["extra"]["questions"]]

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(template, ensure_ascii=False, indent=2), encoding="utf-8")
    total = sum(len(f["bubbles"]) for f in fields.values())
    print(f"wrote {OUT_PATH} with {total} bubbles across {len(fields)} fields")


if __name__ == "__main__":
    main()
