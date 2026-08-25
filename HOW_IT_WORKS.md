# How this works

A plain-language explanation of what this project actually does under the
hood: the technologies involved, whether any AI/ML model is used, and how a
filled-in bubble on a photographed answer sheet becomes a decoded value in
JSON.

## Short answer: no AI, no ML model

There is no neural network, no trained classifier, no OCR model, nothing
that "learns" anything anywhere in this codebase. Every decision the system
makes is a deterministic, hand-written rule over pixel brightness and
geometry - the kind of image processing that's existed since the 1990s
scantron era, done with [OpenCV](https://opencv.org/). Detection is closer
to "measure how dark this small circle is, and compare it to how dark the
other circles on this sheet are" than to anything resembling computer
vision AI.

This is a deliberate design choice, not a limitation nobody got around to
fixing:

- It's **fully explainable**. Every result comes with a numeric confidence
  and a reason string computed from real, inspectable numbers (a residual
  in pixels, a fill ratio, a distance to a decision boundary) - not a
  black-box softmax score.
- It's **deterministic**. The same photo always produces the same result.
  No training data, no model drift, no GPU, no inference latency.
- It's **auditable per sheet type**. Adding a new exam layout means writing
  a JSON description of where the bubbles are - not collecting labeled
  training photos of it.

## Technology stack

| Purpose | Library |
|---|---|
| Image processing (thresholding, contours, geometry, homography) | [OpenCV](https://opencv.org/) (`opencv-python-headless`) |
| Array/matrix math | [NumPy](https://numpy.org/) |
| Template schema + validation | [Pydantic v2](https://docs.pydantic.dev/) |
| Answer sheet PDF generation | [ReportLab](https://www.reportlab.com/) |
| HTTP test service | [FastAPI](https://fastapi.tiangolo.com/) + [Uvicorn](https://www.uvicorn.org/) |
| Tests / type checking | pytest, mypy `--strict` |

That's the entire stack. No PyTorch, no TensorFlow, no ONNX, no cloud
vision API.

## The pipeline

Every scan goes through the same six stages, in order. Each stage is a
plain function: it takes the previous stage's output and the template
(the JSON description of one specific sheet layout) and returns its own
output. Nothing is hardcoded to a specific exam - the template drives all
of it.

```
Preprocess → Align → Sample → Decide → Score → Export
```

### 1. Preprocess - turn a photo into a clean black-and-white mask

The template lists an ordered set of preprocessing steps (`channel_select`,
`adaptive_threshold` or `otsu_threshold`, `despeckle`). For example:

- **`channel_select`**: sheets are printed in a "drop-out" ink colour
  (often cyan) that a scanner/camera's red or green colour channel barely
  sees, while a pen or pencil mark - which absorbs all colours - stays
  dark in every channel. Picking the right channel makes the printed
  bubble outlines nearly disappear while a real mark stays visible.
- **`adaptive_threshold` / `otsu_threshold`**: converts grayscale into a
  strict black/white mask ("mark" vs "not mark"), tolerant of uneven
  lighting across a photographed page.
- **`despeckle`**: a small morphological cleanup that removes stray
  single-pixel noise.

This is why a new sheet type can specify different preprocessing without
touching any code - it's just a different list of steps + parameters in
its template JSON.

### 2. Align - find the sheet's four corner squares and straighten it

Every sheet is printed with four solid black squares, one near each
corner. This stage's whole job is to find those four squares in the photo
and compute the geometric transform (a
[homography](https://en.wikipedia.org/wiki/Homography_(computer_vision)))
that maps the crooked, arbitrarily-framed photo onto the sheet's known,
flat coordinate space - the same space the template's bubble coordinates
are written in. Once that transform is known, "where is bubble X" becomes
a simple lookup, no matter how the photo was taken.

**How the four squares are actually found** (this is the part that took
the most iteration, so it's worth explaining precisely):

1. Every dark blob in the binary mask is considered a fiducial
   *candidate*, but first it has to pass three cheap geometric filters:
   roughly square aspect ratio, a plausible size relative to the page, and
   a "boxy" contour shape - specifically, its outline is approximated with
   [`cv2.approxPolyDP`](https://docs.opencv.org/) and rejected if it
   reduces to more than ~6 vertices. This one filter is what tells a
   printed square apart from a filled-in circular answer bubble: a square
   approximates to about 4 corners at any rotation, a circle approximates
   to many. Without it, every marked answer bubble on the page would also
   look like a fiducial candidate.
2. Among the surviving candidates (usually just a handful), the code
   searches every possible group of 4 and scores each group on how close
   it is to a perfect rectangle (equal diagonals, equal opposite sides)
   and how similar the 4 candidates' sizes are to each other. The
   best-scoring group of 4 wins.
3. This scoring is **relative geometry only** - it never looks at the
   photo's own width/height, and never assumes where on the page the
   sheet "should" be. That's intentional: a fiducial-based system exists
   specifically so a crooked, cropped, or oddly-framed photo still works,
   so the corner-finding logic must not quietly re-introduce an assumption
   about framing. A stray dark object anywhere in the photo (background
   clutter, a shadow, a pen mark) only ever competes to be *one* of the 4
   - it can't distort the choice of the other 3 the way a single global
   "find the widest bounding box" approach can.
4. The matched 4 squares' actual corners (found via each square's rotated
   bounding rectangle, so a tilted photo still yields the right corner
   points) are fed to `cv2.findHomography` together with where the
   template says those 4 corners *should* be. The maximum pixel error
   after applying that transform (the "residual") is compared against the
   template's tolerance; if it's too high, alignment is rejected outright
   rather than silently producing garbage downstream.

### 3. Sample - measure every bubble, uniformly

With the sheet aligned, this stage is intentionally "dumb": for every
bubble the template declares, it crops a small patch centred on that
bubble's known coordinates and measures it - nothing more. It has no idea
what a "question" is or what a "correct answer" is. Two numbers matter
most:

- **`fill_ratio`**: fraction of the patch that's "on" in the binary mask.
- **`mean_intensity`**: how dark the patch is in the raw grayscale image
  (used for calibration - see below).

### 4. Decide - turn raw measurements into values, per field type

Each field in the template has a `type` (`single_choice`, `answers`,
`digit_grid`, `letter_grid`, ...), and a small registered decoder function
handles each type - dispatched by that type string, never by field name or
a chain of `if/elif`. A decoder groups a field's bubbles by question,
finds the one with the strongest mark in each group, and reports one of a
few statuses: `OK`, `BLANK` (nothing dark enough), `MULTIPLE` (more than
one bubble plausibly marked), or `ERASURE_SUSPECTED` (a mark that looks
like it was scribbled out).

**Per-sheet calibration**, not a fixed brightness threshold, is what makes
this reliable in practice. A printed (unmarked) bubble is never pure white
- the drop-out ink still shows up somewhat, and how much depends on the
scanner/camera/lighting of that specific photo. So instead of asking "is
this bubble darker than some fixed number," the system looks at the
`mean_intensity` of *every* bubble on that one sheet, and uses
[Otsu's method](https://en.wikipedia.org/wiki/Otsu%27s_method) (a classic,
non-ML statistical technique that finds the threshold splitting a
brightness distribution into two clusters as cleanly as possible) to find
the natural split between "this sheet's blank bubbles" and "this sheet's
marked bubbles". Every bubble's darkness is then judged relative to that
sheet's own blank/marked levels, not an absolute number. This is also
purely statistical, not a learned model - it runs fresh on every single
scan, using nothing but that scan's own pixels.

### 5. Score / 6. Export

Score (applying an answer key to produce a grade) and structured
JSON/CSV batch export are not yet implemented - see the README's Status
section for what's built versus planned. The API currently returns the
decoded field values and per-field/per-mark confidence directly.

## Confidence, not just answers

Every stage that makes a judgment call attaches numbers a human can check,
not just a final verdict:

- Alignment carries a `residual` (max corner error in pixels) and an
  `accepted` boolean.
- Every decoded field carries a `status` and, for ambiguous cases, enough
  raw measurements to see *why* it was ambiguous.
- A sheet-level sanity check flags scans where an implausibly high
  fraction of all bubbles look "marked" (usually a sign that alignment or
  calibration went wrong) rather than silently returning bad data as if
  it were confident.

## Where a real ML model would slot in, if one were ever added

If handwriting recognition (e.g. reading a hand-written name or ID field,
rather than filled bubbles) were ever needed, that's the one part of an
OMR system that genuinely benefits from a trained model. It isn't built
here, but the architecture leaves room for it: the `Decide` stage's
registry-based, per-field-type dispatch means a hypothetical new field
type like `handwritten_text` could plug in an OCR model as one more
registered decoder, without touching Preprocess, Align, or Sample at all.
Nothing like that is planned right now, and none of the currently
supported field types need one - marked-bubble detection is a
brightness-and-geometry problem, not a recognition problem.
