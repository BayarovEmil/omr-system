from __future__ import annotations

import os
import tempfile
from pathlib import Path

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"
os.environ["OMR_TEMPLATES_DIR"] = str(TEMPLATES_DIR)
os.environ["OMR_LOG_DIR"] = tempfile.mkdtemp(prefix="omr_test_logs_")

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from conftest import render_synthetic_scan  # noqa: E402
from omr.api import app  # noqa: E402
from omr.templates.loader import load_template_file  # noqa: E402

client = TestClient(app)


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_list_templates_includes_asagi_sinifler_90() -> None:
    response = client.get("/templates")
    assert response.status_code == 200
    ids = {t["template_id"] for t in response.json()}
    assert "asagi_sinifler_90_v1" in ids


def test_index_page_lists_templates() -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "asagi_sinifler_90_v1" in response.text


def test_print_template_returns_a_downloadable_png() -> None:
    response = client.get("/templates/asagi_sinifler_90_v1/print")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert "attachment" in response.headers["content-disposition"]
    assert response.content.startswith(b"\x89PNG\r\n\x1a\n")


def test_print_unknown_template_returns_404() -> None:
    response = client.get("/templates/does_not_exist/print")
    assert response.status_code == 404


def test_debug_unknown_template_returns_404(tmp_path: Path) -> None:
    scan_path = tmp_path / "blank.png"
    cv2.imwrite(str(scan_path), np.full((100, 100, 3), 255, dtype=np.uint8))

    with scan_path.open("rb") as f:
        response = client.post(
            "/debug",
            data={"template_id": "does_not_exist"},
            files={"file": ("blank.png", f, "image/png")},
        )
    assert response.status_code == 404
    assert "Unknown template" in response.json()["detail"]


def test_debug_unreadable_image_returns_422() -> None:
    response = client.post(
        "/debug",
        data={"template_id": "asagi_sinifler_90_v1"},
        files={"file": ("not_an_image.png", b"this is not a png file", "image/png")},
    )
    assert response.status_code == 422
    assert "Could not read image" in response.json()["detail"]


def test_debug_returns_annotated_png_for_a_valid_scan(tmp_path: Path) -> None:
    template = load_template_file(TEMPLATES_DIR / "asagi_sinifler_90_v1.json")
    scan = render_synthetic_scan(template, {"variant": {"A"}})
    scan_path = tmp_path / "scan.png"
    cv2.imwrite(str(scan_path), scan)

    with scan_path.open("rb") as f:
        response = client.post(
            "/debug",
            data={"template_id": "asagi_sinifler_90_v1"},
            files={"file": ("scan.png", f, "image/png")},
        )
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-alignment-accepted"] == "True"
    assert response.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_read_returns_decoded_values_as_json(tmp_path: Path) -> None:
    template = load_template_file(TEMPLATES_DIR / "asagi_sinifler_90_v1.json")
    scan = render_synthetic_scan(template, {"variant": {"C"}, "sinif": {"4"}})
    scan_path = tmp_path / "scan.png"
    cv2.imwrite(str(scan_path), scan)

    with scan_path.open("rb") as f:
        response = client.post(
            "/read",
            data={"template_id": "asagi_sinifler_90_v1"},
            files={"file": ("scan.png", f, "image/png")},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["template_id"] == "asagi_sinifler_90_v1"
    assert body["source_filename"] == "scan.png"
    assert body["alignment"]["accepted"] is True
    assert body["fields"]["variant"]["value"] == "C"
    assert body["fields"]["variant"]["status"] == "OK"
    assert body["fields"]["sinif"]["value"] == "4"
    # a required field nobody filled in this synthetic scan
    assert body["fields"]["ad"]["status"] == "BLANK"
    assert body["overall_status"] == "BLANK"


def test_read_unknown_template_returns_404(tmp_path: Path) -> None:
    scan_path = tmp_path / "blank.png"
    cv2.imwrite(str(scan_path), np.full((100, 100, 3), 255, dtype=np.uint8))

    with scan_path.open("rb") as f:
        response = client.post(
            "/read",
            data={"template_id": "does_not_exist"},
            files={"file": ("blank.png", f, "image/png")},
        )
    assert response.status_code == 404


def test_extractions_are_logged(tmp_path: Path) -> None:
    log_path = Path(os.environ["OMR_LOG_DIR"]) / "omr.log"
    template = load_template_file(TEMPLATES_DIR / "asagi_sinifler_90_v1.json")
    scan = render_synthetic_scan(template, {"variant": {"D"}})
    scan_path = tmp_path / "scan.png"
    cv2.imwrite(str(scan_path), scan)

    with scan_path.open("rb") as f:
        client.post(
            "/read",
            data={"template_id": "asagi_sinifler_90_v1"},
            files={"file": ("scan.png", f, "image/png")},
        )

    assert log_path.exists()
    log_text = log_path.read_text(encoding="utf-8")
    assert "asagi_sinifler_90_v1" in log_text
    assert '"variant": {"value": "D"' in log_text
