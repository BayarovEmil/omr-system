"""Per-sheet population calibration.

On a sheet whose bubbles are printed as a solid drop-out-colour fill (not
an empty outline), the print itself is dark enough that raw intensity
reads well above zero even with no ink at all - "blank" is not zero.
Comparing every bubble against one fixed absolute threshold therefore only
works by coincidence (whatever the printed baseline happens to be, for
whatever channel and scan exposure); it silently breaks the moment any of
those shift.

calibrate_sheet reads the population of every bubble measured on one sheet
and splits it, via Otsu's method over the whole population, into a "blank"
cluster and a "marked" cluster. That yields a blank_level/marked_level
pair specific to *this* sheet and *this* scan - no per-template constant
required - which decide_group then normalizes against instead of assuming
0 means blank.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from omr.models import MarkMeasurement

# Below this many measurements, a population split isn't meaningful (Otsu
# over a handful of points is noise) - fall back to an identity mapping.
_MIN_SAMPLES = 20

# If Otsu's two clusters end up closer together than this (on the 0..1
# mean_intensity scale), don't trust that gap as the normalizing span -
# it's likely Otsu bisecting noise within what is actually one cluster
# (e.g. a sheet with only a couple of true marks against ~1850 blanks that
# are all near-identical). Dividing by that near-zero gap would amplify
# ordinary measurement noise into spurious separation inside an otherwise
# uniformly-blank group, so the *denominator* is floored at this value -
# blank_level/marked_level themselves are still whatever Otsu found.
_MIN_MEANINGFUL_SPAN = 0.05


@dataclass(frozen=True)
class SheetCalibration:
    blank_level: float
    marked_level: float
    cut: float
    marked_fraction: float

    def normalize(self, value: float) -> float:
        span = max(self.marked_level - self.blank_level, _MIN_MEANINGFUL_SPAN)
        return (value - self.blank_level) / span

    @property
    def is_well_separated(self) -> bool:
        """False when blank/marked are too close together to trust as a
        real population split (see _MIN_MEANINGFUL_SPAN) - in that case
        ``marked_fraction`` is not meaningful either: Otsu can end up
        classifying the whole population as "above cut" when there's
        really just one near-uniform cluster plus a couple of outliers."""
        return (self.marked_level - self.blank_level) >= _MIN_MEANINGFUL_SPAN


IDENTITY_CALIBRATION = SheetCalibration(
    blank_level=0.0, marked_level=1.0, cut=0.5, marked_fraction=0.0
)


def calibrate_sheet(measurements: dict[str, list[MarkMeasurement]]) -> SheetCalibration:
    values = np.array(
        [m.mean_intensity for group in measurements.values() for m in group],
        dtype=np.float32,
    )
    if values.size < _MIN_SAMPLES or float(values.max() - values.min()) < 1e-6:
        return IDENTITY_CALIBRATION

    scaled = np.clip(values * 255.0, 0, 255).astype(np.uint8)
    cut_255, _ = cv2.threshold(scaled, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    cut = float(cut_255) / 255.0

    below = values[values < cut]
    above = values[values >= cut]
    blank_level = float(below.mean()) if below.size else float(values.min())
    marked_level = float(above.mean()) if above.size else float(values.max())
    marked_fraction = float(above.size) / float(values.size)

    return SheetCalibration(
        blank_level=blank_level,
        marked_level=marked_level,
        cut=cut,
        marked_fraction=marked_fraction,
    )
