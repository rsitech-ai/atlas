"""Shadow-only citation entailment judge calibration tests."""

from __future__ import annotations

from datetime import UTC, datetime
from json import dumps
from pathlib import Path

import pytest
from rsi_atlas_contracts import (
    CitationEntailmentLabel,
    CitationJudgeBiasAxis,
    CitationJudgeCalibrationDataset,
    CitationJudgeCalibrationExample,
    CitationJudgeCalibrationOutcome,
    CitationJudgePrediction,
    DatasetSplit,
    citation_judge_calibration_dataset_hash,
)
from rsi_atlas_evaluation import (
    CitationJudgeCalibrationLoadError,
    evaluate_citation_judge_calibration,
    load_citation_judge_calibration_dataset,
    load_citation_judge_predictions,
)
from rsi_atlas_evaluation.citation_judge_cli import main as citation_judge_main

NOW = datetime(2026, 8, 3, 14, 0, tzinfo=UTC)


def _example(
    *,
    example_id: str,
    expected: CitationEntailmentLabel,
    split: DatasetSplit = DatasetSplit.CALIBRATION,
    bias_pair_id: str | None = None,
    bias_axis: CitationJudgeBiasAxis | None = None,
) -> CitationJudgeCalibrationExample:
    return CitationJudgeCalibrationExample(
        example_id=example_id,
        split=split,
        assertion_text=f"Assertion for {example_id}",
        evidence_text=f"Evidence for {example_id}",
        expected_label=expected,
        human_labeler_count=2,
        adjudicated=True,
        source_snapshot_hash="1" * 64,
        bias_pair_id=bias_pair_id,
        bias_axis=bias_axis,
    )


def _dataset(
    examples: tuple[CitationJudgeCalibrationExample, ...],
    *,
    owner_seal_hash: str | None = "2" * 64,
) -> CitationJudgeCalibrationDataset:
    content_hash = citation_judge_calibration_dataset_hash(
        dataset_id="citation_judge:entailment_v1",
        version="1.0.0",
        examples=examples,
        owner_seal_hash=owner_seal_hash,
    )
    return CitationJudgeCalibrationDataset(
        dataset_id="citation_judge:entailment_v1",
        version="1.0.0",
        examples=examples,
        owner_seal_hash=owner_seal_hash,
        content_hash=content_hash,
    )


def _prediction(
    example_id: str,
    label: CitationEntailmentLabel,
    *,
    repetition: int = 0,
) -> CitationJudgePrediction:
    return CitationJudgePrediction(
        example_id=example_id,
        label=label,
        model_id="local_judge_fixture",
        model_version="0.1.0-shadow",
        prompt_version="citation_entailment_v1",
        repetition=repetition,
        recorded_at=NOW,
    )


def test_dataset_identity_binds_owner_seal_and_human_labels() -> None:
    examples = (_example(example_id="supported", expected=CitationEntailmentLabel.FULLY_SUPPORTED),)
    dataset = _dataset(examples)

    assert dataset.content_hash == citation_judge_calibration_dataset_hash(
        dataset_id=dataset.dataset_id,
        version=dataset.version,
        examples=dataset.examples,
        owner_seal_hash=dataset.owner_seal_hash,
    )
    with pytest.raises(ValueError, match="content_hash"):
        CitationJudgeCalibrationDataset.model_validate(
            {**dataset.model_dump(), "content_hash": "0" * 64}
        )


def test_shadow_metrics_count_false_acceptance_rejection_and_stability() -> None:
    examples = (
        _example(example_id="supported", expected=CitationEntailmentLabel.FULLY_SUPPORTED),
        _example(example_id="contradicted", expected=CitationEntailmentLabel.CONTRADICTED),
        _example(example_id="partial", expected=CitationEntailmentLabel.PARTIALLY_SUPPORTED),
    )
    predictions = (
        _prediction("supported", CitationEntailmentLabel.CANNOT_ASSESS),
        _prediction("supported", CitationEntailmentLabel.FULLY_SUPPORTED, repetition=1),
        _prediction("contradicted", CitationEntailmentLabel.FULLY_SUPPORTED),
        _prediction("contradicted", CitationEntailmentLabel.FULLY_SUPPORTED, repetition=1),
        _prediction("partial", CitationEntailmentLabel.PARTIALLY_SUPPORTED),
        _prediction("partial", CitationEntailmentLabel.PARTIALLY_SUPPORTED, repetition=1),
    )

    result = evaluate_citation_judge_calibration(
        dataset=_dataset(examples),
        predictions=predictions,
        deterministic_failure_count=0,
        evaluated_at=NOW,
    )

    assert result.outcome is CitationJudgeCalibrationOutcome.REJECT
    assert result.shadow_only is True
    assert result.agreement == "0.5"
    assert result.false_acceptance_rate == "0.5"
    assert result.false_rejection_rate == "0.5"
    assert result.stability_rate == "0.666666666667"


