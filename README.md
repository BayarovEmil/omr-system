# OMR Engine

You take a photo of a filled-in answer sheet. This turns it into data:
which bubbles were marked, for every question.

It works on more than one sheet design. Adding a new one is just adding a
file — no new code.

## The problem, in one sentence

A person fills in bubbles on paper. You need that translated into
answers — automatically, correctly, and in a way you can actually trust.

## The one idea everything else follows from

Most bubble-sheet readers are built for one specific sheet. This one
isn't.

A **template** is a small file that describes a sheet: its page size,
where its bubbles are, what each bubble means. The reading code never
mentions a specific exam, a specific question count, or a specific
layout. It only reads templates.

```
  new exam design            new template file
        │                           │
        ▼                           ▼
  "different sheet"   →    "same code, different data"
```

That's why this project already reads two completely different sheets —
**Asagi Sinifler** and **Buraxilis Imtahani** — without a single `if this
sheet then...` anywhere in the code.

## How a photo becomes an answer

```mermaid
flowchart LR
    A["📷 photo"] --> B["Preprocess<br/>clean up the image"]
    B --> C["Align<br/>find the sheet & straighten it"]
    C --> D["Sample<br/>measure every bubble"]
    D --> E["Decide<br/>turn marks into answers"]
    E --> F["📄 result + confidence"]
```

**Preprocess** — cleans the photo up. Picks the right color channel and
turns it into a simple black-and-white image, so a mark stands out.

**Align** — finds the sheet inside the photo and straightens it out, no
matter how it was held, cropped, or angled. Explained below — this is the
part that makes everything else possible.

**Sample** — measures every bubble the template says should be there.
Nothing clever here on purpose: just "how dark is this small circle".

**Decide** — turns those measurements into actual answers, per question,
with a confidence attached to each one. Explained further below.

**Score / Export** aren't built yet — see [Status](#status).

## Finding the sheet: four squares in the corners

Every sheet is printed with a solid black square near each of its four
corners.

```
 ■ ───────────────────────── ■
 │                             │
 │      ○ ○ ○ ○ ○              │
 │      ○ ● ○ ○ ○   ← answers  │
 │      ○ ○ ○ ● ○              │
 │                             │
 ■ ───────────────────────── ■
```

The engine's first job on any photo is: **find those four squares.** Once
it has them, it knows exactly how the photo needs to be un-rotated,
un-skewed, and resized to match the sheet's true layout — the same way a
scanner aligns a page. Every bubble's position is then just a lookup.

This has to work even when the photo isn't perfect: held at an angle,
photographed too close or too far, with a messy background. So the
squares aren't found by "biggest dark shape near this corner" — they're
found by checking which four dark, square-shaped marks *fit together into
a rectangle*, wherever in the photo that rectangle happens to be. A
stray dark object elsewhere in the photo doesn't fit that pattern, so it
gets ignored.

If the four squares can't be found with confidence, the sheet is
rejected outright — with a clear reason — rather than silently guessing.

## Why "blank" isn't just "white"

A printed bubble isn't pure white paper, even before anyone marks it —
the print itself has some color. So the engine can't just ask "is this
bubble dark?" — every bubble would answer yes.

Instead, for every single sheet, it looks at *all* the bubbles on that
one page and asks a simpler question: **which ones are darker than the
rest?** That naturally separates the handful of true marks from the
hundreds of unmarked ones — even if lighting, camera, or print color
varies from scan to scan.

## Confidence, not just an answer

Every decoded answer comes with a status, not just a value:

| Status | Meaning |
|---|---|
| `OK` | Clearly marked, no ambiguity |
| `BLANK` | Nothing marked |
| `MULTIPLE` | More than one bubble looks deliberately marked |
| `LOW_CONFIDENCE` | A mark exists, but it's faint or uncertain |
| `ERASURE_SUSPECTED` | Looks like something was marked, then scribbled out |

Nothing gets silently guessed. If a question — or a whole sheet — looks
wrong, that's reported explicitly, so a human can go look at it.

## No AI or machine learning involved

Every decision above comes from plain image measurements and classical
statistics — not a trained model. Same input, same output, every time,
with a reason attached to every judgment call. See `HOW_IT_WORKS.md` for
the longer version of that answer.

## Try it yourself

```powershell
cd C:\course\omr-system
.\.venv\Scripts\Activate.ps1
pytest -q --cov=omr --cov-report=term-missing
mypy --strict src\omr
uvicorn omr.api:app --reload     # → http://127.0.0.1:8000
```

Open that URL, pick a template, upload a photo, and either see the
decoded answers as JSON, see a debug image with every bubble circled, or
download that template's blank answer card as a printable image.

## Status

**Built:** the full pipeline above (Preprocess, Align, Sample, Decide),
two real answer sheets, a debug overlay, a printable blank-card export,
and a local web service to try it through.

**Not built yet:** applying an answer key to produce a grade, batch
export to JSON/CSV, a human review queue, and a command-line tool.

## Built with

Python, [OpenCV](https://opencv.org/) (image processing),
[Pydantic](https://docs.pydantic.dev/) (template validation),
[FastAPI](https://fastapi.tiangolo.com/) (the local web service),
[Pillow](https://python-pillow.org/) (blank answer-card images), and
`pytest` / `mypy --strict` for tests and type-checking.

## Want more detail?

- `HOW_IT_WORKS.md` — the same explanation as above, in more depth.
- `CLAUDE.md` — the technical reference: exact module layout, algorithms,
  and how to extend the engine with a new sheet, field type, or strategy.
