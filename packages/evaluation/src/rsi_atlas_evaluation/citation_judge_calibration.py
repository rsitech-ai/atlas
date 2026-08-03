"""Offline shadow-only calibration for citation entailment judge predictions."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from rsi_atlas_contracts import (
    CitationEntailmentLabel,
    CitationJudgeCalibrationDataset,
    CitationJudgeCalibrationOutcome,
    CitationJudgeCalibrationResult,
    CitationJudgePrediction,
    DatasetSplit,
    citation_judge_calibration_result_hash,
    citation_judge_prediction_hash,
)

_MINIMUM_OWNER_SEALED_EXAMPLES = 100
_REQUIRED_SPLITS = frozenset(
    {DatasetSplit.CALIBRATION, DatasetSplit.ADVERSARIAL, DatasetSplit.HOLDOUT}
)


def _rate(numerator: int, denominator: int) -> str:
    if denominator == 0:
        return "0"
    value = (Decimal(numerator) / Decimal(denominator)).quantize(
        Decimal("0.000000000001"),
        rounding=ROUND_HALF_UP,
    )
    return format(value, "f").rstrip("0").rstrip(".") or "0"


def evaluate_citation_judge_calibration(
    *,
    dataset: CitationJudgeCalibrationDataset,
    predictions: tuple[CitationJudgePrediction, ...],
    deterministic_failure_count: int,
    evaluated_at: datetime,
) -> CitationJudgeCalibrationResult:
    """Score frozen predictions without granting a production or workflow gate."""
    frozen_dataset = CitationJudgeCalibrationDataset.model_validate_json(dataset.model_dump_json())
    if deterministic_failure_count < 0:
        raise ValueError("deterministic_failure_count cannot be negative")
    if deterministic_failure_count > 0:
        return _result(
            dataset=frozen_dataset,
            predictions=(),
            deterministic_failure_count=deterministic_failure_count,
            outcome=CitationJudgeCalibrationOutcome.DETERMINISTIC_BLOCK,
            agreement="0",
            false_acceptance_rate="0",
            false_rejection_rate="0",
            stability_rate="0",
            reasons=("deterministic_failure_precedes_judge",),
            evaluated_at=evaluated_at,
        )
    if frozen_dataset.owner_seal_hash is None:
        raise ValueError("citation judge calibration requires owner-sealed human labels")

    frozen_predictions = tuple(
        sorted(
            (
                CitationJudgePrediction.model_validate_json(item.model_dump_json())
                for item in predictions
            ),
            key=lambda item: (item.example_id, item.repetition),
        )
    )
    expected_by_id = {item.example_id: item for item in frozen_dataset.examples}
    prediction_keys = [(item.example_id, item.repetition) for item in frozen_predictions]
    if len(prediction_keys) != len(set(prediction_keys)):
        raise ValueError("citation judge predictions repeat an example repetition")
    if any(item.example_id not in expected_by_id for item in frozen_predictions):
        raise ValueError("citation judge prediction references unknown example")
    predicted_ids = {item.example_id for item in frozen_predictions}
    missing_ids = set(expected_by_id) - predicted_ids
    if missing_ids:
        raise ValueError("citation judge calibration has a missing prediction")
    identities = {
        (item.model_id, item.model_version, item.prompt_version) for item in frozen_predictions
    }
    if len(identities) != 1:
        raise ValueError("citation judge calibration must freeze one model and prompt")

    agreement_count = 0
    false_acceptance_count = 0
    false_acceptance_denominator = 0
    false_rejection_count = 0
    false_rejection_denominator = 0
    predictions_by_example: dict[str, list[CitationEntailmentLabel]] = defaultdict(list)
    for prediction in frozen_predictions:
        expected = expected_by_id[prediction.example_id].expected_label
        agreement_count += prediction.label is expected
        if expected is CitationEntailmentLabel.FULLY_SUPPORTED:
            false_rejection_denominator += 1
            false_rejection_count += prediction.label is not CitationEntailmentLabel.FULLY_SUPPORTED
        else:
            false_acceptance_denominator += 1
            false_acceptance_count += prediction.label is CitationEntailmentLabel.FULLY_SUPPORTED
        predictions_by_example[prediction.example_id].append(prediction.label)

    stable_count = sum(1 for labels in predictions_by_example.values() if len(set(labels)) == 1)
    agreement = _rate(agreement_count, len(frozen_predictions))
    false_acceptance_rate = _rate(
        false_acceptance_count,
        false_acceptance_denominator,
    )
    false_rejection_rate = _rate(false_rejection_count, false_rejection_denominator)
    stability_rate = _rate(stable_count, len(predictions_by_example))

    reasons: list[str] = []
    outcome = CitationJudgeCalibrationOutcome.CONTINUE_SHADOW
    if Decimal(false_acceptance_rate) > Decimal("0.02"):
        reasons.append("false_acceptance_above_shadow_policy")
        outcome = CitationJudgeCalibrationOutcome.REJECT
    if Decimal(agreement) < Decimal("0.90"):
        reasons.append("agreement_below_shadow_policy")
        outcome = CitationJudgeCalibrationOutcome.REJECT
    if Decimal(stability_rate) < Decimal("0.95"):
        reasons.append("stability_below_shadow_policy")
        outcome = CitationJudgeCalibrationOutcome.REJECT
    splits = {item.split for item in frozen_dataset.examples}
    if (
        len(frozen_dataset.examples) < _MINIMUM_OWNER_SEALED_EXAMPLES
        or not splits >= _REQUIRED_SPLITS
    ):
        reasons.append("insufficient_owner_sealed_breadth")
    if not reasons:
        reasons.append("production_promotion_not_authorized")

    return _result(
        dataset=frozen_dataset,
        predictions=frozen_predictions,
        deterministic_failure_count=0,
        outcome=outcome,
        agreement=agreement,
        false_acceptance_rate=false_acceptance_rate,
        false_rejection_rate=false_rejection_rate,
        stability_rate=stability_rate,
        reasons=tuple(reasons),
        evaluated_at=evaluated_at,
    )


def _result(
    *,
    dataset: CitationJudgeCalibrationDataset,
    predictions: tuple[CitationJudgePrediction, ...],
    deterministic_failure_count: int,
    outcome: CitationJudgeCalibrationOutcome,
    agreement: str,
    false_acceptance_rate: str,
    false_rejection_rate: str,
    stability_rate: str,
    reasons: tuple[str, ...],
    evaluated_at: datetime,
) -> CitationJudgeCalibrationResult:
    prediction_hash = citation_judge_prediction_hash(predictions)
    result_hash = citation_judge_calibration_result_hash(
        dataset_content_hash=dataset.content_hash,
        prediction_hash=prediction_hash,
        deterministic_failure_count=deterministic_failure_count,
        outcome=outcome,
        agreement=agreement,
        false_acceptance_rate=false_acceptance_rate,
        false_rejection_rate=false_rejection_rate,
        stability_rate=stability_rate,
        reasons=reasons,
    )
    identity = (
        (predictions[0].model_id, predictions[0].model_version, predictions[0].prompt_version)
        if predictions
        else (None, None, None)
    )
    return CitationJudgeCalibrationResult(
        result_id=f"citation-judge-calibration:{result_hash}",
        dataset_content_hash=dataset.content_hash,
        prediction_hash=prediction_hash,
        model_id=identity[0],
        model_version=identity[1],
        prompt_version=identity[2],
        deterministic_failure_count=deterministic_failure_count,
        prediction_count=len(predictions),
        agreement=agreement,
        false_acceptance_rate=false_acceptance_rate,
        false_rejection_rate=false_rejection_rate,
        stability_rate=stability_rate,
        outcome=outcome,
        shadow_only=True,
        reasons=reasons,
        evaluated_at=evaluated_at,
    )


__all__ = ["evaluate_citation_judge_calibration"]
