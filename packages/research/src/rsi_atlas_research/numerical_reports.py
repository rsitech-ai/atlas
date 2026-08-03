"""Fail-closed report-number lineage validation."""

from __future__ import annotations

import re
from datetime import datetime

from rsi_atlas_contracts import (
    CalculationManifest,
    CitationRole,
    ReportDraft,
    ReportNumberBinding,
    ReportNumberSource,
    ReportNumericalValidation,
    report_numerical_content_hash,
    report_numerical_validation_hash,
)

from rsi_atlas_research.calculations import DeterministicCalculator

VALIDATOR_VERSION = "rsi-atlas-report-numerical-validator/1.0.0"
_NUMBER_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_])[-+]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?%?(?![A-Za-z0-9_])"
)


class ReportNumericalValidatorError(ValueError):
    """Raised when a report number lacks complete reproducible lineage."""


def _display_value(display_text: str) -> str:
    value = display_text.replace(",", "")
    if value.endswith("%"):
        value = value[:-1]
    if value.startswith("+"):
        value = value[1:]
    if "." in value:
        value = value.rstrip("0").rstrip(".")
    if value in {"-0", ""}:
        return "0"
    return value


class ReportNumericalValidator:
    """Require each displayed number to resolve to a citation or calculation."""

    def __init__(self, *, calculator: DeterministicCalculator) -> None:
        self._calculator = calculator

    def validate(
        self,
        *,
        report: ReportDraft,
        bindings: tuple[ReportNumberBinding, ...],
        calculations: tuple[CalculationManifest, ...],
        validated_at: datetime,
    ) -> ReportNumericalValidation:
        report = ReportDraft.model_validate_json(report.model_dump_json())
        bindings = tuple(
            ReportNumberBinding.model_validate_json(item.model_dump_json()) for item in bindings
        )
        calculations = tuple(
            CalculationManifest.model_validate_json(item.model_dump_json()) for item in calculations
        )
        calculation_by_id = {item.calculation_id: item for item in calculations}
        if len(calculation_by_id) != len(calculations):
            raise ReportNumericalValidatorError("calculation manifests must be unique")
        binding_by_location = {
            (item.section_id, item.character_start, item.character_end): item for item in bindings
        }
        if len(binding_by_location) != len(bindings):
            raise ReportNumericalValidatorError("report number binding locations must be unique")

        consumed: set[str] = set()
        for section in report.sections:
            for match in _NUMBER_PATTERN.finditer(section.prose):
                location = (section.section_id, match.start(), match.end())
                binding = binding_by_location.get(location)
                if binding is None:
                    raise ReportNumericalValidatorError(
                        f"unbound report number at {section.section_id}:{match.start()}"
                    )
                bound_text = section.prose[binding.character_start : binding.character_end]
                if bound_text != binding.display_text:
                    raise ReportNumericalValidatorError("binding does not match report text")
                if binding.display_text != match.group(0):
                    raise ReportNumericalValidatorError("binding does not match report text")
                if _display_value(binding.display_text) != binding.value:
                    raise ReportNumericalValidatorError(
                        "displayed value does not match binding value"
                    )
                self._validate_lineage(
                    report=report,
                    section_id=section.section_id,
                    binding=binding,
                    calculation_by_id=calculation_by_id,
                )
                consumed.add(binding.binding_id)

        if consumed != {item.binding_id for item in bindings}:
            raise ReportNumericalValidatorError("binding does not match report text")
        used_calculation_ids = tuple(
            sorted(
                {
                    item.source_id
                    for item in bindings
                    if item.source is ReportNumberSource.CALCULATION
                }
            )
        )
        if set(used_calculation_ids) != set(calculation_by_id):
            raise ReportNumericalValidatorError("calculation manifests must be used exactly once")

        ordered_bindings = tuple(
            sorted(
                bindings,
                key=lambda item: (item.section_id, item.character_start, item.binding_id),
            )
        )
        content_hash = report_numerical_content_hash(report)
        validation_hash = report_numerical_validation_hash(
            report_id=report.report_id,
            report_content_hash=content_hash,
            bindings=ordered_bindings,
            calculation_ids=used_calculation_ids,
            validator_version=VALIDATOR_VERSION,
        )
        return ReportNumericalValidation(
            validation_id=f"report-numerical-validation:{validation_hash}",
            report_id=report.report_id,
            report_content_hash=content_hash,
            bindings=ordered_bindings,
            calculation_ids=used_calculation_ids,
            validator_version=VALIDATOR_VERSION,
            passed=True,
            validation_hash=validation_hash,
            validated_at=validated_at,
        )

    def _validate_lineage(
        self,
        *,
        report: ReportDraft,
        section_id: str,
        binding: ReportNumberBinding,
        calculation_by_id: dict[str, CalculationManifest],
    ) -> None:
        if binding.source is ReportNumberSource.CALCULATION:
            calculation = calculation_by_id.get(binding.source_id)
            if calculation is None:
                raise ReportNumericalValidatorError("calculation binding does not resolve")
            self._calculator.revalidate(calculation)
            if calculation.output_value != binding.value or calculation.output_unit != binding.unit:
                raise ReportNumericalValidatorError(
                    "calculation output does not match report number"
                )
            return

        citation = next(
            (item for item in report.citations if item.citation_id == binding.source_id), None
        )
        if citation is None or citation.role is not CitationRole.DIRECT_SUPPORT:
            raise ReportNumericalValidatorError(
                "citation binding does not resolve to direct support"
            )
        section = next(item for item in report.sections if item.section_id == section_id)
        if citation.assertion_id not in section.assertion_ids:
            raise ReportNumericalValidatorError("citation assertion is not bound to report section")
        assertion = next(
            item for item in report.assertions if item.assertion_id == citation.assertion_id
        )
        if binding.display_text not in assertion.statement:
            raise ReportNumericalValidatorError("cited number is absent from its assertion")
