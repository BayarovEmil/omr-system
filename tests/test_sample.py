from __future__ import annotations

import numpy as np

from omr.models import Bubble
from omr.pipeline.sample import sample_bubble, sample_template


def test_sample_bubble_measures_a_filled_mark() -> None:
    binary = np.zeros((40, 40), dtype=np.uint8)
    binary[10:30, 10:30] = 255
    gray = np.full((40, 40), 255, dtype=np.uint8)
    gray[10:30, 10:30] = 0
    bubble = Bubble(group_key="0", value="A", x=20, y=20, r=15)

    measurement = sample_bubble(gray, binary, bubble)
    assert measurement.fill_ratio > 0.25
    assert measurement.mean_intensity > 0.25
    assert measurement.group_key == "0"
    assert measurement.value == "A"


def test_sample_bubble_out_of_bounds_returns_zeroed_measurement() -> None:
    binary = np.zeros((40, 40), dtype=np.uint8)
    gray = np.full((40, 40), 255, dtype=np.uint8)
    bubble = Bubble(group_key="0", value="A", x=500, y=500, r=10)

    measurement = sample_bubble(gray, binary, bubble)
    assert measurement.fill_ratio == 0.0
    assert measurement.mean_intensity == 0.0
    assert measurement.centroid_dx == 0.0
    assert measurement.centroid_dy == 0.0


def test_sample_bubble_blank_patch_has_zero_centroid_offset() -> None:
    binary = np.zeros((40, 40), dtype=np.uint8)
    gray = np.full((40, 40), 255, dtype=np.uint8)
    bubble = Bubble(group_key="0", value="A", x=20, y=20, r=10)

    measurement = sample_bubble(gray, binary, bubble)
    assert measurement.fill_ratio == 0.0
    assert measurement.centroid_dx == 0.0
    assert measurement.centroid_dy == 0.0


def test_sample_template_covers_every_field(minimal_template_dict) -> None:
    from omr.models import Template

    template = Template.model_validate(minimal_template_dict)
    binary = np.zeros((3508, 2480), dtype=np.uint8)
    gray = np.full((3508, 2480), 255, dtype=np.uint8)

    measurements = sample_template(gray, binary, template)
    assert set(measurements) == set(template.fields)
    for name, field in template.fields.items():
        assert len(measurements[name]) == len(field.bubbles)
