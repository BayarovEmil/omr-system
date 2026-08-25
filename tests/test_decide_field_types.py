from __future__ import annotations

from omr.models import DecisionStatus, FieldSpec, MarkMeasurement
from omr.pipeline.decide.answers import decide_answers
from omr.pipeline.decide.digit_grid import decide_digit_grid
from omr.pipeline.decide.letter_grid import decide_letter_grid
from omr.pipeline.decide.single_choice import decide_single_choice


def _m(group_key: str, value: str, fill: float) -> MarkMeasurement:
    return MarkMeasurement(
        group_key=group_key,
        value=value,
        fill_ratio=fill,
        mean_intensity=fill,
        centroid_dx=0.0,
        centroid_dy=0.0,
    )


def _single_choice_field(options: list[str]) -> FieldSpec:
    return FieldSpec.model_validate(
        {
            "type": "single_choice",
            "options": options,
            "bubbles": [
                {"group_key": "0", "value": v, "x": i * 10, "y": 0, "r": 1}
                for i, v in enumerate(options)
            ],
        }
    )


def test_decide_single_choice_returns_the_marked_option() -> None:
    field = _single_choice_field(["A", "B", "C", "D"])
    measurements = [_m("0", "A", 0.05), _m("0", "B", 0.9), _m("0", "C", 0.02), _m("0", "D", 0.03)]
    result = decide_single_choice("variant", field, measurements)
    assert result.field_name == "variant"
    assert result.type == "single_choice"
    assert result.value == "B"
    assert result.status == DecisionStatus.OK


def test_decide_single_choice_blank() -> None:
    field = _single_choice_field(["A", "B"])
    measurements = [_m("0", "A", 0.02), _m("0", "B", 0.01)]
    result = decide_single_choice("variant", field, measurements)
    assert result.value is None
    assert result.status == DecisionStatus.BLANK


def _answers_field(n_questions: int, options: list[str]) -> FieldSpec:
    return FieldSpec.model_validate(
        {
            "type": "answers",
            "options": options,
            "group_order": [str(i) for i in range(1, n_questions + 1)],
            "bubbles": [
                {"group_key": str(q), "value": v, "x": q * 10, "y": i, "r": 1}
                for q in range(1, n_questions + 1)
                for i, v in enumerate(options)
            ],
        }
    )


def test_decide_answers_assembles_per_question_dict_in_order() -> None:
    field = _answers_field(3, ["A", "B", "C"])
    measurements = [
        _m("1", "A", 0.9), _m("1", "B", 0.05), _m("1", "C", 0.02),
        _m("2", "A", 0.02), _m("2", "B", 0.9), _m("2", "C", 0.03),
        # question 3 left entirely blank
        _m("3", "A", 0.01), _m("3", "B", 0.02), _m("3", "C", 0.01),
    ]
    result = decide_answers("suallar", field, measurements)
    assert result.value == {"1": "A", "2": "B", "3": None}
    assert list(result.value) == ["1", "2", "3"]
    # one blank among mostly-OK questions shouldn't drag the field to BLANK
    assert result.status == DecisionStatus.OK


def test_decide_answers_all_blank_field_is_blank() -> None:
    field = _answers_field(2, ["A", "B"])
    measurements = [
        _m("1", "A", 0.01), _m("1", "B", 0.02),
        _m("2", "A", 0.01), _m("2", "B", 0.02),
    ]
    result = decide_answers("suallar", field, measurements)
    assert result.value == {"1": None, "2": None}
    assert result.status == DecisionStatus.BLANK


def _grid_field(field_type: str, columns: int, options: list[str]) -> FieldSpec:
    return FieldSpec.model_validate(
        {
            "type": field_type,
            "options": options,
            "group_order": [str(c) for c in range(columns)],
            "bubbles": [
                {"group_key": str(c), "value": v, "x": c * 10, "y": i, "r": 1}
                for c in range(columns)
                for i, v in enumerate(options)
            ],
        }
    )


def test_decide_digit_grid_positional_blank_uses_placeholder() -> None:
    field = _grid_field("digit_grid", 3, [str(d) for d in range(10)])
    measurements = [
        _m("0", "0", 0.9), *[_m("0", str(d), 0.02) for d in range(1, 10)],
        # column 1 left blank
        *[_m("1", str(d), 0.02) for d in range(10)],
        _m("2", "5", 0.9), *[_m("2", str(d), 0.02) for d in range(10) if d != 5],
    ]
    result = decide_digit_grid("mekteb", field, measurements)
    assert result.value == "0_5"


def test_decide_letter_grid_trims_only_trailing_blanks() -> None:
    # col0="A", col1=blank (interior - followed by a real letter, must be
    # kept as a placeholder), col2="C", col3=blank (genuinely trailing)
    field = _grid_field("letter_grid", 4, ["A", "B", "C"])
    measurements = [
        _m("0", "A", 0.9), *[_m("0", v, 0.02) for v in ["B", "C"]],
        *[_m("1", v, 0.02) for v in ["A", "B", "C"]],
        _m("2", "C", 0.9), *[_m("2", v, 0.02) for v in ["A", "B"]],
        *[_m("3", v, 0.02) for v in ["A", "B", "C"]],
    ]
    result = decide_letter_grid("ad", field, measurements)
    assert result.value == "A_C"


def test_decide_letter_grid_fully_blank_is_empty_string() -> None:
    field = _grid_field("letter_grid", 3, ["A", "B"])
    measurements = [_m(str(c), v, 0.01) for c in range(3) for v in ["A", "B"]]
    result = decide_letter_grid("ad", field, measurements)
    assert result.value == ""
    assert result.status == DecisionStatus.BLANK
