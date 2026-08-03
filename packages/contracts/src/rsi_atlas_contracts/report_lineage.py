"""Immutable sentence-level report lineage contracts."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from hashlib import sha256
from json import dumps
from typing import Literal, Self

from pydantic import Field, field_validator, model_validator

from rsi_atlas_contracts.document_parsing import DocumentContractModel

_ASSERTION_ID_PATTERN = r"^assertion:[0-9a-f]{64}$"
_CITATION_ID_PATTERN = r"^citation:[0-9a-f]{64}$"
_REPORT_ID_PATTERN = r"^report:[0-9a-f]{64}$"
_REPORT_NUMBER_ID_PATTERN = r"^report-number:[0-9a-f]{64}$"
_SENTENCE_ID_PATTERN = r"^report-sentence:[0-9a-f]{64}$"
_VALIDATION_ID_PATTERN = r"^report-lineage-validation:[0-9a-f]{64}$"
_NUMERICAL_VALIDATION_ID_PATTERN = r"^report-numerical-validation:[0-9a-f]{64}$"
_SHA256_PATTERN = r"^[0-9a-f]{64}$"
_VERSION_PATTERN = r"^[a-z0-9][a-z0-9._/-]{0,63}$"


def _canonical_json(payload: object) -> str:
    return dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def report_sentence_binding_id(
    *,
    section_id: str,
    character_start: int,
    character_end: int,
    sentence_hash: str,
    assertion_ids: tuple[str, ...],
    citation_ids: tuple[str, ...],
    numerical_binding_ids: tuple[str, ...],
) -> str:
    body = {
        "assertion_ids": list(assertion_ids),
        "character_end": character_end,
        "character_start": character_start,
        "citation_ids": list(citation_ids),
        "numerical_binding_ids": list(numerical_binding_ids),
        "section_id": section_id,
        "sentence_hash": sentence_hash,
    }
    return f"report-sentence:{sha256(_canonical_json(body).encode('utf-8')).hexdigest()}"


class ReportSentenceBinding(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    binding_id: str = Field(pattern=_SENTENCE_ID_PATTERN)
    section_id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    character_start: int = Field(ge=0, le=8_000)
    character_end: int = Field(gt=0, le=8_000)
    sentence_hash: str = Field(pattern=_SHA256_PATTERN)
    assertion_ids: tuple[str, ...] = Field(min_length=1, max_length=64)
    citation_ids: tuple[str, ...] = Field(min_length=1, max_length=256)
    numerical_binding_ids: tuple[str, ...] = Field(default=(), max_length=128)

    @model_validator(mode="after")
    def binding_is_self_verifying(self) -> Self:
        if self.character_end <= self.character_start:
            raise ValueError("character_end must be greater than character_start")
        for name, values, pattern in (
            ("assertion_ids", self.assertion_ids, _ASSERTION_ID_PATTERN),
            ("citation_ids", self.citation_ids, _CITATION_ID_PATTERN),
            ("numerical_binding_ids", self.numerical_binding_ids, _REPORT_NUMBER_ID_PATTERN),
        ):
            if len(set(values)) != len(values):
                raise ValueError(f"{name} must be unique")
            if any(re.fullmatch(pattern, value) is None for value in values):
                raise ValueError(f"{name} contains an invalid identity")
        expected = report_sentence_binding_id(
            section_id=self.section_id,
            character_start=self.character_start,
            character_end=self.character_end,
            sentence_hash=self.sentence_hash,
            assertion_ids=self.assertion_ids,
            citation_ids=self.citation_ids,
            numerical_binding_ids=self.numerical_binding_ids,
        )
        if self.binding_id != expected:
            raise ValueError("binding_id does not match sentence lineage")
        return self


def report_lineage_validation_hash(
    *,
    report_id: str,
    report_content_hash: str,
    numerical_validation_id: str,
    bindings: tuple[ReportSentenceBinding, ...],
    validator_version: str,
) -> str:
    body = {
        "binding_ids": [item.binding_id for item in bindings],
        "numerical_validation_id": numerical_validation_id,
        "report_content_hash": report_content_hash,
        "report_id": report_id,
        "validator_version": validator_version,
    }
    return sha256(_canonical_json(body).encode("utf-8")).hexdigest()


class ReportLineageValidation(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    validation_id: str = Field(pattern=_VALIDATION_ID_PATTERN)
    report_id: str = Field(pattern=_REPORT_ID_PATTERN)
    report_content_hash: str = Field(pattern=_SHA256_PATTERN)
    numerical_validation_id: str = Field(pattern=_NUMERICAL_VALIDATION_ID_PATTERN)
    bindings: tuple[ReportSentenceBinding, ...] = Field(min_length=1, max_length=512)
    validator_version: str = Field(pattern=_VERSION_PATTERN)
    passed: Literal[True]
    validation_hash: str = Field(pattern=_SHA256_PATTERN)
    validated_at: datetime

    @field_validator("validated_at")
    @classmethod
    def validated_at_is_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError("validated_at must be timezone-aware UTC")
        return value

    @model_validator(mode="after")
    def validation_is_self_verifying(self) -> Self:
        if len({item.binding_id for item in self.bindings}) != len(self.bindings):
            raise ValueError("sentence bindings must be unique")
        expected = report_lineage_validation_hash(
            report_id=self.report_id,
            report_content_hash=self.report_content_hash,
            numerical_validation_id=self.numerical_validation_id,
            bindings=self.bindings,
            validator_version=self.validator_version,
        )
        if self.validation_hash != expected:
            raise ValueError("validation_hash does not match report lineage validation")
        if self.validation_id != f"report-lineage-validation:{expected}":
            raise ValueError("validation_id does not match validation hash")
        return self
