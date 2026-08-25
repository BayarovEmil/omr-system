from __future__ import annotations

import pytest
from pydantic import ValidationError

from omr.models import AlignmentSpec, FieldSpec, Template


def test_minimal_template_parses(minimal_template_dict):
    template = Template.model_validate(minimal_template_dict)
    assert template.template_id == "test_sheet_v1"
    assert template.page.width_px == 2480
    assert set(template.fields) == {"variant", "suallar"}
    assert template.fields["variant"].options == ["A", "B", "C", "D"]


def test_unknown_top_level_key_is_rejected(minimal_template_dict):
    minimal_template_dict["totally_unknown_key"] = "surprise"
    with pytest.raises(ValidationError):
        Template.model_validate(minimal_template_dict)


def test_field_with_no_bubbles_is_rejected(minimal_template_dict):
    minimal_template_dict["fields"]["variant"]["bubbles"] = []
    with pytest.raises(ValidationError):
        Template.model_validate(minimal_template_dict)


def test_template_with_no_fields_is_rejected(minimal_template_dict):
    minimal_template_dict["fields"] = {}
    with pytest.raises(ValidationError):
        Template.model_validate(minimal_template_dict)


def test_corner_fiducials_requires_at_least_three_marks(minimal_template_dict):
    minimal_template_dict["alignment"]["marks"] = minimal_template_dict["alignment"]["marks"][:2]
    with pytest.raises(ValidationError):
        Template.model_validate(minimal_template_dict)


def test_group_order_must_cover_all_groups(minimal_template_dict):
    minimal_template_dict["fields"]["suallar"]["group_order"] = ["1"]
    with pytest.raises(ValidationError):
        Template.model_validate(minimal_template_dict)


def test_group_order_covering_all_groups_is_accepted(minimal_template_dict):
    minimal_template_dict["fields"]["suallar"]["group_order"] = ["1", "2"]
    template = Template.model_validate(minimal_template_dict)
    assert template.fields["suallar"].group_order == ["1", "2"]


def test_bubble_requires_positive_radius(minimal_template_dict):
    minimal_template_dict["fields"]["variant"]["bubbles"][0]["r"] = 0
    with pytest.raises(ValidationError):
        Template.model_validate(minimal_template_dict)


def test_decision_config_defaults():
    field = FieldSpec.model_validate(
        {
            "type": "single_choice",
            "bubbles": [{"group_key": "g", "value": "A", "x": 0, "y": 0, "r": 1}],
        }
    )
    assert field.decision.accept_threshold == 0.35
    assert field.decision.margin_threshold == 0.15


def test_alignment_spec_rejects_unknown_field():
    with pytest.raises(ValidationError):
        AlignmentSpec.model_validate({"strategy": "aruco", "surprise": 1})
