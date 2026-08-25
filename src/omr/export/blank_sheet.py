"""Blank answer-card export: render any template's canonical layout as a
printable, unfilled image - the physical form a person fills in by hand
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

from PIL import Image, ImageDraw, ImageFont

from omr.models import Template

_DEFAULT_MARK_SIZE_PX = 40.0

# Bubble values/labels in a template can contain characters outside a
# plain ASCII font (e.g. Azerbaijani Ə, Ğ, İ, Ş). Rather than bundle a
# font file in the repo, look for a Unicode-capable TrueType font already
# on the machine, in priority order, and fall back to Pillow's built-in
# bitmap font (ASCII-safe, but such characters won't render) if none is
# found - printing a card with a few missing glyphs beats not printing it.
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


def _find_font_paths() -> tuple[str | None, str | None]:
    for regular_path, bold_path in _FONT_CANDIDATES:
        if Path(regular_path).exists() and Path(bold_path).exists():
            return regular_path, bold_path
    return None, None


_REGULAR_FONT_PATH, _BOLD_FONT_PATH = _find_font_paths()


def _font(path: str | None, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if path is not None:
        return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def render_blank_sheet_png(template: Template) -> bytes:
    """Render the template's canonical layout as a blank, printable PNG:
    the four alignment squares, every bubble as an empty circle labelled
    with the value it represents, and each field's name above its own
    bubble cluster. This is the physical form the rest of the pipeline
    expects back as a scan or photo."""
    width, height = template.page.width_px, template.page.height_px
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)

    title_font = _font(_BOLD_FONT_PATH, 26)
    subtitle_font = _font(_REGULAR_FONT_PATH, 15)
    field_font = _font(_BOLD_FONT_PATH, 13)
    bubble_font = _font(_REGULAR_FONT_PATH, 11)

    title = template.name or template.template_id
    draw.text((14, 10), f"{title}  (v{template.version})", fill="black", font=title_font)
    draw.text((14, 42), template.template_id, fill="black", font=subtitle_font)

    for mark in template.alignment.marks:
        mark_w = mark.w or _DEFAULT_MARK_SIZE_PX
        mark_h = mark.h or _DEFAULT_MARK_SIZE_PX
        x0, y0 = mark.x - mark_w / 2, mark.y - mark_h / 2
        x1, y1 = mark.x + mark_w / 2, mark.y + mark_h / 2
        draw.rectangle([x0, y0, x1, y1], fill="black")

    for field_name, field in template.fields.items():
        xs = [b.x for b in field.bubbles]
        ys = [b.y for b in field.bubbles]
        draw.text((min(xs), min(ys) - 16), field_name, fill="black", font=field_font)

        for bubble in field.bubbles:
            x0, y0 = bubble.x - bubble.r, bubble.y - bubble.r
            x1, y1 = bubble.x + bubble.r, bubble.y + bubble.r
            draw.ellipse([x0, y0, x1, y1], outline="black", width=2)
            text = bubble.label or bubble.value
            draw.text((bubble.x, bubble.y), text, fill="black", font=bubble_font, anchor="mm")

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
