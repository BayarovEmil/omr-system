# OMR Engine

An extensible Optical Mark Recognition engine for reading filled-in exam
answer sheets from a scan or photo. Built so that **adding a new sheet
type is a data change, not a code change**: nothing about any specific
sheet (question counts, coordinates, field names, page size) appears in
the reading code. All of that lives in a versioned, schema-validated
**template** file.

This document explains how the pieces fit together. It assumes no prior
context beyond general Python/OpenCV familiarity.

## Status

Working end-to-end: a real scan or photo of a filled sheet goes in, and a
decoded JSON result (or an annotated debug image) comes out, via a local
web API. Verified against both synthetic test scans and real photos/scans
of an actual filled sheet.

**Built:** models & template schema, the plugin registry, template loading
& validation, Preprocess, Align (`corner_fiducials`), Sample, Decide (all
four field types), per-sheet calibration, the debug overlay exporter, and
a local FastAPI service.

**Not built yet:** Score (apply an answer key), JSON/CSV batch export,
the review queue, the `omr` CLI (there's a dangling entry point for it in
`pyproject.toml`, but no `cli.py` yet), the authoring module (declarative
PDF+template generation), and the calibration tool (build a template from
a blank scan). `configs/` and `docs/` are placeholders for the authoring
module and the docs deliverables respectively - both currently empty.

## Quickstart

```powershell
cd C:\course\omr-system
.\.venv\Scripts\Activate.ps1
pytest -q --cov=omr --cov-report=term-missing   # 98 tests, ~99% coverage
mypy --strict src\omr                            # strict, clean
uvicorn omr.api:app --reload                     # http://127.0.0.1:8000
```

Open the printed URL, pick `ttm_90_v1` from the dropdown, upload a scan,
and either "Run debug overlay (PNG)" or "Read extraction (JSON)".

## The pipeline

```
scan image
  │
  ▼
Preprocess    channel_select → adaptive_threshold  (registered steps, ordered by the template)
  │
  ▼
Identify      not built yet - always pass --template explicitly for now
  │
  ▼
Align         corner_fiducials: find 4 corner squares → homography → canonical pixel space
  │             rejects the sheet outright if residual > template.alignment.tolerance
  ▼
Sample        crop every declared bubble, measure fill_ratio / mean_intensity / centroid offset
  │             "dumb and uniform" - no notion of "question" or "correct answer"
  ▼
Decide        group bubbles by group_key, calibrate against the sheet's own blank/marked
  │             population, then OK / BLANK / MULTIPLE / LOW_CONFIDENCE / ERASURE_SUSPECTED
  ▼
Score         not built yet - would apply an answer key here
  │
  ▼
Export        annotate.py (debug PNG) is built; JSON/CSV/review-queue exporters are not
```

Every arrow is a typed boundary (see `models.py`) and every stage is a
plain function you can call and test on its own - nothing reads global
state or touches the filesystem except through an explicit path argument.

## Two ideas everything else is built on

### 1. The template is the contract

A `Template` (`src/omr/models.py`) is a pydantic model: page size, the
alignment strategy and its fiducial marks, the ordered preprocessing
steps, and a `fields` dict. Each field declares a `type` (which decoder
handles it), `options`, a `decision` config (thresholds), and a flat list
of `Bubble`s (`group_key`, `value`, `x`, `y`, `r`).

`templates/loader.py` validates every template at load time - a malformed
file, an unsupported schema `version`, or a duplicate `template_id` is a
hard, aggregated error at startup, never a surprise mid-batch. There is
currently one real template: `templates/ttm_90_v1.json` (1856 bubbles,
12 fields), produced from `legacy/generate_omr_sheet.py` by
`legacy/convert_to_template.py` - a stopgap until the authoring module
(below) replaces it.

### 2. Everything extensible is a registry

`src/omr/registry.py` defines one generic `Registry[T]`: register a
function under a string key, look it up later, get a clear error listing
what's available if the key is wrong. Four of these exist:

