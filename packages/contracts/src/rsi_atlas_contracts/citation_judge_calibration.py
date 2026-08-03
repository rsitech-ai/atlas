"""Frozen shadow-only citation entailment judge calibration contracts."""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import StrEnum
from hashlib import sha256
from json import dumps
from typing import Literal, Self

from pydantic import Field, StrictInt, field_validator, model_validator

from rsi_atlas_contracts.document_parsing import DocumentContractModel
from rsi_atlas_contracts.evaluation import DatasetSplit

_SHA256_PATTERN = r"^[0-9a-f]{64}$"
_DATASET_ID_PATTERN = r"^citation_judge:[a-z][a-z0-9_]{0,63}$"
_RESULT_ID_PATTERN = r"^citation-judge-calibration:[0-9a-f]{64}$"
_IDENTIFIER_PATTERN = r"^[a-z][a-z0-9_]{0,63}$"
_VERSION_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z0-9.]+)?$"
_RATE_PATTERN = r"^(?:0(?:\.[0-9]{1,12})?|1(?:\.0{1,12})?)$"


def _canonical_json(payload: object) -> str:
    return dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class CitationEntailmentLabel(StrEnum):
    FULLY_SUPPORTED = "fully_supported"
    PARTIALLY_SUPPORTED = "partially_supported"
    RELATED_BUT_INSUFFICIENT = "related_but_insufficient"
    CONTRADICTED = "contradicted"
    TEMPORALLY_INCOMPATIBLE = "temporally_incompatible"
    WRONG_SUBJECT = "wrong_subject"
    CANNOT_ASSESS = "cannot_assess"


class CitationJudgeCalibrationOutcome(StrEnum):
    CONTINUE_SHADOW = "continue_shadow_evaluation"
    REJECT = "reject"
    DETERMINISTIC_BLOCK = "deterministic_block"


