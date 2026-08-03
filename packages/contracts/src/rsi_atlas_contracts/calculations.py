"""Immutable contracts for deterministic calculation evidence."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from hashlib import sha256
from json import dumps
from typing import Literal, Self

from pydantic import Field, field_validator, model_validator

from rsi_atlas_contracts.document_parsing import DocumentContractModel

_CALCULATION_ID_PATTERN = r"^calculation:[0-9a-f]{64}$"
_INPUT_ID_PATTERN = r"^calculation-input:[0-9a-f]{64}$"
_CITATION_ID_PATTERN = r"^citation:[0-9a-f]{64}$"
_REPORT_ID_PATTERN = r"^report:[0-9a-f]{64}$"
_REPORT_NUMBER_BINDING_ID_PATTERN = r"^report-number:[0-9a-f]{64}$"
_REPORT_NUMERICAL_VALIDATION_ID_PATTERN = r"^report-numerical-validation:[0-9a-f]{64}$"
_SHA256_PATTERN = r"^[0-9a-f]{64}$"
_SOURCE_REF_PATTERN = r"^[a-z0-9][a-z0-9:._/-]{0,239}$"
_UNIT_PATTERN = r"^[a-z][a-z0-9_./^-]{0,63}$"
_VERSION_PATTERN = r"^[a-z0-9][a-z0-9._/-]{0,63}$"
_CANONICAL_DECIMAL_PATTERN = r"^-?(?:0|[1-9][0-9]*)(?:\.[0-9]*[1-9])?$"


class CalculationOperation(StrEnum):
    SUM = "sum"
    DIFFERENCE = "difference"
    RATIO = "ratio"
    PERCENT_CHANGE = "percent_change"


class CalculationTestStatus(StrEnum):
    QUALIFIED = "qualified"


class ReportNumberSource(StrEnum):
    CITATION = "citation"
    CALCULATION = "calculation"


def _require_utc(value: datetime, *, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be timezone-aware UTC")
    return value


def _canonical_json(payload: object) -> str:
    return dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _utc_text(value: datetime) -> str:
    return value.isoformat(timespec="microseconds").replace("+00:00", "Z")


def _is_canonical_decimal(value: str) -> bool:
    try:
        number = Decimal(value)
    except InvalidOperation:
        return False
    if not number.is_finite() or (number.is_zero() and value.startswith("-")):
        return False
    if "." not in value:
        return value == format(number, "f")
    return value == format(number, "f") and not value.endswith("0")


def calculation_input_id(
    *,
    source_ref: str,
    source_hash: str,
    value: str,
    unit: str,
    observed_at: datetime,
) -> str:
    body = {
        "observed_at": _utc_text(observed_at),
        "source_hash": source_hash,
        "source_ref": source_ref,
        "unit": unit,
        "value": value,
    }
    return f"calculation-input:{sha256(_canonical_json(body).encode('utf-8')).hexdigest()}"


class CalculationInput(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    input_id: str = Field(pattern=_INPUT_ID_PATTERN)
    source_ref: str = Field(pattern=_SOURCE_REF_PATTERN)
    source_hash: str = Field(pattern=_SHA256_PATTERN)
    value: str = Field(max_length=256, pattern=_CANONICAL_DECIMAL_PATTERN)
    unit: str = Field(pattern=_UNIT_PATTERN)
    observed_at: datetime

    @field_validator("value")
    @classmethod
    def value_is_canonical_decimal(cls, value: str) -> str:
        if not _is_canonical_decimal(value):
            raise ValueError("value must be a finite canonical decimal string")
        return value

    @field_validator("observed_at")
    @classmethod
    def observed_at_is_utc(cls, value: datetime) -> datetime:
        return _require_utc(value, field_name="observed_at")

    @model_validator(mode="after")
    def identity_matches_content(self) -> Self:
        expected = calculation_input_id(
            source_ref=self.source_ref,
            source_hash=self.source_hash,
            value=self.value,
            unit=self.unit,
            observed_at=self.observed_at,
        )
        if self.input_id != expected:
            raise ValueError("input_id does not match calculation input content")
        return self


def calculation_reproducibility_hash(
    *,
    operation: CalculationOperation,
    formula: str,
    implementation_version: str,
    inputs: tuple[CalculationInput, ...],
    parameters: tuple[CalculationParameter, ...],
    output_value: str,
    output_unit: str,
    as_of: datetime,
    execution_environment: str,
    qualification_hash: str,
) -> str:
    body = {
        "as_of": _utc_text(as_of),
        "execution_environment": execution_environment,
        "formula": formula,
        "implementation_version": implementation_version,
        "input_ids": [item.input_id for item in inputs],
        "operation": operation.value,
        "output_unit": output_unit,
        "output_value": output_value,
        "parameters": [item.model_dump(mode="json") for item in parameters],
        "qualification_hash": qualification_hash,
    }
    return sha256(_canonical_json(body).encode("utf-8")).hexdigest()


class CalculationParameter(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    value: str = Field(max_length=256, pattern=_CANONICAL_DECIMAL_PATTERN)
    unit: str = Field(pattern=_UNIT_PATTERN)

    @field_validator("value")
    @classmethod
    def value_is_canonical_decimal(cls, value: str) -> str:
        if not _is_canonical_decimal(value):
            raise ValueError("value must be a finite canonical decimal string")
        return value


class CalculationManifest(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    calculation_id: str = Field(pattern=_CALCULATION_ID_PATTERN)
    operation: CalculationOperation
    formula: str = Field(min_length=1, max_length=240)
    implementation_version: str = Field(pattern=_VERSION_PATTERN)
    inputs: tuple[CalculationInput, ...] = Field(min_length=1, max_length=128)
    parameters: tuple[CalculationParameter, ...] = Field(default=(), max_length=32)
    output_value: str = Field(max_length=256, pattern=_CANONICAL_DECIMAL_PATTERN)
    output_unit: str = Field(pattern=_UNIT_PATTERN)
    as_of: datetime
    execution_environment: str = Field(min_length=1, max_length=240)
    test_status: CalculationTestStatus
    qualification_hash: str = Field(pattern=_SHA256_PATTERN)
    reproducibility_hash: str = Field(pattern=_SHA256_PATTERN)
    recorded_at: datetime

    @field_validator("output_value")
    @classmethod
    def output_is_canonical_decimal(cls, value: str) -> str:
        if not _is_canonical_decimal(value):
            raise ValueError("output_value must be a finite canonical decimal string")
        return value

    @field_validator("as_of", "recorded_at")
    @classmethod
    def datetimes_are_utc(cls, value: datetime, info: object) -> datetime:
        field_name = getattr(info, "field_name", "datetime")
        return _require_utc(value, field_name=field_name)

    @model_validator(mode="after")
    def manifest_is_self_verifying(self) -> Self:
        if len({item.input_id for item in self.inputs}) != len(self.inputs):
            raise ValueError("calculation inputs must be unique")
        if len({item.name for item in self.parameters}) != len(self.parameters):
            raise ValueError("calculation parameter names must be unique")
        if any(item.observed_at > self.as_of for item in self.inputs):
            raise ValueError("calculation input is after calculation cutoff")
        expected = calculation_reproducibility_hash(
            operation=self.operation,
            formula=self.formula,
            implementation_version=self.implementation_version,
            inputs=self.inputs,
            parameters=self.parameters,
            output_value=self.output_value,
            output_unit=self.output_unit,
            as_of=self.as_of,
            execution_environment=self.execution_environment,
            qualification_hash=self.qualification_hash,
        )
        if self.reproducibility_hash != expected:
            raise ValueError("reproducibility_hash does not match calculation manifest")
        if self.calculation_id != f"calculation:{expected}":
            raise ValueError("calculation_id does not match reproducibility hash")
        return self


def report_number_binding_id(
    *,
    section_id: str,
    character_start: int,
    character_end: int,
    display_text: str,
    value: str,
    unit: str,
    source: ReportNumberSource,
    source_id: str,
) -> str:
    body = {
        "character_end": character_end,
        "character_start": character_start,
        "display_text": display_text,
        "section_id": section_id,
        "source": source.value,
        "source_id": source_id,
        "unit": unit,
        "value": value,
    }
    return f"report-number:{sha256(_canonical_json(body).encode('utf-8')).hexdigest()}"


class ReportNumberBinding(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    binding_id: str = Field(pattern=_REPORT_NUMBER_BINDING_ID_PATTERN)
    section_id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    character_start: int = Field(ge=0, le=8_000)
    character_end: int = Field(gt=0, le=8_000)
    display_text: str = Field(min_length=1, max_length=120)
    value: str = Field(max_length=256, pattern=_CANONICAL_DECIMAL_PATTERN)
    unit: str = Field(pattern=_UNIT_PATTERN)
    source: ReportNumberSource
    source_id: str = Field(min_length=1, max_length=96)

    @field_validator("value")
    @classmethod
    def value_is_canonical_decimal(cls, value: str) -> str:
        if not _is_canonical_decimal(value):
            raise ValueError("value must be a finite canonical decimal string")
        return value

    @model_validator(mode="after")
    def binding_is_self_verifying(self) -> Self:
        if self.character_end <= self.character_start:
            raise ValueError("character_end must be greater than character_start")
        source_pattern = (
            _CITATION_ID_PATTERN
            if self.source is ReportNumberSource.CITATION
            else _CALCULATION_ID_PATTERN
        )
        if re.fullmatch(source_pattern, self.source_id) is None:
            raise ValueError("source_id does not match report number source")
        expected = report_number_binding_id(
            section_id=self.section_id,
            character_start=self.character_start,
            character_end=self.character_end,
            display_text=self.display_text,
            value=self.value,
            unit=self.unit,
            source=self.source,
            source_id=self.source_id,
        )
        if self.binding_id != expected:
            raise ValueError("binding_id does not match report number binding")
        return self


def report_numerical_validation_hash(
    *,
    report_id: str,
    report_content_hash: str,
    bindings: tuple[ReportNumberBinding, ...],
    calculation_ids: tuple[str, ...],
    validator_version: str,
) -> str:
    body = {
        "binding_ids": [item.binding_id for item in bindings],
        "calculation_ids": list(calculation_ids),
        "report_content_hash": report_content_hash,
        "report_id": report_id,
        "validator_version": validator_version,
    }
    return sha256(_canonical_json(body).encode("utf-8")).hexdigest()


class ReportNumericalValidation(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    validation_id: str = Field(pattern=_REPORT_NUMERICAL_VALIDATION_ID_PATTERN)
    report_id: str = Field(pattern=_REPORT_ID_PATTERN)
    report_content_hash: str = Field(pattern=_SHA256_PATTERN)
    bindings: tuple[ReportNumberBinding, ...] = Field(max_length=512)
    calculation_ids: tuple[str, ...] = Field(max_length=256)
    validator_version: str = Field(pattern=_VERSION_PATTERN)
    passed: Literal[True]
    validation_hash: str = Field(pattern=_SHA256_PATTERN)
    validated_at: datetime

    @field_validator("validated_at")
    @classmethod
    def validated_at_is_utc(cls, value: datetime) -> datetime:
        return _require_utc(value, field_name="validated_at")

    @model_validator(mode="after")
    def validation_is_self_verifying(self) -> Self:
        if len({item.binding_id for item in self.bindings}) != len(self.bindings):
            raise ValueError("report number bindings must be unique")
        if len(set(self.calculation_ids)) != len(self.calculation_ids):
            raise ValueError("calculation_ids must be unique")
        expected = report_numerical_validation_hash(
            report_id=self.report_id,
            report_content_hash=self.report_content_hash,
            bindings=self.bindings,
            calculation_ids=self.calculation_ids,
            validator_version=self.validator_version,
        )
        if self.validation_hash != expected:
            raise ValueError("validation_hash does not match numerical validation")
        if self.validation_id != f"report-numerical-validation:{expected}":
            raise ValueError("validation_id does not match validation hash")
        return self
