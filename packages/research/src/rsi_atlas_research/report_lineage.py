"""Fail-closed sentence-level assertion and citation lineage."""

from __future__ import annotations

from datetime import datetime
from hashlib import sha256

from rsi_atlas_contracts import (
    CitationRole,
    ReportDraft,
    ReportLineageValidation,
    ReportNumericalValidation,
    ReportSentenceBinding,
    report_lineage_validation_hash,
    report_numerical_content_hash,
    report_sentence_binding_id,
)

VALIDATOR_VERSION = "rsi-atlas-report-lineage-validator/1.0.0"


class ReportLineageValidatorError(ValueError):
    """Raised when any rendered prose lacks exact assertion/citation lineage."""


def bind_exact_assertion_sentences(
    *, report: ReportDraft, numerical: ReportNumericalValidation
) -> tuple[ReportSentenceBinding, ...]:
    if numerical.report_id != report.report_id:
        raise ReportLineageValidatorError("numerical validation report mismatch")
    assertion_by_id = {item.assertion_id: item for item in report.assertions}
    citations_by_assertion: dict[str, list[str]] = {}
    for citation in report.citations:
        if citation.role is CitationRole.DIRECT_SUPPORT:
            citations_by_assertion.setdefault(citation.assertion_id, []).append(
                citation.citation_id
            )
    bindings: list[ReportSentenceBinding] = []
    for section in report.sections:
        cursor = 0
        for assertion_id in section.assertion_ids:
            statement = assertion_by_id[assertion_id].statement
            start = section.prose.find(statement, cursor)
            if start < 0 or section.prose[cursor:start].strip():
                raise ReportLineageValidatorError("unbound report prose")
            end = start + len(statement)
            citation_ids = tuple(citations_by_assertion.get(assertion_id, ()))
            if not citation_ids:
                raise ReportLineageValidatorError("sentence has no direct-support citation")
            numerical_ids = tuple(
                item.binding_id
                for item in numerical.bindings
                if item.section_id == section.section_id
                and item.character_start >= start
                and item.character_end <= end
            )
            sentence_hash = sha256(section.prose[start:end].encode("utf-8")).hexdigest()
            binding_id = report_sentence_binding_id(
                section_id=section.section_id,
                character_start=start,
                character_end=end,
                sentence_hash=sentence_hash,
                assertion_ids=(assertion_id,),
                citation_ids=citation_ids,
                numerical_binding_ids=numerical_ids,
            )
            bindings.append(
                ReportSentenceBinding(
                    binding_id=binding_id,
                    section_id=section.section_id,
                    character_start=start,
                    character_end=end,
                    sentence_hash=sentence_hash,
                    assertion_ids=(assertion_id,),
                    citation_ids=citation_ids,
                    numerical_binding_ids=numerical_ids,
                )
            )
            cursor = end
        if section.prose[cursor:].strip():
            raise ReportLineageValidatorError("unbound report prose")
    return tuple(bindings)


class ReportLineageValidator:
    """Validate lossless prose coverage and exact assertion/citation dependencies."""

    def validate(
        self,
        *,
        report: ReportDraft,
        numerical: ReportNumericalValidation,
        bindings: tuple[ReportSentenceBinding, ...],
        validated_at: datetime,
    ) -> ReportLineageValidation:
        report = ReportDraft.model_validate_json(report.model_dump_json())
        numerical = ReportNumericalValidation.model_validate_json(numerical.model_dump_json())
        bindings = tuple(
            ReportSentenceBinding.model_validate_json(item.model_dump_json()) for item in bindings
        )
        content_hash = report_numerical_content_hash(report)
        if numerical.report_id != report.report_id or numerical.report_content_hash != content_hash:
            raise ReportLineageValidatorError("numerical validation does not match report content")

        assertion_by_id = {item.assertion_id: item for item in report.assertions}
        citation_by_id = {item.citation_id: item for item in report.citations}
        numerical_by_id = {item.binding_id: item for item in numerical.bindings}
        ordered = tuple(sorted(bindings, key=lambda item: (item.section_id, item.character_start)))
        consumed: set[str] = set()
        for section in report.sections:
            section_bindings = [item for item in ordered if item.section_id == section.section_id]
            cursor = 0
            for binding in section_bindings:
                if (
                    binding.character_start < cursor
                    or section.prose[cursor : binding.character_start].strip()
                ):
                    raise ReportLineageValidatorError("unbound report prose")
                text = section.prose[binding.character_start : binding.character_end]
                if sha256(text.encode("utf-8")).hexdigest() != binding.sentence_hash:
                    raise ReportLineageValidatorError("sentence text hash does not match report")
                if not set(binding.assertion_ids).issubset(section.assertion_ids):
                    raise ReportLineageValidatorError(
                        "sentence assertion is outside report section"
                    )
                expected_text = " ".join(
                    assertion_by_id[item].statement for item in binding.assertion_ids
                )
                if text.strip() != expected_text:
                    raise ReportLineageValidatorError("sentence introduces unsupported prose")
                cited_assertions: set[str] = set()
                for citation_id in binding.citation_ids:
                    citation = citation_by_id.get(citation_id)
                    if citation is None or citation.role is not CitationRole.DIRECT_SUPPORT:
                        raise ReportLineageValidatorError("sentence citation does not resolve")
                    if citation.assertion_id not in binding.assertion_ids:
                        raise ReportLineageValidatorError("sentence citation assertion mismatch")
                    cited_assertions.add(citation.assertion_id)
                if cited_assertions != set(binding.assertion_ids):
                    raise ReportLineageValidatorError("sentence assertion lacks direct citation")
                expected_numerical = {
                    item.binding_id
                    for item in numerical.bindings
                    if item.section_id == section.section_id
                    and item.character_start >= binding.character_start
                    and item.character_end <= binding.character_end
                }
                if set(binding.numerical_binding_ids) != expected_numerical:
                    raise ReportLineageValidatorError("sentence numerical lineage is incomplete")
                if not set(binding.numerical_binding_ids).issubset(numerical_by_id):
                    raise ReportLineageValidatorError("sentence numerical binding does not resolve")
                consumed.add(binding.binding_id)
                cursor = binding.character_end
            if section.prose[cursor:].strip():
                raise ReportLineageValidatorError("unbound report prose")
        if consumed != {item.binding_id for item in ordered}:
            raise ReportLineageValidatorError("sentence binding references unknown section")

        validation_hash = report_lineage_validation_hash(
            report_id=report.report_id,
            report_content_hash=content_hash,
            numerical_validation_id=numerical.validation_id,
            bindings=ordered,
            validator_version=VALIDATOR_VERSION,
        )
        return ReportLineageValidation(
            validation_id=f"report-lineage-validation:{validation_hash}",
            report_id=report.report_id,
            report_content_hash=content_hash,
            numerical_validation_id=numerical.validation_id,
            bindings=ordered,
            validator_version=VALIDATOR_VERSION,
            passed=True,
            validation_hash=validation_hash,
            validated_at=validated_at,
        )

    def revalidate(
        self,
        *,
        report: ReportDraft,
        numerical: ReportNumericalValidation,
        validation: ReportLineageValidation,
    ) -> ReportLineageValidation:
        frozen = ReportLineageValidation.model_validate_json(validation.model_dump_json())
        reproduced = self.validate(
            report=report,
            numerical=numerical,
            bindings=frozen.bindings,
            validated_at=frozen.validated_at,
        )
        if reproduced != frozen:
            raise ReportLineageValidatorError(
                "stored report lineage validation does not reproduce exactly"
            )
        return frozen
