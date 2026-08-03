"""Bounded deterministic-failure-preserving report repair contracts."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from enum import StrEnum
from hashlib import sha256
from json import dumps
from typing import Literal, Self

from pydantic import Field, StrictBool, StrictInt, field_validator, model_validator

from rsi_atlas_contracts.document_parsing import DocumentContractModel

_SHA256_PATTERN = r"^[0-9a-f]{64}$"
_REPORT_ID_PATTERN = r"^report:[0-9a-f]{64}$"
_TASK_ID_PATTERN = r"^report-repair:[0-9a-f]{64}$"
_ASSESSMENT_ID_PATTERN = r"^report-repair-assessment:[0-9a-f]{64}$"
_REVALIDATION_ID_PATTERN = r"^report-repair-revalidation:[0-9a-f]{64}$"
_NUMERICAL_VALIDATION_ID_PATTERN = r"^report-numerical-validation:[0-9a-f]{64}$"
_CITATION_VALIDATION_ID_PATTERN = r"^citation-dependency-validation:[0-9a-f]{64}$"
_LINEAGE_VALIDATION_ID_PATTERN = r"^report-lineage-validation:[0-9a-f]{64}$"
_CALCULATION_ID_PATTERN = r"^calculation:[0-9a-f]{64}$"
_IDENTIFIER_PATTERN = r"^[a-z][a-z0-9_]{0,63}$"


def _canonical_json(value: object) -> str:
    return dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class ReportRepairFailureKind(StrEnum):
    MISSING_CITATION = "missing_citation"
    OVERSTRONG_WORDING = "overstrong_wording"
    NUMERICAL_MISMATCH = "numerical_mismatch"
    UNSUPPORTED_CLAIM = "unsupported_claim"
    MISSING_CONTRADICTION = "missing_contradiction"
    STALE_EVIDENCE = "stale_evidence"
    ENTITY_MISMATCH = "entity_mismatch"


class ReportRepairDisposition(StrEnum):
    REQUIRES_FULL_REVALIDATION = "requires_full_revalidation"


class ReportRepairRevalidationOutcome(StrEnum):
    PASSED = "passed"
    FAILED = "failed"


class ReportRepairNextAction(StrEnum):
    START_SECOND_REPAIR = "start_second_repair"
    REVIEW_REPAIRED_REPORT = "review_repaired_report"
    REVIEW_REPEATED_FAILURE = "review_repeated_failure"


class FrozenReportSection(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    section_id: str = Field(pattern=_IDENTIFIER_PATTERN)
    section_hash: str = Field(pattern=_SHA256_PATTERN)


def report_repair_task_hash(
    *,
    original_report_id: str,
    original_content_hash: str,
    round_number: int,
    failure_kind: ReportRepairFailureKind,
    affected_section_ids: tuple[str, ...],
    frozen_sections: tuple[FrozenReportSection, ...],
    authoritative_calculation_ids: tuple[str, ...],
    deterministic_failure_codes: tuple[str, ...],
    prior_revalidation_id: str | None,
) -> str:
    body: dict[str, object] = {
        "affected_section_ids": list(affected_section_ids),
        "authoritative_calculation_ids": list(authoritative_calculation_ids),
        "deterministic_failure_codes": list(deterministic_failure_codes),
        "failure_kind": failure_kind.value,
        "frozen_sections": [item.model_dump(mode="json") for item in frozen_sections],
        "original_content_hash": original_content_hash,
        "original_report_id": original_report_id,
        "round_number": round_number,
    }
    if prior_revalidation_id is not None:
        body["prior_revalidation_id"] = prior_revalidation_id
    return sha256(_canonical_json(body).encode()).hexdigest()


class ReportRepairTask(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    task_id: str = Field(pattern=_TASK_ID_PATTERN)
    original_report_id: str = Field(pattern=_REPORT_ID_PATTERN)
    original_content_hash: str = Field(pattern=_SHA256_PATTERN)
    round_number: StrictInt = Field(ge=1, le=2)
    failure_kind: ReportRepairFailureKind
    affected_section_ids: tuple[str, ...] = Field(min_length=1)
    frozen_sections: tuple[FrozenReportSection, ...]
    authoritative_calculation_ids: tuple[str, ...]
    deterministic_failure_codes: tuple[str, ...] = Field(min_length=1)
    prior_revalidation_id: str | None = Field(default=None, pattern=_REVALIDATION_ID_PATTERN)
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def created_at_is_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError("created_at must be timezone-aware UTC")
        return value

    @model_validator(mode="after")
    def task_is_self_verifying(self) -> Self:
        if (self.round_number == 1) != (self.prior_revalidation_id is None):
            raise ValueError("only repair round two requires a prior revalidation")
        if len(set(self.affected_section_ids)) != len(self.affected_section_ids):
            raise ValueError("affected section identities must be unique")
        frozen_ids = tuple(item.section_id for item in self.frozen_sections)
        if len(set(frozen_ids)) != len(frozen_ids):
            raise ValueError("frozen section identities must be unique")
        if set(frozen_ids) & set(self.affected_section_ids):
            raise ValueError("affected and frozen sections must be disjoint")
        if len(set(self.authoritative_calculation_ids)) != len(
            self.authoritative_calculation_ids
        ) or any(
            re.fullmatch(_CALCULATION_ID_PATTERN, item) is None
            for item in self.authoritative_calculation_ids
        ):
            raise ValueError("authoritative calculation identities are invalid")
        if len(set(self.deterministic_failure_codes)) != len(self.deterministic_failure_codes):
            raise ValueError("deterministic failure codes must be unique")
        if any(
            re.fullmatch(_IDENTIFIER_PATTERN, item) is None
            for item in self.deterministic_failure_codes
        ):
            raise ValueError("deterministic failure code is invalid")
        expected = report_repair_task_hash(
            original_report_id=self.original_report_id,
            original_content_hash=self.original_content_hash,
            round_number=self.round_number,
            failure_kind=self.failure_kind,
            affected_section_ids=self.affected_section_ids,
            frozen_sections=self.frozen_sections,
            authoritative_calculation_ids=self.authoritative_calculation_ids,
            deterministic_failure_codes=self.deterministic_failure_codes,
            prior_revalidation_id=self.prior_revalidation_id,
        )
        if self.task_id != f"report-repair:{expected}":
            raise ValueError("task_id does not match report repair task")
        return self


def report_repair_assessment_hash(
    *,
    task_id: str,
    candidate_report_id: str,
    candidate_content_hash: str,
    disposition: ReportRepairDisposition,
    next_round_allowed: bool,
) -> str:
    return sha256(
        _canonical_json(
            {
                "candidate_report_id": candidate_report_id,
                "candidate_content_hash": candidate_content_hash,
                "disposition": disposition.value,
                "next_round_allowed": next_round_allowed,
                "task_id": task_id,
            }
        ).encode()
    ).hexdigest()


class ReportRepairAssessment(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    assessment_id: str = Field(pattern=_ASSESSMENT_ID_PATTERN)
    task_id: str = Field(pattern=_TASK_ID_PATTERN)
    candidate_report_id: str = Field(pattern=_REPORT_ID_PATTERN)
    candidate_content_hash: str = Field(pattern=_SHA256_PATTERN)
    disposition: Literal[ReportRepairDisposition.REQUIRES_FULL_REVALIDATION]
    deterministic_failures_cleared: Literal[False]
    frozen_sections_preserved: Literal[True]
    authoritative_calculations_preserved: Literal[True]
    next_round_allowed: StrictBool
    evaluated_at: datetime

    @field_validator("evaluated_at")
    @classmethod
    def evaluated_at_is_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError("evaluated_at must be timezone-aware UTC")
        return value

    @model_validator(mode="after")
    def assessment_is_self_verifying(self) -> Self:
        expected = report_repair_assessment_hash(
            task_id=self.task_id,
            candidate_report_id=self.candidate_report_id,
            candidate_content_hash=self.candidate_content_hash,
            disposition=self.disposition,
            next_round_allowed=self.next_round_allowed,
        )
        if self.assessment_id != f"report-repair-assessment:{expected}":
            raise ValueError("assessment_id does not match repair assessment")
        return self


def report_repair_revalidation_hash(
    *,
    task_id: str,
    assessment_id: str,
    candidate_report_id: str,
    candidate_content_hash: str,
    round_number: int,
    numerical_validation_id: str | None,
    citation_validation_id: str | None,
    lineage_validation_id: str | None,
    deterministic_failure_codes: tuple[str, ...],
    outcome: ReportRepairRevalidationOutcome,
    next_action: ReportRepairNextAction,
) -> str:
    return sha256(
        _canonical_json(
            {
                "assessment_id": assessment_id,
                "candidate_content_hash": candidate_content_hash,
                "candidate_report_id": candidate_report_id,
                "citation_validation_id": citation_validation_id,
                "deterministic_failure_codes": list(deterministic_failure_codes),
                "lineage_validation_id": lineage_validation_id,
                "next_action": next_action.value,
                "numerical_validation_id": numerical_validation_id,
                "outcome": outcome.value,
                "round_number": round_number,
                "task_id": task_id,
            }
        ).encode()
    ).hexdigest()


class ReportRepairRevalidation(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    revalidation_id: str = Field(pattern=_REVALIDATION_ID_PATTERN)
    task_id: str = Field(pattern=_TASK_ID_PATTERN)
    assessment_id: str = Field(pattern=_ASSESSMENT_ID_PATTERN)
    candidate_report_id: str = Field(pattern=_REPORT_ID_PATTERN)
    candidate_content_hash: str = Field(pattern=_SHA256_PATTERN)
    round_number: StrictInt = Field(ge=1, le=2)
    numerical_validation_id: str | None = Field(
        default=None,
        pattern=_NUMERICAL_VALIDATION_ID_PATTERN,
    )
    citation_validation_id: str | None = Field(
        default=None,
        pattern=_CITATION_VALIDATION_ID_PATTERN,
    )
    lineage_validation_id: str | None = Field(
        default=None,
        pattern=_LINEAGE_VALIDATION_ID_PATTERN,
    )
    deterministic_failure_codes: tuple[str, ...] = Field(max_length=64)
    outcome: ReportRepairRevalidationOutcome
    next_action: ReportRepairNextAction
    evaluated_at: datetime

    @field_validator("evaluated_at")
    @classmethod
    def evaluated_at_is_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError("evaluated_at must be timezone-aware UTC")
        return value

    @model_validator(mode="after")
    def revalidation_is_self_verifying(self) -> Self:
        if len(set(self.deterministic_failure_codes)) != len(
            self.deterministic_failure_codes
        ) or any(
            re.fullmatch(_IDENTIFIER_PATTERN, item) is None
            for item in self.deterministic_failure_codes
        ):
            raise ValueError("deterministic failure codes are invalid")
        if self.citation_validation_id is not None and self.numerical_validation_id is None:
            raise ValueError("citation revalidation requires numerical revalidation")
        if self.lineage_validation_id is not None and (
            self.numerical_validation_id is None or self.citation_validation_id is None
        ):
            raise ValueError("lineage revalidation requires numerical and citation revalidation")
        if self.outcome is ReportRepairRevalidationOutcome.PASSED:
            if self.deterministic_failure_codes or not all(
                (
                    self.numerical_validation_id,
                    self.citation_validation_id,
                    self.lineage_validation_id,
                )
            ):
                raise ValueError("passed repair requires all deterministic validation artifacts")
            expected_action = ReportRepairNextAction.REVIEW_REPAIRED_REPORT
        else:
            if not self.deterministic_failure_codes:
                raise ValueError("failed repair requires deterministic failure codes")
            expected_action = (
                ReportRepairNextAction.START_SECOND_REPAIR
                if self.round_number == 1
                else ReportRepairNextAction.REVIEW_REPEATED_FAILURE
            )
        if self.next_action is not expected_action:
            raise ValueError("repair revalidation next action is invalid")
        expected = report_repair_revalidation_hash(
            task_id=self.task_id,
            assessment_id=self.assessment_id,
            candidate_report_id=self.candidate_report_id,
            candidate_content_hash=self.candidate_content_hash,
            round_number=self.round_number,
            numerical_validation_id=self.numerical_validation_id,
            citation_validation_id=self.citation_validation_id,
            lineage_validation_id=self.lineage_validation_id,
            deterministic_failure_codes=self.deterministic_failure_codes,
            outcome=self.outcome,
            next_action=self.next_action,
        )
        if self.revalidation_id != f"report-repair-revalidation:{expected}":
            raise ValueError("revalidation_id does not match repair revalidation")
        return self


__all__ = [
    "FrozenReportSection",
    "ReportRepairAssessment",
    "ReportRepairDisposition",
    "ReportRepairFailureKind",
    "ReportRepairNextAction",
    "ReportRepairRevalidation",
    "ReportRepairRevalidationOutcome",
    "ReportRepairTask",
    "report_repair_assessment_hash",
    "report_repair_revalidation_hash",
    "report_repair_task_hash",
]