class CitationJudgeCalibrationExample(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    example_id: str = Field(pattern=_IDENTIFIER_PATTERN)
    split: DatasetSplit
    assertion_text: str = Field(min_length=1, max_length=8_192)
    evidence_text: str = Field(min_length=1, max_length=65_536)
    expected_label: CitationEntailmentLabel
    human_labeler_count: StrictInt = Field(ge=2, le=16)
    adjudicated: Literal[True]
    source_snapshot_hash: str = Field(pattern=_SHA256_PATTERN)


def citation_judge_calibration_dataset_hash(
    *,
    dataset_id: str,
    version: str,
    examples: tuple[CitationJudgeCalibrationExample, ...],
    owner_seal_hash: str | None,
) -> str:
    body = {
        "dataset_id": dataset_id,
        "examples": [item.model_dump(mode="json") for item in examples],
        "owner_seal_hash": owner_seal_hash,
        "version": version,
    }
    return sha256(_canonical_json(body).encode()).hexdigest()


class CitationJudgeCalibrationDataset(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    dataset_id: str = Field(pattern=_DATASET_ID_PATTERN)
    version: str = Field(pattern=_VERSION_PATTERN)
    examples: tuple[CitationJudgeCalibrationExample, ...] = Field(min_length=1)
    owner_seal_hash: str | None = Field(default=None, pattern=_SHA256_PATTERN)
    content_hash: str = Field(pattern=_SHA256_PATTERN)

    @model_validator(mode="after")
    def dataset_is_self_verifying(self) -> Self:
        if len({item.example_id for item in self.examples}) != len(self.examples):
            raise ValueError("calibration example identities must be unique")
        expected = citation_judge_calibration_dataset_hash(
            dataset_id=self.dataset_id,
            version=self.version,
            examples=self.examples,
            owner_seal_hash=self.owner_seal_hash,
        )
        if self.content_hash != expected:
            raise ValueError("content_hash does not match calibration dataset")
        return self


class CitationJudgePrediction(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    example_id: str = Field(pattern=_IDENTIFIER_PATTERN)
    label: CitationEntailmentLabel
    model_id: str = Field(pattern=_IDENTIFIER_PATTERN)
    model_version: str = Field(pattern=_VERSION_PATTERN)
    prompt_version: str = Field(pattern=_IDENTIFIER_PATTERN)
    repetition: StrictInt = Field(ge=0, le=9)
    recorded_at: datetime

    @field_validator("recorded_at")
    @classmethod
    def recorded_at_is_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError("recorded_at must be timezone-aware UTC")
        return value


class CitationJudgeLabelMetrics(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    label: CitationEntailmentLabel
    expected_count: StrictInt = Field(ge=0)
    predicted_count: StrictInt = Field(ge=0)
    true_positive_count: StrictInt = Field(ge=0)
    precision: str = Field(pattern=_RATE_PATTERN)
    recall: str = Field(pattern=_RATE_PATTERN)

    @model_validator(mode="after")
    def counts_are_consistent(self) -> Self:
        if self.true_positive_count > min(self.expected_count, self.predicted_count):
            raise ValueError("true-positive count exceeds label support")
        return self


def citation_judge_calibration_result_hash(
    *,
    dataset_content_hash: str,
    prediction_hash: str,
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
    reasons: tuple[str, ...],
) -> str:
    return sha256(
        _canonical_json(
            {
                "agreement": agreement,
                "agreement_ci_high": agreement_ci_high,
                "agreement_ci_low": agreement_ci_low,
                "dataset_content_hash": dataset_content_hash,
                "deterministic_failure_count": deterministic_failure_count,
                "false_acceptance_rate": false_acceptance_rate,
                "false_acceptance_ci_high": false_acceptance_ci_high,
                "false_rejection_rate": false_rejection_rate,
                "outcome": outcome.value,
                "prediction_hash": prediction_hash,
                "label_metrics": [item.model_dump(mode="json") for item in label_metrics],
                "reasons": list(reasons),
                "stability_rate": stability_rate,
            }
        ).encode()
    ).hexdigest()


class CitationJudgeCalibrationResult(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    result_id: str = Field(pattern=_RESULT_ID_PATTERN)
    dataset_content_hash: str = Field(pattern=_SHA256_PATTERN)
    prediction_hash: str = Field(pattern=_SHA256_PATTERN)
    model_id: str | None = Field(default=None, pattern=_IDENTIFIER_PATTERN)
    model_version: str | None = Field(default=None, pattern=_VERSION_PATTERN)
    prompt_version: str | None = Field(default=None, pattern=_IDENTIFIER_PATTERN)
    deterministic_failure_count: StrictInt = Field(ge=0)
    prediction_count: StrictInt = Field(ge=0)
    agreement: str = Field(pattern=_RATE_PATTERN)
    false_acceptance_rate: str = Field(pattern=_RATE_PATTERN)
    false_rejection_rate: str = Field(pattern=_RATE_PATTERN)
    stability_rate: str = Field(pattern=_RATE_PATTERN)
    agreement_ci_low: str = Field(pattern=_RATE_PATTERN)
    agreement_ci_high: str = Field(pattern=_RATE_PATTERN)
    false_acceptance_ci_high: str = Field(pattern=_RATE_PATTERN)
    label_metrics: tuple[CitationJudgeLabelMetrics, ...]
    outcome: CitationJudgeCalibrationOutcome
    shadow_only: Literal[True]
    reasons: tuple[str, ...] = Field(min_length=1)
    evaluated_at: datetime

    @field_validator("evaluated_at")
    @classmethod
    def evaluated_at_is_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError("evaluated_at must be timezone-aware UTC")
        return value

    @field_validator("reasons")
    @classmethod
    def reasons_are_bounded(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(not item or len(item) > 128 for item in value):
            raise ValueError("calibration reason is invalid")
        return value

    @model_validator(mode="after")
    def result_is_self_verifying(self) -> Self:
        if self.deterministic_failure_count > 0 and (
            self.outcome is not CitationJudgeCalibrationOutcome.DETERMINISTIC_BLOCK
            or self.prediction_count != 0
        ):
            raise ValueError("deterministic failure must block judge evaluation")
        if self.prediction_count == 0 and any(
            item is not None for item in (self.model_id, self.model_version, self.prompt_version)
        ):
            raise ValueError("blocked judge result cannot claim model execution")
        labels = tuple(item.label for item in self.label_metrics)
        if labels != tuple(CitationEntailmentLabel):
            raise ValueError("label metrics must cover every entailment label in order")
        expected = citation_judge_calibration_result_hash(
            dataset_content_hash=self.dataset_content_hash,
            prediction_hash=self.prediction_hash,
            deterministic_failure_count=self.deterministic_failure_count,
            outcome=self.outcome,
            agreement=self.agreement,
            false_acceptance_rate=self.false_acceptance_rate,
            false_rejection_rate=self.false_rejection_rate,
            stability_rate=self.stability_rate,
            agreement_ci_low=self.agreement_ci_low,
            agreement_ci_high=self.agreement_ci_high,
            false_acceptance_ci_high=self.false_acceptance_ci_high,
            label_metrics=self.label_metrics,
            reasons=self.reasons,
        )
        if self.result_id != f"citation-judge-calibration:{expected}":
            raise ValueError("result_id does not match calibration result")
        return self


def citation_judge_prediction_hash(predictions: tuple[CitationJudgePrediction, ...]) -> str:
    return sha256(
        _canonical_json([item.model_dump(mode="json") for item in predictions]).encode()
    ).hexdigest()


__all__ = [
    "CitationEntailmentLabel",
    "CitationJudgeCalibrationDataset",
    "CitationJudgeCalibrationExample",
    "CitationJudgeCalibrationOutcome",
    "CitationJudgeCalibrationResult",
    "CitationJudgeLabelMetrics",
    "CitationJudgePrediction",
    "citation_judge_calibration_dataset_hash",
    "citation_judge_calibration_result_hash",
    "citation_judge_prediction_hash",
]