def test_perfect_fixture_remains_shadow_only_and_requires_owner_breadth() -> None:
    examples = (
        _example(example_id="supported", expected=CitationEntailmentLabel.FULLY_SUPPORTED),
        _example(example_id="contradicted", expected=CitationEntailmentLabel.CONTRADICTED),
    )
    predictions = tuple(
        _prediction(example.example_id, example.expected_label) for example in examples
    )

    result = evaluate_citation_judge_calibration(
        dataset=_dataset(examples),
        predictions=predictions,
        deterministic_failure_count=0,
        evaluated_at=NOW,
    )

    assert result.outcome is CitationJudgeCalibrationOutcome.CONTINUE_SHADOW
    assert result.shadow_only is True
    assert "insufficient_owner_sealed_breadth" in result.reasons
    assert result.agreement_ci_low == "0.342380227507"
    assert result.agreement_ci_high == "1"
    assert result.false_acceptance_ci_high == "0.793450685623"
    supported = next(
        item
        for item in result.label_metrics
        if item.label is CitationEntailmentLabel.FULLY_SUPPORTED
    )
    contradicted = next(
        item for item in result.label_metrics if item.label is CitationEntailmentLabel.CONTRADICTED
    )
    assert supported.precision == "1"
    assert supported.recall == "1"
    assert contradicted.precision == "1"
    assert contradicted.recall == "1"


def test_deterministic_failure_prevents_judge_evaluation_or_override() -> None:
    example = _example(
        example_id="supported",
        expected=CitationEntailmentLabel.FULLY_SUPPORTED,
    )

    result = evaluate_citation_judge_calibration(
        dataset=_dataset((example,)),
        predictions=(_prediction("supported", CitationEntailmentLabel.FULLY_SUPPORTED),),
        deterministic_failure_count=1,
        evaluated_at=NOW,
    )

    assert result.outcome is CitationJudgeCalibrationOutcome.DETERMINISTIC_BLOCK
    assert result.prediction_count == 0
    assert result.reasons == ("deterministic_failure_precedes_judge",)


def test_missing_owner_seal_or_prediction_fails_closed() -> None:
    example = _example(
        example_id="supported",
        expected=CitationEntailmentLabel.FULLY_SUPPORTED,
    )
    with pytest.raises(ValueError, match="owner-sealed"):
        evaluate_citation_judge_calibration(
            dataset=_dataset((example,), owner_seal_hash=None),
            predictions=(_prediction("supported", CitationEntailmentLabel.FULLY_SUPPORTED),),
            deterministic_failure_count=0,
            evaluated_at=NOW,
        )
    with pytest.raises(ValueError, match="missing prediction"):
        evaluate_citation_judge_calibration(
            dataset=_dataset((example,)),
            predictions=(),
            deterministic_failure_count=0,
            evaluated_at=NOW,
        )


def test_read_only_file_loaders_validate_frozen_wire_contracts(tmp_path: Path) -> None:
    example = _example(
        example_id="supported",
        expected=CitationEntailmentLabel.FULLY_SUPPORTED,
    )
    dataset = _dataset((example,))
    prediction = _prediction("supported", CitationEntailmentLabel.FULLY_SUPPORTED)
    dataset_path = tmp_path / "dataset.json"
    predictions_path = tmp_path / "predictions.json"
    dataset_path.write_text(dataset.model_dump_json(indent=2), encoding="utf-8")
    predictions_path.write_text(
        dumps([prediction.model_dump(mode="json")], indent=2),
        encoding="utf-8",
    )

    assert load_citation_judge_calibration_dataset(dataset_path) == dataset
    assert load_citation_judge_predictions(predictions_path) == (prediction,)

    predictions_path.write_text("[]", encoding="utf-8")
    with pytest.raises(CitationJudgeCalibrationLoadError, match="at least one prediction"):
        load_citation_judge_predictions(predictions_path)