| Registry | Where | Keyed by | Currently registered |
|---|---|---|---|
| `PREPROCESS` | `pipeline/preprocess.py` | step name | `channel_select`, `adaptive_threshold`, `otsu_threshold`, `despeckle` |
| `ALIGN` | `pipeline/align/__init__.py` | `alignment.strategy` | `corner_fiducials` |
| `DECIDE` | `pipeline/decide/__init__.py` | field `type` | `single_choice`, `answers`, `digit_grid`, `letter_grid` |

Adding a new preprocessing step, alignment strategy, or field type is
"write a function, decorate it, done" - no `if/elif` chain anywhere reads
a sheet's specifics to decide how to handle it.

## Stage by stage

### Preprocess (`pipeline/preprocess.py`)

A step is `(image, params) -> image`. The template's `preprocess` list
names them in order; `run_preprocess()` folds over it and returns every
intermediate result (used for debugging and for picking which
intermediate is "the channel-selected grayscale" downstream).

`channel_select` picks `red` / `green` / `blue` / `gray` / `saturation`.
This choice matters more than it looks: `ttm_90_v1`'s bubbles are printed
as **solid drop-out-colour discs**, not outlines, and the printed colour
must read as bright/indistinguishable-from-paper in the chosen channel or
every bubble - marked or not - reads as "filled" (see
[Worked example: the calibration bug](#worked-example-the-calibration-bug)
below). `red` is wrong for this sheet's cyan; `green` is right.

### Align (`pipeline/align/corner_fiducials.py`)

Finds the four corner squares and fits a homography into the template's
canonical pixel space. Two things worth knowing if you're reading this
code:

- Candidates are matched to a role (`top_left`, ...) by **proximity to
  where the template itself says that corner should be** (its declared
  position, normalized by page size, projected onto the scan's actual
  dimensions) - not "biggest square-ish blob in this quadrant of the
  image". The latter reliably locks onto a pen-filled bubble instead of
  the real fiducial on a hand-filled sheet; the former doesn't, because a
  filled-in bubble is never near where a corner fiducial is expected to
  be. The search radius expands progressively (10% → 20% → 35% of the
  image dimension) so a rotated/skewed photo still finds it.
- Each candidate's corners come from `cv2.minAreaRect` (rotation-aware),
  not an axis-aligned bounding box, so a photo taken at a mild angle
  doesn't feed systematically wrong points into the homography solve.
- The homography is fit from all 16 corner points of the 4 squares (not
  just 4 centre points), so the reported `residual` is a genuine
  reprojection error, not a trivially-exact 4-point fit.

If residual exceeds `template.alignment.tolerance`, the sheet is
rejected outright - `AlignmentResult.accepted = False` with a `reason`.
Every downstream stage checks this and refuses to sample or decide a
rejected sheet, returning `BLANK` everywhere with a warning instead of
guessing.

### Sample (`pipeline/sample.py`)

For each bubble: crop a patch (radius `1.2 × r`), compute `fill_ratio`
(fraction of foreground pixels in the post-threshold binary patch),
`mean_intensity` (`1 - mean(gray)/255`, i.e. darkness, from the
channel-selected grayscale before thresholding), and `centroid_dx/dy`
(offset of the ink's centre of mass from the bubble's declared centre, in
units of `r`). This stage has no idea what a "question" is - it just
measures what's declared.

### Decide (`pipeline/decide/`)

`decide_template()` computes one `SheetCalibration` for the whole sheet
(see below), then hands every field to whichever decoder is registered
for its `type`. Each decoder groups its bubbles by `group_key` and calls
the shared `decide_group()` once per group:

- `single_choice.py` - one group, the group's decoded value is the field's value.
- `answers.py` - one group per question; value is `{question: answer | None}`.
- `digit_grid.py` - one group per column; value is a fixed-width digit
  string, blank columns rendered as `_` (position matters for a numeric ID).
- `letter_grid.py` - one group per column; value is a name string with
  only *trailing* blanks trimmed (an interior gap is kept as `_`).

`decide_group()` (`pipeline/decide/common.py`) ranks a group's bubbles by
calibrated score, and:

```
winner_score ≤ accept_threshold         → BLANK
runner-up also clearly marked, close race → MULTIPLE or ERASURE_SUSPECTED
                                            (MULTIPLE if runner-up is "deliberately" dark,
                                             ERASURE_SUSPECTED if only partially so)
close race, runner-up not clearly marked → LOW_CONFIDENCE (still reports a best guess)
otherwise                                → OK
```

`margin` is relative (`(winner - runner_up) / winner`), not an absolute
gap, so a light-handed sheet and a heavy-handed one are judged the same
way. `aggregate_field()` rolls many `GroupResult`s into one field-level
status: a `BLANK` group is never treated as "bad" (skipped questions and
short names are normal) unless *every* group in the field is blank.

### Calibration (`pipeline/decide/calibration.py`)

The piece that makes Decide actually work on a solid-printed sheet. See
the worked example below for why it exists; mechanically:

`calibrate_sheet()` takes every bubble's `mean_intensity` across the
*whole sheet* (not per-field) and splits it via Otsu's method into a
blank cluster and a marked cluster, giving a `blank_level`/`marked_level`
pair specific to this scan. `decide_group()` normalizes every score
against that pair instead of assuming a raw intensity of 0 means blank.
Two robustness details worth knowing:

- Below ~20 samples or with no variation at all, `calibrate_sheet()`
  returns `IDENTITY_CALIBRATION` (a true no-op: `blank_level=0,
  marked_level=1`) rather than trusting a meaningless split.
- `normalize()`'s denominator is floored at `0.05` regardless of the
  computed span (`SheetCalibration.is_well_separated` reports whether
  that flooring kicked in). Without this, a sheet with very few genuine
  marks can produce a near-zero blank/marked gap, and dividing by it
  amplifies ordinary sub-pixel rendering noise into false `MULTIPLE`s
  inside an otherwise uniformly-blank group.

`Engine.read()` also uses `calibrate_sheet()` directly to add a warning
if `marked_fraction` (fraction of all bubbles calibrated as "marked")
exceeds 25% - a real sheet is typically ~7%; anything much higher means
the blank/marked split has likely collapsed, and the decoded values
shouldn't be trusted without a human looking first.

### Export (`export/annotate.py`)

`draw_debug_overlay()` draws every sampled bubble as a circle (coloured
on a fill-ratio gradient, blue→red - not yet the accept/reject
green/red/yellow from the original design, since that needs Decide's
output threaded through, which hasn't been wired into the overlay yet),
boxes the four fiducial marks in red, and paints a banner reporting the
alignment strategy, residual, and accept/reject status. Always available,
independent of whether alignment was accepted - showing you *why* a
rejected sheet was rejected is the point.

## `engine.py`: the orchestrator

`Engine` is intentionally thin - it does not decide anything itself, it
just calls the stages in order:

```python
engine = Engine.from_templates("templates/")
result  = engine.debug("scan.jpg", "ttm_90_v1")  # → DebugResult: overlay image + alignment + raw measurements
result  = engine.read("scan.jpg", "ttm_90_v1")   # → SheetResult: decoded fields + status + confidence + warnings
```

Both share a private `_extract()` that runs Preprocess → Align → Sample
once; `debug()` hands the result to the annotator, `read()` hands it to
`decide_template()`. Neither ever raises on a badly-aligned sheet - that's
reported via `alignment.accepted`, so the caller can always see why.

## `api.py`: the local test service

A thin FastAPI wrapper - every route just calls `Engine`. Template
discovery happens once at import time from `OMR_TEMPLATES_DIR` (default:
`templates/`, relative to cwd).

| Route | Returns |
|---|---|
| `GET /health` | `{"status": "ok"}` |
| `GET /templates` | loaded templates, field/bubble counts |
| `GET /` | an upload form |
| `POST /debug` | the annotated overlay PNG |
| `POST /read` | decoded values as JSON (`{field: {value, status, confidence}}`), the shape meant for sending to another service |

Every `/debug` and `/read` call logs the full result (`/read` additionally
logs the complete `SheetResult`, not just the lean response) to both the
console and `logs/omr.log` (configurable via `OMR_LOG_DIR`), so nothing
has to be captured by hand to inspect it later.

## Worked example: the calibration bug

This is worth reading end-to-end once, because it's the best illustration
of why the architecture looks the way it does.

A real scan of a filled sheet came back with **every field** returning
`MULTIPLE` at ~0.006 confidence. Direct measurement (not guesswork) showed
the median bubble - across all 1856, filled or not - read 0.68 "fill
ratio", with 98% reading above 0.5. The cause: `ttm_90_v1`'s bubbles are
solid-filled discs of a cyan drop-out colour (`generate_omr_sheet.py`:
`circle(..., fill=1)`), and in the **red** channel, that printed cyan is
nearly as dark as pen ink - there's no threshold that separates "printed,
unmarked" from "printed, marked" on a single fixed cutoff, because the
print itself already looks "filled".

Two independent fixes, both verified by direct pixel measurement on the
real scan rather than assumed:

1. **Channel**: green (or blue) shows a genuinely bimodal population -
   ~131 dark bubbles cleanly separated from ~1725 bright ones, matching
   the true ~7% mark rate. Red doesn't; its distribution is a single
   smeared cluster.
2. **Calibration**: even in green, "blank" is a nonzero baseline (~0.15,
   not 0) because the print itself isn't pure white. `accept_threshold`
   needs to be compared against *this sheet's own* blank/marked split,
   not a fixed constant that happened to work on a different scan or a
   different sheet design.

The regression-test angle: `tests/conftest.py`'s synthetic scan generator
used to leave unmarked bubbles as bare white paper, which structurally
cannot exercise this bug (there's no printed disc to confuse the scorer).
It now draws every bubble as a solid-filled disc, matching the real
sheet, specifically so this class of bug gets caught by CI rather than by
a real photo months later.

## Directory layout

```
src/omr/
  models.py              Template contract + pipeline I/O, all pydantic
  registry.py             generic Registry[T]
  engine.py               Engine.debug() / Engine.read() - the orchestrator
  api.py                  local FastAPI test service
  templates/loader.py     discovery, schema validation, version gating
  pipeline/
    preprocess.py         channel_select, adaptive_threshold, otsu_threshold, despeckle
    align/
      corner_fiducials.py the one implemented alignment strategy
    sample.py             per-bubble measurement
    decide/
      calibration.py      per-sheet blank/marked population calibration
      common.py           decide_group(), aggregate_field() - shared by every field type
      single_choice.py, answers.py, digit_grid.py, letter_grid.py
  export/
    annotate.py           debug overlay PNG
templates/
  ttm_90_v1.json           the one real template (1856 bubbles, 12 fields)
legacy/
  generate_omr_sheet.py    the original ReportLab generator (verbatim)
  run_headless.py          runs it without needing real fonts, to regenerate omr_template.json
  convert_to_template.py   legacy JSON → templates/ttm_90_v1.json (stopgap; see Status)
tests/
  conftest.py              minimal_template_dict fixture, render_synthetic_scan()
  test_*.py                one file per module, plus integration tests
    (test_pipeline_smoke.py, test_engine_read.py, test_api.py)
```

## Extending it

**A new preprocessing step**: write `(image, params) -> image` in
`pipeline/preprocess.py`, decorate with `@PREPROCESS.register("name")`.
Reference it from a template's `preprocess` list.

**A new alignment strategy**: new file in `pipeline/align/`, decorated
with `@ALIGN.register("name")`, signature
`(binary_image, template) -> (AlignmentResult, homography | None)`.
Import it from `pipeline/align/__init__.py` so the decorator runs.

**A new field type**: new file in `pipeline/decide/`, decorated with
`@DECIDE.register("name")`, signature
`(field_name, FieldSpec, list[MarkMeasurement], SheetCalibration | None) -> FieldResult`.
Group by `group_key` with `group_measurements()` /
`ordered_group_keys()`, decide each group with `decide_group()`, assemble
however that type's value should look, roll up status/confidence with
`aggregate_field()`. Import it from `pipeline/decide/__init__.py`.

**A new sheet**: write a template JSON (or, once the authoring module
exists, a `configs/*.py` that generates both the PDF and the template
together). No code change required if it only uses field types that
already exist.

## Tech stack

Python 3.11+, `opencv-python-headless`, `numpy`, `pydantic` v2, `fastapi`
+ `uvicorn` (local test service), `reportlab` (legacy generator),
`pytest` + `pytest-cov`, `mypy --strict`. `httpx` is a dev-only dependency
(FastAPI's `TestClient`).
