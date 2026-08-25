from __future__ import annotations

import json
from pathlib import Path

import pytest

from omr.templates.loader import TemplateLoadError, discover_templates, load_template_file


def _write(path: Path, data: dict) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_load_valid_template_file(tmp_path: Path, minimal_template_dict) -> None:
    path = _write(tmp_path / "sheet.json", minimal_template_dict)
    template = load_template_file(path)
    assert template.template_id == "test_sheet_v1"


def test_load_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(TemplateLoadError, match="could not read file"):
        load_template_file(tmp_path / "does_not_exist.json")


def test_load_invalid_json_raises(tmp_path: Path) -> None:
    path = tmp_path / "broken.json"
    path.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(TemplateLoadError, match="invalid JSON"):
        load_template_file(path)


def test_load_non_object_json_raises(tmp_path: Path) -> None:
    path = tmp_path / "list.json"
    path.write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(TemplateLoadError, match="must be a JSON object"):
        load_template_file(path)


def test_load_unsupported_version_raises(tmp_path: Path, minimal_template_dict) -> None:
    minimal_template_dict["version"] = "99.0"
    path = _write(tmp_path / "future.json", minimal_template_dict)
    with pytest.raises(TemplateLoadError, match="not supported"):
        load_template_file(path)


def test_load_schema_invalid_raises(tmp_path: Path, minimal_template_dict) -> None:
    del minimal_template_dict["page"]
    path = _write(tmp_path / "bad_schema.json", minimal_template_dict)
    with pytest.raises(TemplateLoadError, match="schema validation failed"):
        load_template_file(path)


def test_discover_templates_loads_all_valid_files(tmp_path: Path, minimal_template_dict) -> None:
    a = dict(minimal_template_dict)
    a["template_id"] = "sheet_a"
    b = dict(minimal_template_dict)
    b["template_id"] = "sheet_b"
    _write(tmp_path / "a.json", a)
    _write(tmp_path / "b.json", b)

    templates = discover_templates(tmp_path)
    assert set(templates) == {"sheet_a", "sheet_b"}


def test_discover_templates_missing_directory_raises(tmp_path: Path) -> None:
    with pytest.raises(TemplateLoadError, match="not found"):
        discover_templates(tmp_path / "nope")


def test_discover_templates_aggregates_all_errors(tmp_path: Path, minimal_template_dict) -> None:
    good = dict(minimal_template_dict)
    good["template_id"] = "good_sheet"
    _write(tmp_path / "good.json", good)

    broken = dict(minimal_template_dict)
    broken["template_id"] = "broken_sheet"
    del broken["page"]
    _write(tmp_path / "broken.json", broken)

    (tmp_path / "not_json.json").write_text("{{{", encoding="utf-8")

    with pytest.raises(TemplateLoadError) as excinfo:
        discover_templates(tmp_path)

    message = str(excinfo.value)
    assert "broken.json" in message
    assert "not_json.json" in message
    # a single bad file must not silently exclude the good ones from the error report scope
    assert "Failed to load 2 template(s)" in message


def test_discover_templates_duplicate_template_id_raises(
    tmp_path: Path, minimal_template_dict
) -> None:
    _write(tmp_path / "a.json", minimal_template_dict)
    _write(tmp_path / "b.json", minimal_template_dict)

    with pytest.raises(TemplateLoadError, match="duplicate template_id"):
        discover_templates(tmp_path)
