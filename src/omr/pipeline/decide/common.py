"""Shared per-group decision logic used by every field-type decoder.

Decision is relative, not absolute, in two senses: a group's own
winner/runner-up scores drive the outcome (not one global cutoff), and the
scores themselves are calibrated against the sheet's own blank/marked
population (see calibration.py) rather than assuming a raw intensity of 0
means blank - it usually doesn't, on a sheet printed with a solid
drop-out-colour bubble fill.
"""

from __future__ import annotations

from omr.models import DecisionConfig, DecisionStatus, GroupResult, MarkMeasurement
from omr.pipeline.decide.calibration import IDENTITY_CALIBRATION, SheetCalibration

# How "filled" a runner-up needs to be (as a point between accept_threshold
# and fully-filled) before two simultaneously-dark bubbles are called
# MULTIPLE rather than ERASURE_SUSPECTED (one clear mark plus a lighter,
# partially-erased second smudge).
_DELIBERATE_MARK_FRACTION = 0.5

_SEVERITY = {
    DecisionStatus.OK: 0,
    DecisionStatus.LOW_CONFIDENCE: 1,
    DecisionStatus.ERASURE_SUSPECTED: 2,
    DecisionStatus.MULTIPLE: 3,
}


def decide_group(
    group_key: str,
    measurements: list[MarkMeasurement],
    decision: DecisionConfig,
    calibration: SheetCalibration | None = None,
) -> GroupResult:
    """OK / BLANK / MULTIPLE / LOW_CONFIDENCE / ERASURE_SUSPECTED for one
    group (one question, one grid column, ...), from its own bubbles only.

    Scoring uses each bubble's ``mean_intensity``, normalized against the
    sheet's calibrated blank/marked levels (identity - i.e. raw
    mean_intensity, unchanged - if no calibration is given). ``fill_ratio``
    is still reported on the result for transparency, but is not what the
    decision is based on: it comes from a per-pixel local threshold that
    cannot by itself distinguish printed bubble fill from ink.
    """
    if not measurements:
        return GroupResult(
            group_key=group_key, value=None, status=DecisionStatus.BLANK, confidence=1.0
        )

    cal = calibration or IDENTITY_CALIBRATION
    ranked = sorted(measurements, key=lambda m: cal.normalize(m.mean_intensity), reverse=True)
    winner = ranked[0]
    winner_score = cal.normalize(winner.mean_intensity)
    runner_up = ranked[1] if len(ranked) > 1 else None
    runner_up_score = cal.normalize(runner_up.mean_intensity) if runner_up else 0.0
    runner_up_fill = runner_up.fill_ratio if runner_up else 0.0
    accept = decision.accept_threshold

    if winner_score <= accept:
        confidence = 1.0 - min(max(winner_score, 0.0) / accept, 1.0) if accept > 0 else 1.0
        return GroupResult(
            group_key=group_key,
            value=None,
            status=DecisionStatus.BLANK,
            confidence=round(confidence, 4),
            winner_fill=winner.fill_ratio,
            runner_up_fill=runner_up_fill,
            measurements=ranked,
        )

    # Relative margin: the winner-runner_up gap as a fraction of the
    # winner's own (calibrated) darkness, so a light-handed sheet and a
    # heavy-handed one are judged on the same relative scale.
    margin = (winner_score - runner_up_score) / winner_score if winner_score else 0.0
    deliberate_level = accept + (1 - accept) * _DELIBERATE_MARK_FRACTION

    if margin <= decision.margin_threshold:
        if runner_up_score > accept:
            status = (
                DecisionStatus.MULTIPLE
                if runner_up_score >= deliberate_level
                else DecisionStatus.ERASURE_SUSPECTED
            )
            value = None
        else:
            status = DecisionStatus.LOW_CONFIDENCE
            value = winner.value
        return GroupResult(
            group_key=group_key,
            value=value,
            status=status,
            confidence=round(max(margin, 0.0), 4),
            winner_fill=winner.fill_ratio,
            runner_up_fill=runner_up_fill,
            measurements=ranked,
        )

    return GroupResult(
        group_key=group_key,
        value=winner.value,
        status=DecisionStatus.OK,
        confidence=round(min(max(margin, 0.0), 1.0), 4),
        winner_fill=winner.fill_ratio,
        runner_up_fill=runner_up_fill,
        measurements=ranked,
    )


def group_measurements(measurements: list[MarkMeasurement]) -> dict[str, list[MarkMeasurement]]:
    by_group: dict[str, list[MarkMeasurement]] = {}
    for m in measurements:
        by_group.setdefault(m.group_key, []).append(m)
    return by_group


def _natural_key(key: str) -> tuple[int, str]:
    stripped = key.lstrip("-")
    return (0, f"{int(key):020d}") if stripped.isdigit() else (1, key)


def ordered_group_keys(
    field_group_order: list[str] | None, by_group: dict[str, list[MarkMeasurement]]
) -> list[str]:
    if field_group_order is not None:
        return field_group_order
    return sorted(by_group, key=_natural_key)


def aggregate_field(groups: list[GroupResult]) -> tuple[DecisionStatus, float]:
    """Roll many GroupResults up into one field-level status/confidence.

    A BLANK group isn't inherently bad - skipped questions and shorter
    names/ID numbers are normal - so it's excluded from "what's the worst
    thing here" unless *every* group is blank, in which case the field
    itself is genuinely empty and that's worth surfacing as BLANK.
    """
    if not groups:
        return DecisionStatus.BLANK, 1.0
    non_blank = [g for g in groups if g.status != DecisionStatus.BLANK]
    if not non_blank:
        return DecisionStatus.BLANK, round(sum(g.confidence for g in groups) / len(groups), 4)
    worst = max(non_blank, key=lambda g: _SEVERITY[g.status])
    status = worst.status if _SEVERITY[worst.status] > 0 else DecisionStatus.OK
    confidence = round(sum(g.confidence for g in non_blank) / len(non_blank), 4)
    return status, confidence
