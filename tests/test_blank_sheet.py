from __future__ import annotations

from omr.export.blank_sheet import render_blank_sheet_png
from omr.models import Template

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def test_render_blank_sheet_png_produces_a_valid_png(minimal_template_dict) -> None:
    template = Template.model_validate(minimal_template_dict)
    png_bytes = render_blank_sheet_png(template)

    assert png_bytes.startswith(_PNG_MAGIC)
    assert len(png_bytes) > 500


def test_render_blank_sheet_png_works_for_any_page_size(minimal_template_dict) -> None:
    minimal_template_dict["page"] = {"width_px": 1000, "height_px": 1500, "dpi": 150}
    template = Template.model_validate(minimal_template_dict)
    png_bytes = render_blank_sheet_png(template)

    assert png_bytes.startswith(_PNG_MAGIC)


def test_render_blank_sheet_png_falls_back_to_template_id_without_a_name(
    minimal_template_dict,
) -> None:
    assert "name" not in minimal_template_dict
    template = Template.model_validate(minimal_template_dict)
    assert template.name == ""
    # doesn't raise even with no display name set
    png_bytes = render_blank_sheet_png(template)
    assert png_bytes.startswith(_PNG_MAGIC)
