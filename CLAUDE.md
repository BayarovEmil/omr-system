# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

An extensible Optical Mark Recognition (OMR) engine that reads filled-in
exam answer sheets from a scan or photo. The core design goal: **adding a
new sheet type is a data change, not a code change**. Nothing about any
specific sheet (question counts, coordinates, field names, page size)
appears in the reading code - it all lives in a versioned, schema-validated
JSON **template** file. There is no AI/ML model anywhere in this codebase;
detection is deterministic OpenCV image processing (thresholding, contour
geometry, homography) plus classical statistics (Otsu's method) for
per-sheet calibration. See `HOW_IT_WORKS.md` for a plain-language walkthrough
and `README.md` for the fuller architecture writeup this file summarizes.

## Commands

Windows/PowerShell, using the repo's `.venv`:

```powershell
.\.venv\Scripts\Activate.ps1

pytest -q --cov=omr --cov-report=term-missing   # full suite + coverage
pytest tests/test_decide_common.py -q            # one file
pytest tests/test_decide_common.py::test_name -q # one test
pytest -k "calibration" -q                       # by keyword

mypy --strict src\omr                            # must stay clean; treat any new error as a bug

uvicorn omr.api:app --reload                     # local test service at http://127.0.0.1:8000
```

Regenerating a template from its legacy generator (only needed if you touch
one of the `legacy/` scripts):

```powershell
python legacy/run_headless.py            # stubs ReportLab fonts, regenerates legacy/omr_template.json
python legacy/convert_to_template.py     # -> templates/asagi_sinifler_90_v1.json
python legacy/generate_buraxilis_template.py  # -> templates/buraxilis_imtahani_90_v2.json
```

There is no linter configured (no ruff/black/flake8) and no `omr` CLI yet
(`pyproject.toml` has no `[project.scripts]` entry - see Status below).

## Architecture

### Pipeline: Preprocess → Align → Sample → Decide → (Score → Export)

Every scan flows through this fixed stage order, driven entirely by the
template. Each stage is a plain, independently-testable function - nothing
reads global state or touches the filesystem except through an explicit
path argument.

1. **Preprocess** (`pipeline/preprocess.py`) - runs the template's ordered
   `preprocess` list (e.g. `channel_select` → `adaptive_threshold`) and
   returns every intermediate result, keyed by step name.
2. **Align** (`pipeline/align/corner_fiducials.py`) - finds the sheet's
   four corner squares, fits a homography into the template's canonical
   pixel space, rejects the sheet outright (`AlignmentResult.accepted =
   False`) if reprojection residual exceeds `template.alignment.tolerance`.
3. **Sample** (`pipeline/sample.py`) - "dumb and uniform": crops a patch at
   every declared bubble and reports `fill_ratio`, `mean_intensity`,
   `centroid_dx/dy`. Has no notion of "question" or "correct answer".
4. **Decide** (`pipeline/decide/`) - computes one `SheetCalibration` for
   the whole sheet, then hands each field to whichever decoder is
   registered for its `type`, producing per-group and per-field
   status/confidence.
5. **Score / Export** - Score (apply an answer key) is not built.
   `export/annotate.py` (debug overlay PNG) and `export/blank_sheet.py`
   (printable blank answer card PNG, from any template) exist; JSON/CSV
   batch export and a review queue do not.

If alignment is rejected, `Engine.read()` never calls Sample/Decide -
every field comes back `BLANK` with a warning explaining why, rather than
guessing on a bad sheet.

### The template is the contract

`src/omr/models.py` defines the whole I/O surface as strict pydantic v2
models (`extra="forbid"` - an unknown key in a template or elsewhere is a
hard validation error, never silently ignored). Key shapes:

- `Template`: `template_id`, `name` (display name, optional), `version`,
  `page` (`width_px`/`height_px`/`dpi`), `alignment` (strategy + fiducial
  marks + `tolerance`), `preprocess` (ordered step list), `fields: dict[str, FieldSpec]`.
- `FieldSpec`: `type` (which `DECIDE` decoder handles it), `required`,
  `group_order`, `decision` (`accept_threshold`, `margin_threshold`),
  `bubbles: list[Bubble]`.
- `Bubble`: `group_key`, `value`, `x`, `y`, `r` - flat, no nesting. A
  "question" or "grid column" is just every bubble sharing a `group_key`.
- Pipeline outputs (`MarkMeasurement`, `GroupResult`, `FieldResult`,
  `AlignmentResult`, `SheetResult`) carry a `status`/`confidence` at every
  level - confidence is a first-class output, not an afterthought.

`templates/loader.py` validates at load time, not mid-batch:
`load_template_file()` checks `version` against
`SUPPORTED_TEMPLATE_VERSIONS = {"1.0"}` before even attempting schema
validation, and `discover_templates()` scans a directory, aggregating
every malformed file and every duplicate `template_id` into one raised
`TemplateLoadError` rather than silently dropping bad files or partially
loading. All coordinates in a template are in the page's own canonical
pixel space at its declared `dpi`, top-left origin.

### Registries: the extension mechanism

`src/omr/registry.py` defines one generic `Registry[T]` (register under a
string key, `.get()` it later, clear error listing what's available if
the key is wrong). Three exist:

| Registry | Where | Keyed by |
|---|---|---|
| `PREPROCESS` | `pipeline/preprocess.py` | step name |
| `ALIGN` | `pipeline/align/__init__.py` | `alignment.strategy` |
| `DECIDE` | `pipeline/decide/__init__.py` | field `type` |

**Registration is an import-time side effect.** `pipeline/align/__init__.py`
imports `corner_fiducials` (and nothing else) purely so its
`@ALIGN.register(...)` decorator runs; `pipeline/decide/__init__.py`
imports `answers`, `digit_grid`, `letter_grid`, `single_choice` the same
way. A new alignment strategy or field-type module that isn't imported
from its package `__init__.py` will never register itself, and
`ALIGN.get()`/`DECIDE.get()` will raise `KeyError` at read time, not at
import time - this is the one place "just add a decorated function" isn't
quite enough on its own.

Adding a new preprocessing step, alignment strategy, or field type is
otherwise genuinely "write a function, decorate it, wire the one import" -
no `if/elif` chain anywhere branches on a sheet's specifics.

### Alignment: how the four corner fiducials are actually found

This is the part of the codebase most likely to look simpler than it is,
so it's worth reading `pipeline/align/corner_fiducials.py` directly before
changing it. Current design (this has been rewritten twice - see the
module's own docstring for why the two earlier approaches were replaced):

1. `_find_square_candidates()` filters contours by area, aspect ratio, and
   extent, **then** approximates each surviving contour's polygon
   (`cv2.approxPolyDP`) and rejects anything with more than 6 vertices.
   This last filter is load-bearing: a filled circular answer bubble has
   nearly the same bounding-box aspect/extent as a filled square once
   mildly rotated, but a circle approximates to many polygon vertices
   while a square approximates to ~4 at any rotation. Without it, every
   marked bubble on a real scan becomes a fiducial candidate too (this was
   a real bug: ~1860 false candidates on one real template).
2. `_select_extreme_candidates()` enumerates every 4-candidate subset
   (`itertools.combinations`, capped at `_MAX_CANDIDATES_FOR_SEARCH = 60`
   candidates to bound the search) and scores each subset's
   rectangularity (equal diagonals, equal opposite sides - all
   scale-invariant ratios) plus mutual area consistency
   (`_MAX_AREA_RATIO`). The best-scoring subset under
   `_MAX_RECTANGULARITY_ERROR` wins.
3. This is deliberately relative-geometry-only: it never assumes anything
   about the photo's own dimensions or where on the page the sheet
   "should" sit. An earlier version anchored candidates to the template's
   declared position as a fraction of image size, which broke on any
   photo with extra margin/crop/embedding. A later version picked the 4
   candidates nearest the corners of one convex hull over *every*
   candidate's centre, which broke because one stray dark object anywhere
   in the photo (background clutter, a shadow) could single-handedly
   distort that hull. Scoring isolated 4-subsets means one outlier only
   ever costs its own candidate slot.
4. `_assign_roles()` assigns `top_left`/`top_right`/`bottom_left`/`bottom_right`
   relative to the *chosen four's own* centroid, never the image's centre.
5. Each candidate's actual corners come from `cv2.minAreaRect` (rotation-
   aware), and the homography is fit from all 16 corner points of the 4
   squares, so `AlignmentResult.residual` is a genuine reprojection error.

### Per-sheet calibration: why "blank" isn't zero

`pipeline/decide/calibration.py`'s `calibrate_sheet()` is what makes Decide
work on a sheet whose bubbles are printed as **solid drop-out-colour
discs** rather than outlines - the print itself reads well above zero even
unmarked, so a fixed absolute threshold only works by coincidence. It
takes every bubble's `mean_intensity` across the *whole sheet* and splits
it via Otsu's method into blank/marked clusters, giving a
`blank_level`/`marked_level` pair specific to that one scan;
`decide_group()` normalizes every score against that pair. Two edge cases
worth knowing before touching this: below `_MIN_SAMPLES = 20` measurements
(or with literally no variation), it falls back to `IDENTITY_CALIBRATION`
(a true no-op) rather than trusting a meaningless split; and
`normalize()`'s denominator is floored at `_MIN_MEANINGFUL_SPAN = 0.05`
so a sheet with very few genuine marks can't have ordinary rendering noise
amplified into false `MULTIPLE`s (`SheetCalibration.is_well_separated`
reports whether that floor kicked in). `Engine.read()` also uses this
calibration directly to add a warning when `marked_fraction` exceeds 25%
(a real sheet is typically ~7%) - a sign the blank/marked split likely
collapsed and the decoded values shouldn't be trusted without review.

### Decide: per-group and per-field status rollup

`decide_group()` (`pipeline/decide/common.py`) ranks one group's bubbles
by calibrated score and returns `BLANK` / `OK` / `MULTIPLE` /
`LOW_CONFIDENCE` / `ERASURE_SUSPECTED`, using a *relative* margin
(`(winner - runner_up) / winner`, not an absolute gap) so light- and
heavy-handed marking are judged the same way. `aggregate_field()` rolls
many `GroupResult`s into one field-level status: a `BLANK` group is never
itself "bad" (skipped questions, short names are normal) unless *every*
group in the field is blank, in which case the field-level status is
`BLANK`; otherwise it's the worst non-blank group's status verbatim.
`Engine._overall_status()` does the same worst-of rollup one level up,
across fields, with one extra rule: a `BLANK` field only counts toward
`overall_status` if that field is `required` in the template.

Each field `type` has its own decoder module registered in `DECIDE`
(`single_choice.py`, `answers.py`, `digit_grid.py`, `letter_grid.py`),
sharing `group_measurements()` / `ordered_group_keys()` / `decide_group()`
/ `aggregate_field()` from `common.py`. `digit_grid` renders a blank
column as `_` (position matters for a numeric ID, so it can't be
dropped); `letter_grid` only trims *trailing* blanks, keeping an interior
gap as `_`.

### Engine and API

`Engine` (`src/omr/engine.py`) is a thin orchestrator with two entry
points: `debug(path, template_id)` runs Preprocess → Align → Sample and
returns an annotated overlay; `read(path, template_id)` additionally runs
Decide and returns a full `SheetResult`. Both share a private `_extract()`
and never raise on a badly-aligned sheet - failure is reported via
`alignment.accepted`/`overall_status`/`warnings`, not an exception.

`api.py` is a thin FastAPI wrapper - every route just calls `Engine`.
Template discovery happens once at import time from `OMR_TEMPLATES_DIR`
(default `templates/`, relative to cwd). Every `/debug` and `/read` call
logs the full result to both console and `logs/omr.log`
(`OMR_LOG_DIR`), including per-bubble detail not present in the lean JSON
response, so nothing has to be captured by hand to debug later. Routes:
`GET /health`, `GET /templates`, `GET /`, `GET /templates/{id}/print`
(blank answer card PNG), `POST /debug`, `POST /read`.

### The two real templates

`templates/asagi_sinifler_90_v1.json` ("Asagi Sinifler", 1856 bubbles, 12
fields) and `templates/buraxilis_imtahani_90_v2.json` ("Buraxilis
Imtahani", 1882 bubbles, 28 fields) are both real, schema-valid templates
- deliberately structurally different (contiguous vs. non-contiguous
question numbering, different field-type mixes, multi-character
`single_choice` values) specifically to prove the engine isn't
specialized to either one. Both were produced by one-off scripts in
`legacy/` (`convert_to_template.py`, `generate_buraxilis_template.py`) -
a stopgap until the "authoring module" (declarative PDF+template
generation, `configs/` - currently empty) replaces them.

### Extending it

- **New preprocessing step**: `(image, params) -> image` in
  `pipeline/preprocess.py`, `@PREPROCESS.register("name")`.
- **New alignment strategy**: new file in `pipeline/align/`,
  `@ALIGN.register("name")`, signature
  `(binary_image, template) -> (AlignmentResult, homography | None)`;
  import it from `pipeline/align/__init__.py`.
- **New field type**: new file in `pipeline/decide/`,
  `@DECIDE.register("name")`, signature
  `(field_name, FieldSpec, list[MarkMeasurement], SheetCalibration | None) -> FieldResult`;
  import it from `pipeline/decide/__init__.py`.
- **New sheet**: write a template JSON. No code change required if it only
  uses field types that already exist.

## Status

**Built:** models & template schema, the plugin registries, template
loading & validation, Preprocess, Align (`corner_fiducials`), Sample,
Decide (all four field types), per-sheet calibration, the debug overlay
exporter, the blank-answer-card PNG exporter, and the local FastAPI
service.

**Not built:** Score (apply an answer key), JSON/CSV batch export, the
review queue, the `omr` CLI, the authoring module (declarative
PDF+template generation), and a calibration tool (build a template from a
blank scan). `configs/` and `docs/` are empty placeholders for the
authoring module and docs deliverables respectively.

## Notes for future changes

- `README.md` is written for a human, non-technical audience (short
  sentences, diagrams, no algorithm detail) - it's deliberately not the
  technical reference. This file and `HOW_IT_WORKS.md` are.
- Keep templates free of real personal data / scan images - nothing under
  `templates/` or committed to the repo should contain PII (`logs/` is
  gitignored for the same reason).
- Azerbaijani-alphabet bubble values/labels (Ə, Ğ, İ, Ş, Ç, Ö, Ü) appear
  in both real templates; `export/blank_sheet.py` depends on finding a
  Unicode-capable TrueType font (it searches common Windows/Linux/macOS
  paths, e.g. Arial on Windows, and falls back to Pillow's built-in
  bitmap font, which is ASCII-only) to render them correctly.
