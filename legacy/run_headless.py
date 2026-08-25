"""Run generate_omr_sheet.py without needing real fonts or a display.

The original script's coordinate math doesn't depend on font rendering at
all - only the visual PDF output does. We stub out the ReportLab canvas and
font registration with no-ops so the script runs on any machine and
reproduces byte-identical bubble coordinates in omr_template.json.
"""

from __future__ import annotations

from pathlib import Path

from reportlab.pdfbase import pdfmetrics, ttfonts
from reportlab.pdfgen import canvas as canvas_module


class _NoopCanvas:
    def __init__(self, *_args: object, **_kwargs: object) -> None:
        pass

    def __getattr__(self, _name: str) -> object:
        def _noop(*_args: object, **_kwargs: object) -> None:
            return None

        return _noop


canvas_module.Canvas = _NoopCanvas  # type: ignore[misc,assignment]
ttfonts.TTFont = lambda *a, **k: None  # type: ignore[assignment]
pdfmetrics.registerFont = lambda *a, **k: None  # type: ignore[assignment]

script_path = Path(__file__).parent / "generate_omr_sheet.py"
source = script_path.read_text(encoding="utf-8")
exec(compile(source, str(script_path), "exec"), {"__name__": "__main__"})
