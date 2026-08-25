"""Registered preprocessing steps.

Each step is a plain function ``(image, params) -> image``. What steps exist
and in what order is entirely driven by the template's ``preprocess`` list -
nothing here knows which sheet it's running for.
"""

from __future__ import annotations

from typing import Any, Callable

import cv2
import numpy as np
import numpy.typing as npt

from omr.models import PreprocessStep
from omr.registry import Registry

Image = npt.NDArray[Any]
PreprocessFn = Callable[[Image, dict[str, Any]], Image]

PREPROCESS: Registry[PreprocessFn] = Registry("preprocess step")


@PREPROCESS.register("channel_select")
def channel_select(image: Image, params: dict[str, Any]) -> Image:
    """Reduce a colour scan to one channel. ``red`` is the recommended
    choice for sheets printed in a cyan drop-out colour: printing nearly
    vanishes in the red channel, leaving only the pen mark."""
    if image.ndim == 2:
        return image

    channel = params.get("channel", "gray")
    if channel == "blue":
        result = image[:, :, 0]
    elif channel == "green":
        result = image[:, :, 1]
    elif channel == "red":
        result = image[:, :, 2]
    elif channel == "gray":
        result = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    elif channel == "saturation":
        result = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)[:, :, 1]
    else:
        raise ValueError(f"channel_select: unknown channel '{channel}'")
    return np.ascontiguousarray(result)


@PREPROCESS.register("adaptive_threshold")
def adaptive_threshold(image: Image, params: dict[str, Any]) -> Image:
    """Binarize with a locally adaptive threshold. Output is 255 where a
    mark is present, 0 elsewhere, tolerant of uneven scan illumination."""
    block_size = int(params.get("block_size", 35))
    if block_size % 2 == 0:
        block_size += 1
    block_size = max(block_size, 3)
    c = float(params.get("C", 10))
    return cv2.adaptiveThreshold(
        image, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, block_size, c
    )


@PREPROCESS.register("otsu_threshold")
def otsu_threshold(image: Image, params: dict[str, Any]) -> Image:
    """Binarize with a single global Otsu threshold."""
    _, result = cv2.threshold(image, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    return result


@PREPROCESS.register("despeckle")
def despeckle(image: Image, params: dict[str, Any]) -> Image:
    """Morphological open to remove isolated dust-speck pixels."""
    kernel_size = int(params.get("kernel_size", 3))
    kernel = np.ones((kernel_size, kernel_size), np.uint8)
    return cv2.morphologyEx(image, cv2.MORPH_OPEN, kernel)


def run_preprocess(image: Image, steps: list[PreprocessStep]) -> list[tuple[str, Image]]:
    """Run the ordered step list, returning every intermediate result keyed
    by step name (with the original input as the first entry, "input")."""
    trace: list[tuple[str, Image]] = [("input", image)]
    current = image
    for step in steps:
        fn = PREPROCESS.get(step.name)
        current = fn(current, step.params)
        trace.append((step.name, current))
    return trace
