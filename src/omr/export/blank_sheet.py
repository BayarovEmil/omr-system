"""Blank answer-card export: render any template's canonical layout as a
printable, unfilled PDF - the physical form a person fills in by hand
before it's scanned back through this same engine.

Purely template-driven: nothing here is specific to any one sheet type.
Adding a new template makes a new printable card available immediately,
with no code change - the same contract the rest of the pipeline holds
to. Layout fidelity to the "real" printed sheet isn't the goal (that's
what `legacy/generate_*.py` are for, where one exists); this is a
functional fallback that always exists, for every template, purely from
its coordinates.
"""

from __future__ import annotations

import io
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdfcanvas

from omr.models import Template

_POINTS_PER_INCH = 72.0
_DEFAULT_MARK_SIZE_PX = 40.0

# Bubble values/labels in a template can contain characters outside the
# base-14 PDF fonts' WinAnsi encoding (e.g. Azerbaijani Ə, Ğ, İ, Ş). Rather
# than bundle a font file in the repo, look for a Unicode-capable one
# already on the machine, in priority order, and fall back to Helvetica
# (ASCII-safe, but such characters may not render) if none is found -
# printing a card with a few wrong glyphs beats not printing it at all.
_FONT_CANDIDATES = [
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"),
    (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ),
    (
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ),
]

_FONT_REGULAR = "Helvetica"
_FONT_BOLD = "Helvetica-Bold"

for _regular_path, _bold_path in _FONT_CANDIDATES:
    if Path(_regular_path).exists() and Path(_bold_path).exists():
        pdfmetrics.registerFont(TTFont("OMR-Sans", _regular_path))
        pdfmetrics.registerFont(TTFont("OMR-Sans-Bold", _bold_path))
        _FONT_REGULAR = "OMR-Sans"
        _FONT_BOLD = "OMR-Sans-Bold"
        break


def render_blank_sheet_pdf(template: Template) -> bytes:
    """Render the template's canonical layout as a blank, printable PDF:
    the four alignment squares, every bubble as an empty circle labelled
    with the value it represents, and each field's name above its own
    bubble cluster. This is the physical form the rest of the pipeline
    expects back as a scan or photo."""
    scale = _POINTS_PER_INCH / template.page.dpi
    page_w = template.page.width_px * scale
    page_h = template.page.height_px * scale

    def to_pt(x_px: float, y_px: float) -> tuple[float, float]:
        # template coordinates are top-left origin (px); PDF points are
        # bottom-left origin, so y flips.
        return x_px * scale, page_h - y_px * scale

    buffer = io.BytesIO()
    c = pdfcanvas.Canvas(buffer, pagesize=(page_w, page_h))

    c.setFont(_FONT_BOLD, 13)
    title = template.name or template.template_id
    c.drawString(12, page_h - 22, f"{title}  (v{template.version})")
    c.setFont(_FONT_REGULAR, 7)
    c.drawString(12, page_h - 33, template.template_id)

    for mark in template.alignment.marks:
        mark_w = mark.w or _DEFAULT_MARK_SIZE_PX
        mark_h = mark.h or _DEFAULT_MARK_SIZE_PX
        x0, y0 = to_pt(mark.x - mark_w / 2, mark.y - mark_h / 2)
        c.setFillColorRGB(0, 0, 0)
        c.rect(x0, y0 - mark_h * scale, mark_w * scale, mark_h * scale, stroke=0, fill=1)

    for field_name, field in template.fields.items():
        xs = [b.x for b in field.bubbles]
        ys = [b.y for b in field.bubbles]
        label_x, label_y = to_pt(min(xs), min(ys) - 14)
        c.setFillColorRGB(0, 0, 0)
        c.setFont(_FONT_BOLD, 6)
        c.drawString(label_x, label_y, field_name)

        c.setFont(_FONT_REGULAR, 5)
        c.setLineWidth(0.6)
        c.setStrokeColorRGB(0, 0, 0)
        for bubble in field.bubbles:
            cx, cy = to_pt(bubble.x, bubble.y)
            r = bubble.r * scale
            c.circle(cx, cy, r, stroke=1, fill=0)
            text = bubble.label or bubble.value
            c.drawCentredString(cx, cy - 1.8, text)

    c.showPage()
    c.save()
    return buffer.getvalue()
