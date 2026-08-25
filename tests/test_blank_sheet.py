from __future__ import annotations

from omr.export.blank_sheet import render_blank_sheet_pdf
from omr.models import Template


def test_render_blank_sheet_pdf_produces_a_valid_pdf(minimal_template_dict) -> None:
    template = Template.model_validate(minimal_template_dict)
    pdf_bytes = render_blank_sheet_pdf(template)

    assert pdf_bytes.startswith(b"%PDF-")
    assert pdf_bytes.rstrip().endswith(b"%%EOF")
    assert len(pdf_bytes) > 500


def test_render_blank_sheet_pdf_works_for_any_page_size(minimal_template_dict) -> None:
    minimal_template_dict["page"] = {"width_px": 1000, "height_px": 1500, "dpi": 150}
    template = Template.model_validate(minimal_template_dict)
    pdf_bytes = render_blank_sheet_pdf(template)

    assert pdf_bytes.startswith(b"%PDF-")


def test_render_blank_sheet_pdf_falls_back_to_template_id_without_a_name(
    minimal_template_dict,
) -> None:
    assert "name" not in minimal_template_dict
    template = Template.model_validate(minimal_template_dict)
    assert template.name == ""
    # doesn't raise even with no display name set
    pdf_bytes = render_blank_sheet_pdf(template)
    assert pdf_bytes.startswith(b"%PDF-")
