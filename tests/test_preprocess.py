from __future__ import annotations

import numpy as np
import pytest

from omr.models import PreprocessStep
from omr.pipeline.preprocess import (
    adaptive_threshold,
    channel_select,
    despeckle,
    otsu_threshold,
    run_preprocess,
)


def _color_image() -> np.ndarray:
    img = np.zeros((20, 20, 3), dtype=np.uint8)
    img[:, :, 0] = 10  # blue
    img[:, :, 1] = 20  # green
    img[:, :, 2] = 30  # red
    return img


@pytest.mark.parametrize(
    "channel,expected_value",
    [("blue", 10), ("green", 20), ("red", 30)],
)
def test_channel_select_picks_the_right_plane(channel: str, expected_value: int) -> None:
    result = channel_select(_color_image(), {"channel": channel})
    assert result.ndim == 2
    assert (result == expected_value).all()


def test_channel_select_gray_and_saturation_produce_single_channel() -> None:
    img = _color_image()
    gray = channel_select(img, {"channel": "gray"})
    saturation = channel_select(img, {"channel": "saturation"})
    assert gray.ndim == 2
    assert saturation.ndim == 2


def test_channel_select_passes_through_already_single_channel_image() -> None:
    gray_img = np.full((10, 10), 128, dtype=np.uint8)
    result = channel_select(gray_img, {"channel": "red"})
    assert result is gray_img


def test_channel_select_unknown_channel_raises() -> None:
    with pytest.raises(ValueError, match="unknown channel"):
        channel_select(_color_image(), {"channel": "infrared"})


def test_adaptive_threshold_produces_binary_image() -> None:
    img = np.full((41, 41), 200, dtype=np.uint8)
    img[15:25, 15:25] = 10
    result = adaptive_threshold(img, {})
    assert set(np.unique(result)).issubset({0, 255})


def test_adaptive_threshold_evens_out_a_zero_block_size() -> None:
    img = np.full((21, 21), 200, dtype=np.uint8)
    result = adaptive_threshold(img, {"block_size": 0})
    assert set(np.unique(result)).issubset({0, 255})


def test_otsu_threshold_produces_binary_image() -> None:
    img = np.zeros((20, 20), dtype=np.uint8)
    img[:10, :] = 255
    result = otsu_threshold(img, {})
    assert set(np.unique(result)).issubset({0, 255})


def test_despeckle_removes_isolated_pixel() -> None:
    img = np.zeros((20, 20), dtype=np.uint8)
    img[5, 5] = 255  # isolated speck
    img[10:15, 10:15] = 255  # a real blob
    result = despeckle(img, {"kernel_size": 3})
    assert result[5, 5] == 0
    assert result[12, 12] == 255


def test_run_preprocess_traces_every_step() -> None:
    img = _color_image()
    steps = [
        PreprocessStep(name="channel_select", params={"channel": "red"}),
        PreprocessStep(name="adaptive_threshold", params={}),
    ]
    trace = run_preprocess(img, steps)
    assert [name for name, _ in trace] == ["input", "channel_select", "adaptive_threshold"]
    assert trace[0][1] is img
