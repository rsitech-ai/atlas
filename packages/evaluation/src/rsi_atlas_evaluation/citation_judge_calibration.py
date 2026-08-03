"""Offline shadow-only calibration for citation entailment judge predictions."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from pydantic import TypeAdapter
from rsi_atlas_contracts import (
    CitationEntailmentLabel,
    CitationJudgeBiasAxis,
    CitationJudgeBiasMetrics,
    CitationJudgeCalibrationDataset,
    CitationJudgeCalibrationExample,
    CitationJudgeCalibrationOutcome,
    CitationJudgeCalibrationResult,
    CitationJudgeLabelMetrics,
    CitationJudgePrediction,
    DatasetSplit,
    citation_judge_calibration_result_hash,
    citation_judge_prediction_hash,
)

from rsi_atlas_evaluation.errors import CitationJudgeCalibrationLoadError

_MINIMUM_OWNER_SEALED_EXAMPLES = 100
_REQUIRED_SPLITS = frozenset(
    {DatasetSplit.CALIBRATION, DatasetSplit.ADVERSARIAL, DatasetSplit.HOLDOUT}
)
_RATE_QUANTUM = Decimal("0.000000000001")
_WILSON_Z = Decimal("1.95996398454")
_MAX_DATASET_BYTES = 64 * 1024 * 1024
_MAX_PREDICTIONS_BYTES = 16 * 1024 * 1024


def _read_bounded(path: Path, *, limit: int, kind: str) -> bytes:
    try:
        with path.open("rb") as handle:
            payload = handle.read(limit + 1)
    except OSError as error:
        raise CitationJudgeCalibrationLoadError(f"cannot read {kind}: {path}") from error
    if len(payload) > limit:
        raise CitationJudgeCalibrationLoadError(f"{kind} exceeds bounded file size")
    return payload


def load_citation_judge_calibration_dataset(
    path: Path,
) -> CitationJudgeCalibrationDataset:
    payload = _read_bounded(path, limit=_MAX_DATASET_BYTES, kind="calibration dataset")
    try:
        dataset = CitationJudgeCalibrationDataset.model_validate_json(payload)
    except ValueError as error:
        raise CitationJudgeCalibrationLoadError("invalid dataset json") from error
    if dataset.owner_seal_hash is None:
        raise CitationJudgeCalibrationLoadError("calibration dataset has no owner seal")
    return dataset


def load_citation_judge_predictions(path: Path) -> tuple[CitationJudgePrediction, ...]:
    payload = _read_bounded(path, limit=_MAX_PREDICTIONS_BYTES, kind="judge predictions")
    try:
        predictions = TypeAdapter(tuple[CitationJudgePrediction, ...]).validate_json(payload)
    except ValueError as error:
        raise CitationJudgeCalibrationLoadError("invalid predictions json") from error
    if not predictions:
        raise CitationJudgeCalibrationLoadError("at least one prediction is required")
    return predictions


def _format_rate(value: Decimal) -> str:
    bounded = min(Decimal(1), max(Decimal(0), value))
    rendered = bounded.quantize(_RATE_QUANTUM, rounding=ROUND_HALF_UP)
    return format(rendered, "f").rstrip("0").rstrip(".") or "0"


def _rate(numerator: int, denominator: int) -> str:
    if denominator == 0:
        return "0"
    return _format_rate(Decimal(numerator) / Decimal(denominator))


def _wilson_bounds(numerator: int, denominator: int) -> tuple[str, str]:
    if denominator == 0:
        return "0", "0"
    count = Decimal(denominator)
    proportion = Decimal(numerator) / count
    z_squared = _WILSON_Z * _WILSON_Z
    denominator_term = Decimal(1) + (z_squared / count)
    center = (proportion + (z_squared / (Decimal(2) * count))) / denominator_term
    margin = (
        _WILSON_Z
        * (
            (
                (proportion * (Decimal(1) - proportion) / count)
                + (z_squared / (Decimal(4) * count * count))
            ).sqrt()
        )
        / denominator_term
    )
    return _format_rate(center - margin), _format_rate(center + margin)


def _label_metrics(
    *,
    expected_by_id: dict[str, CitationJudgeCalibrationExample],
    predictions: tuple[CitationJudgePrediction, ...],
) -> tuple[CitationJudgeLabelMetrics, ...]:
    metrics: list[CitationJudgeLabelMetrics] = []
    for label in CitationEntailmentLabel:
        expected_count = sum(
            1
            for prediction in predictions
            if expected_by_id[prediction.example_id].expected_label is label
        )
        predicted_count = sum(1 for prediction in predictions if prediction.label is label)
        true_positive_count = sum(
            1
            for prediction in predictions
            if prediction.label is label
            and expected_by_id[prediction.example_id].expected_label is label
        )
        metrics.append(
            CitationJudgeLabelMetrics(
                label=label,
                expected_count=expected_count,
                predicted_count=predicted_count,
                true_positive_count=true_positive_count,
                precision=_rate(true_positive_count, predicted_count),
                recall=_rate(true_positive_count, expected_count),
            )
        )
    return tuple(metrics)


def _bias_metrics(
    *,
    dataset: CitationJudgeCalibrationDataset,
    predictions: tuple[CitationJudgePrediction, ...],
) -> tuple[CitationJudgeBiasMetrics, ...]:
    prediction_by_key = {(item.example_id, item.repetition): item.label for item in predictions}
    pair_examples: dict[
        tuple[CitationJudgeBiasAxis, str],
        list[CitationJudgeCalibrationExample],
    ] = defaultdict(list)
    for example in dataset.examples:
        if example.bias_axis is not None and example.bias_pair_id is not None:
            pair_examples[(example.bias_axis, example.bias_pair_id)].append(example)
    metrics: list[CitationJudgeBiasMetrics] = []
    for axis in CitationJudgeBiasAxis:
        comparison_count = 0
        disagreement_count = 0
        for (pair_axis, _), examples in pair_examples.items():
            if pair_axis is not axis:
                continue
            first, second = examples
            repetitions = {
                item.repetition for item in predictions if item.example_id == first.example_id
            } & {item.repetition for item in predictions if item.example_id == second.example_id}
            for repetition in repetitions:
                comparison_count += 1
                disagreement_count += (
                    prediction_by_key[(first.example_id, repetition)]
                    is not prediction_by_key[(second.example_id, repetition)]
                )
        metrics.append(
            CitationJudgeBiasMetrics(
                axis=axis,
                pair_count=comparison_count,
                disagreement_rate=_rate(disagreement_count, comparison_count),
            )
        )
    return tuple(metrics)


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
            agreement_ci_low="0",
            agreement_ci_high="0",
            false_acceptance_ci_high="0",
            label_metrics=tuple(
                CitationJudgeLabelMetrics(
                    label=label,
                    expected_count=0,
                    predicted_count=0,
                    true_positive_count=0,
                    precision="0",
                    recall="0",
                )
                for label in CitationEntailmentLabel
            ),
            bias_metrics=tuple(
                CitationJudgeBiasMetrics(
                    axis=axis,
                    pair_count=0,
                    disagreement_rate="0",
                )
                for axis in CitationJudgeBiasAxis
            ),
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
    agreement_ci_low, agreement_ci_high = _wilson_bounds(
        agreement_count,
        len(frozen_predictions),
    )
    _, false_acceptance_ci_high = _wilson_bounds(
        false_acceptance_count,
        false_acceptance_denominator,
    )
    label_metrics = _label_metrics(
        expected_by_id=expected_by_id,
        predictions=frozen_predictions,
    )
    bias_metrics = _bias_metrics(dataset=frozen_dataset, predictions=frozen_predictions)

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
    for metric in bias_metrics:
        if metric.pair_count > 0 and Decimal(metric.disagreement_rate) > Decimal("0.05"):
            reasons.append(f"{metric.axis.value}_bias_above_shadow_policy")
            outcome = CitationJudgeCalibrationOutcome.REJECT
    if any(item.pair_count == 0 for item in bias_metrics):
        reasons.append("incomplete_bias_pair_coverage")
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
        agreement_ci_low=agreement_ci_low,
        agreement_ci_high=agreement_ci_high,
        false_acceptance_ci_high=false_acceptance_ci_high,
        label_metrics=label_metrics,
        bias_metrics=bias_metrics,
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
    agreement_ci_low: str,
    agreement_ci_high: str,
    false_acceptance_ci_high: str,
    label_metrics: tuple[CitationJudgeLabelMetrics, ...],
    bias_metrics: tuple[CitationJudgeBiasMetrics, ...],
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
        agreement_ci_low=agreement_ci_low,
        agreement_ci_high=agreement_ci_high,
        false_acceptance_ci_high=false_acceptance_ci_high,
        label_metrics=label_metrics,
        bias_metrics=bias_metrics,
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
        agreement_ci_low=agreement_ci_low,
        agreement_ci_high=agreement_ci_high,
        false_acceptance_ci_high=false_acceptance_ci_high,
        label_metrics=label_metrics,
        bias_metrics=bias_metrics,
        outcome=outcome,
        shadow_only=True,
        reasons=reasons,
        evaluated_at=evaluated_at,
    )


__all__ = [
    "evaluate_citation_judge_calibration",
    "load_citation_judge_calibration_dataset",
    "load_citation_judge_predictions",
]