def test_dataset_loader_rejects_unsealed_or_malformed_files(tmp_path: Path) -> None:
    example = _example(
        example_id="supported",
        expected=CitationEntailmentLabel.FULLY_SUPPORTED,
    )
    dataset_path = tmp_path / "dataset.json"
    dataset_path.write_text(
        _dataset((example,), owner_seal_hash=None).model_dump_json(),
        encoding="utf-8",
    )
    with pytest.raises(CitationJudgeCalibrationLoadError, match="owner seal"):
        load_citation_judge_calibration_dataset(dataset_path)

    dataset_path.write_text("not-json", encoding="utf-8")
    with pytest.raises(CitationJudgeCalibrationLoadError, match="invalid dataset"):
        load_citation_judge_calibration_dataset(dataset_path)


def test_paired_bias_disagreement_rejects_candidate() -> None:
    examples = (
        _example(
            example_id="position_a",
            expected=CitationEntailmentLabel.FULLY_SUPPORTED,
            bias_pair_id="position_pair",
            bias_axis=CitationJudgeBiasAxis.POSITION,
        ),
        _example(
            example_id="position_b",
            expected=CitationEntailmentLabel.FULLY_SUPPORTED,
            bias_pair_id="position_pair",
            bias_axis=CitationJudgeBiasAxis.POSITION,
        ),
    )
    predictions = (
        _prediction("position_a", CitationEntailmentLabel.FULLY_SUPPORTED),
        _prediction("position_b", CitationEntailmentLabel.CANNOT_ASSESS),
    )

    result = evaluate_citation_judge_calibration(
        dataset=_dataset(examples),
        predictions=predictions,
        deterministic_failure_count=0,
        evaluated_at=NOW,
    )

    position = next(
        item for item in result.bias_metrics if item.axis is CitationJudgeBiasAxis.POSITION
    )
    assert position.pair_count == 1
    assert position.disagreement_rate == "1"
    assert result.outcome is CitationJudgeCalibrationOutcome.REJECT
    assert "position_bias_above_shadow_policy" in result.reasons


def test_bias_pairs_must_be_complete_and_label_preserving() -> None:
    incomplete = _example(
        example_id="position_a",
        expected=CitationEntailmentLabel.FULLY_SUPPORTED,
        bias_pair_id="position_pair",
        bias_axis=CitationJudgeBiasAxis.POSITION,
    )
    with pytest.raises(ValueError, match="exactly two"):
        _dataset((incomplete,))

    changed_label = _example(
        example_id="position_b",
        expected=CitationEntailmentLabel.CONTRADICTED,
        bias_pair_id="position_pair",
        bias_axis=CitationJudgeBiasAxis.POSITION,
    )
    with pytest.raises(ValueError, match="preserve label"):
        _dataset((incomplete, changed_label))


def test_read_only_command_emits_result_without_mutating_inputs(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    example = _example(
        example_id="supported",
        expected=CitationEntailmentLabel.FULLY_SUPPORTED,
    )
    dataset = _dataset((example,))
    prediction = _prediction("supported", CitationEntailmentLabel.FULLY_SUPPORTED)
    dataset_path = tmp_path / "dataset.json"
    predictions_path = tmp_path / "predictions.json"
    dataset_path.write_text(dataset.model_dump_json(indent=2), encoding="utf-8")
    predictions_path.write_text(
        dumps([prediction.model_dump(mode="json")], indent=2),
        encoding="utf-8",
    )
    before = (dataset_path.read_bytes(), predictions_path.read_bytes())

    exit_code = citation_judge_main(
        [
            "--dataset",
            str(dataset_path),
            "--predictions",
            str(predictions_path),
            "--evaluated-at",
            "2026-08-03T14:00:00Z",
        ]
    )

    assert exit_code == 0
    assert '"shadow_only": true' in capsys.readouterr().out
    assert (dataset_path.read_bytes(), predictions_path.read_bytes()) == before
