"""Alignment strategies, registered by the `alignment.strategy` template key."""

from __future__ import annotations

from typing import Any, Callable, Protocol

import numpy.typing as npt

from omr.models import AlignmentResult, Template
from omr.registry import Registry

Image = npt.NDArray[Any]


class AlignFn(Protocol):
    def __call__(self, image: Image, template: Template) -> tuple[AlignmentResult, Image]: ...


ALIGN: Registry[Callable[..., Any]] = Registry("alignment strategy")

# Importing the strategy modules registers them as a side effect.
from omr.pipeline.align import corner_fiducials  # noqa: E402,F401
