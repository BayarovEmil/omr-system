"""One-off converter: legacy/omr_template.json -> templates/asagi_sinifler_90_v1.json

This is a stopgap so we have a real, schema-valid template to test the
pipeline against today. Stage 5 (the authoring module) will replace this
with a `configs/asagi_sinifler_90.py` that emits the PDF and this template
together so they can never drift - at which point this script goes away.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

LEGACY_PATH = Path(__file__).parent / "omr_template.json"
OUT_PATH = Path(__file__).parent.parent / "templates" / "asagi_sinifler_90_v1.json"

MANDATORY_FIELDS = {
    "ad", "soyad", "ata_adi", "is_nomresi", "mekteb", "bolme", "xarici_dil",
    "variant", "sinif",
}


def group_key_of(bubble: dict[str, Any]) -> str:
    if "question" in bubble:
        return str(bubble["question"])
    return str(bubble["col"])


def convert_field(name: str, legacy_field: dict[str, Any], radius_px: float) -> dict[str, Any]:
    bubbles = []
    for b in legacy_field["bubbles"]:
        entry: dict[str, Any] = {
            "group_key": group_key_of(b),
            "value": b["value"],
            "x": b["px"][0],
            "y": b["px"][1],
            "r": radius_px,
        }
        if "label" in b:
            entry["label"] = b["label"]
        bubbles.append(entry)

    group_keys = sorted({b["group_key"] for b in bubbles}, key=int)
    ftype = legacy_field["type"]

    extra: dict[str, Any] = {"columns": legacy_field.get("columns")}
    for key in ("writein_box_pt", "count", "per_block"):
        if key in legacy_field:
            extra[key] = legacy_field[key]

    return {
        "type": ftype,
        "required": name in MANDATORY_FIELDS,
        "group_by": "question" if ftype == "answers" else ("column" if ftype != "single_choice" else None),
        "group_order": group_keys if ftype != "single_choice" else None,
        "options": legacy_field["options"],
        "bubbles": bubbles,
        "extra": extra,
    }


def main() -> None:
    legacy = json.loads(LEGACY_PATH.read_text(encoding="utf-8"))
    radius_px = legacy["bubble_radius_px"]
    dpi = legacy["page"]["dpi"]
    pt2px = dpi / 72.0

    marks = []
    for m in legacy["registration_marks"]:
        size_px = round(m["size_pt"] * pt2px, 2)
        marks.append(
            {
                "role": m["name"],
                "x": m["center_px"][0],
                "y": m["center_px"][1],
                "w": size_px,
                "h": size_px,
            }
        )

    width_px = legacy["page"]["width_px"]
    height_px = legacy["page"]["height_px"]

    template = {
        "template_id": "asagi_sinifler_90_v1",
        "name": "Asagi Sinifler",
        "version": "1.0",
        "description": "Asagi Sinifler 90-question exam answer sheet, A4, A-E options (form ASAGI-SINIFLER-90-A4-v1).",
        "page": {"width_px": width_px, "height_px": height_px, "dpi": dpi},
        "alignment": {
            "strategy": "corner_fiducials",
            # Calibrated against a real handheld-phone photo (not a flatbed
            # scan): after fixing the fiducial matcher, a genuinely
            # well-aligned photo still lands around ~28px of residual from
            # blur/sub-pixel corner noise. 40px leaves headroom above that
            # while still catching a truly bad alignment.
            "tolerance": 40.0,
            "marks": marks,
        },
        "preprocess": [
            # Bubbles are printed as a SOLID cyan-filled disc (see
            # generate_omr_sheet.py: circle(..., fill=1)), not an outline -
            # so whichever channel makes that fill "vanish" against white
            # paper matters far more than which channel makes pen ink dark.
            # Measured directly on a real scan: the red channel puts cyan
            # print and pen ink at nearly the same darkness (no usable
            # separation - median bubble fill ends up ~0.68 on a *blank*
            # sheet). Green gives a clean, wide, genuinely bimodal split
            # between blank (~1725 bubbles) and marked (~131 bubbles).
            {"name": "channel_select", "params": {"channel": "green"}},
            {"name": "adaptive_threshold", "params": {}},
        ],
        "identify": {
            "fiducial_signature": {
                "corner_count": 4,
                "page_aspect_ratio": round(width_px / height_px, 6),
                "aspect_ratio_tolerance": 0.02,
            }
        },
        "fields": {
            name: convert_field(name, field, radius_px)
            for name, field in legacy["fields"].items()
        },
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(
        json.dumps(template, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    total = sum(len(f["bubbles"]) for f in template["fields"].values())
    print(f"wrote {OUT_PATH} with {total} bubbles across {len(template['fields'])} fields")


if __name__ == "__main__":
    main()
