"""Minimal local FastAPI service for testing the engine in a browser.

This is a thin wrapper: every route just calls the Engine. Template
discovery happens once at startup from ``OMR_TEMPLATES_DIR`` (default:
``templates`` relative to the current working directory). Every extraction
(whichever route triggers it) is logged to ``OMR_LOG_DIR`` (default:
``logs/omr.log``) and to the console, so results are inspectable without
needing to capture the HTTP response by hand.

Run with:  uvicorn omr.api:app --reload
"""

from __future__ import annotations

import html
import json
import logging
import os
import tempfile
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, Response

from omr.engine import DebugResult, Engine, EngineError
from omr.export.annotate import encode_png
from omr.export.blank_sheet import render_blank_sheet_pdf
from omr.models import SheetResult
from omr.templates.loader import TemplateLoadError

TEMPLATES_DIR = Path(os.environ.get("OMR_TEMPLATES_DIR", "templates"))
LOG_DIR = Path(os.environ.get("OMR_LOG_DIR", "logs"))
LOG_DIR.mkdir(parents=True, exist_ok=True)

logger = logging.getLogger("omr.api")
logger.setLevel(logging.INFO)
if not logger.handlers:
    _formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    _file_handler = RotatingFileHandler(
        LOG_DIR / "omr.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8"
    )
    _file_handler.setFormatter(_formatter)
    _stream_handler = logging.StreamHandler()
    _stream_handler.setFormatter(_formatter)
    logger.addHandler(_file_handler)
    logger.addHandler(_stream_handler)
    logger.propagate = False

app = FastAPI(title="OMR engine (local test service)")

try:
    engine = Engine.from_templates(TEMPLATES_DIR)
    startup_error: str | None = None
except TemplateLoadError as exc:
    engine = Engine({})
    startup_error = str(exc)


def _lean_payload(source_filename: str, result: SheetResult) -> dict[str, Any]:
    """What a downstream system actually needs: what the student marked,
    field by field, with enough status/confidence to decide whether to
    trust it or route it to human review. The full per-bubble detail
    (every candidate's fill ratio, not just the winner) is logged
    server-side via ``result.model_dump()`` for debugging, but left out of
    this response - it's not "necessary" for a consumer that just wants
    the marked values.
    """
    return {
        "template_id": result.template_id,
        "template_version": result.template_version,
        "source_filename": source_filename,
        "timestamp": result.timestamp,
        "alignment": {
            "accepted": result.alignment.accepted,
            "residual": round(result.alignment.residual, 3),
            "reason": result.alignment.reason,
        },
        "overall_status": result.overall_status.value,
        "fields": {
            name: {
                "value": field.value,
                "status": field.status.value,
                "confidence": round(field.confidence, 4),
            }
            for name, field in result.fields.items()
        },
        "warnings": result.warnings,
    }


def _save_upload_to_tempfile(filename: str | None, data: bytes) -> Path:
    suffix = Path(filename or "scan.png").suffix or ".png"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(data)
        return Path(tmp.name)


def _check_template(template_id: str) -> None:
    if template_id not in engine.templates:
        available = ", ".join(sorted(engine.templates)) or "<none>"
        raise HTTPException(
            status_code=404, detail=f"Unknown template '{template_id}'. Loaded: {available}"
        )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/templates")
def list_templates() -> list[dict[str, object]]:
    return [
        {
            "template_id": t.template_id,
            "name": t.name or t.template_id,
            "version": t.version,
            "description": t.description,
            "field_count": len(t.fields),
            "bubble_count": sum(len(f.bubbles) for f in t.fields.values()),
        }
        for t in engine.templates.values()
    ]


@app.get("/templates/{template_id}/print")
def print_template(template_id: str) -> Response:
    """A blank, printable answer card for this template - the physical
    form someone fills in by hand before it's scanned back through
    ``/read`` or ``/debug``. Generated straight from the template's own
    coordinates, so it exists for any loaded template automatically."""
    _check_template(template_id)
    template = engine.templates[template_id]
    pdf_bytes = render_blank_sheet_pdf(template)
    logger.info("print template=%s bytes=%d", template_id, len(pdf_bytes))
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{template_id}.pdf"'},
    )


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    if startup_error:
        return f"<pre>Failed to load templates from {TEMPLATES_DIR}:\n{html.escape(startup_error)}</pre>"

    options = "\n".join(
        f'<option value="{html.escape(t)}">{html.escape(t)}</option>'
        for t in sorted(engine.templates)
    )
    if not options:
        options = '<option disabled>no templates loaded</option>'

    downloads = "\n".join(
        f'<li><a href="/templates/{html.escape(t.template_id)}/print">'
        f'{html.escape(t.name or t.template_id)}</a> '
        f'(<code>{html.escape(t.template_id)}</code>)</li>'
        for t in sorted(engine.templates.values(), key=lambda t: t.template_id)
    ) or "<li>no templates loaded</li>"

    return f"""
    <html>
      <head><title>OMR debug</title></head>
      <body style="font-family: sans-serif; max-width: 640px; margin: 2rem auto;">
        <h1>OMR debug overlay</h1>
        <p><code>/debug</code> returns the annotated overlay PNG.
        <code>/read</code> returns what was actually marked - decoded
        per-field values with status/confidence - as JSON, ready to send
        on to another service. Both log their full result to
        <code>{html.escape(str(LOG_DIR / "omr.log"))}</code> and the console.</p>
        <form action="/debug" method="post" enctype="multipart/form-data">
          <p>Template: <select name="template_id">{options}</select></p>
          <p>Scan image: <input type="file" name="file" accept="image/*" required></p>
          <p>
            <button type="submit" formaction="/debug">Run debug overlay (PNG)</button>
            <button type="submit" formaction="/read">Read extraction (JSON)</button>
          </p>
        </form>
        <h2>Blank answer cards</h2>
        <p>Download the empty, printable answer card for a template:</p>
        <ul>{downloads}</ul>
      </body>
    </html>
    """


@app.post("/debug")
async def debug(file: UploadFile, template_id: str = Form(...)) -> Response:
    _check_template(template_id)
    tmp_path = _save_upload_to_tempfile(file.filename, await file.read())
    try:
        result: DebugResult = engine.debug(tmp_path, template_id)
    except EngineError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        tmp_path.unlink(missing_ok=True)

    logger.info(
        "debug template=%s file=%s accepted=%s residual=%.2f",
        template_id,
        file.filename,
        result.alignment.accepted,
        result.alignment.residual,
    )

    png_bytes = encode_png(result.overlay_bgr)
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "X-Alignment-Accepted": str(result.alignment.accepted),
            "X-Alignment-Residual": f"{result.alignment.residual:.3f}",
        },
    )


@app.post("/read")
async def read(file: UploadFile, template_id: str = Form(...)) -> dict[str, Any]:
    _check_template(template_id)
    tmp_path = _save_upload_to_tempfile(file.filename, await file.read())
    try:
        result: SheetResult = engine.read(tmp_path, template_id)
    except EngineError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        tmp_path.unlink(missing_ok=True)

    logger.info("read full=%s", json.dumps(result.model_dump(mode="json"), ensure_ascii=False))

    payload = _lean_payload(file.filename or "unknown", result)
    logger.info("read lean=%s", json.dumps(payload, ensure_ascii=False))
    return payload
