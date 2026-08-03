"""Report-level numerical lineage and revalidation tests."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID

import pytest
from rsi_atlas_contracts import (
    ArtifactCommandContext,
    CalculationInput,
    CalculationOperation,
    CitationBinding,
    CitationRole,
    EvidencePacket,
    ReportDraft,
    ReportNumberBinding,
    ReportNumberSource,
    ReportPublicationOutcome,
    ReportSection,
    ResearchAssertion,
    ReviewAction,
    calculation_input_id,
    citation_binding_id,
    report_draft_id,
    report_number_binding_id,
    research_assertion_id,
)
from rsi_atlas_research import (
    CalculationError,
    DeterministicCalculator,
    ReportGateError,
    ReportLineageValidator,
    ReportNumericalValidator,
    ReportNumericalValidatorError,
    ResearchOrchestrator,
    bind_cited_source_numbers,
    bind_exact_assertion_sentences,
)

NOW = datetime(2026, 8, 3, 12, 0, tzinfo=UTC)
RUN_ID = "retrievalrun:" + ("1" * 64)
FINDING_ID = "finding:" + ("2" * 64)
CHUNK_ID = "chunk:" + ("3" * 64)
SOURCE_HASH = "4" * 64
QUALIFICATION_HASH = "5" * 64
CONTEXT = ArtifactCommandContext(
    tenant_id=UUID("00000000-0000-4000-8000-000000000001"),
    workspace_id=UUID("00000000-0000-4000-8000-000000000002"),
    actor_id=UUID("00000000-0000-4000-8000-000000000003"),
    trace_id=UUID("00000000-0000-4000-8000-000000000004"),
)


def _calculation_input(*, source_ref: str, value: str) -> CalculationInput:
    input_id = calculation_input_id(
        source_ref=source_ref,
        source_hash=SOURCE_HASH,
        value=value,
        unit="usd",
        observed_at=NOW,
    )
    return CalculationInput(
        input_id=input_id,
        source_ref=source_ref,
        source_hash=SOURCE_HASH,
        value=value,
        unit="usd",
        observed_at=NOW,
    )


def _report(*, prose: str) -> ReportDraft:
    assertion_id = research_assertion_id(
        run_id=RUN_ID,
        finding_id=FINDING_ID,
        statement=prose,
        supporting_chunk_ids=(CHUNK_ID,),
    )
    assertion = ResearchAssertion(
        assertion_id=assertion_id,
        run_id=RUN_ID,
        finding_id=FINDING_ID,
        statement=prose,
        supporting_chunk_ids=(CHUNK_ID,),
        confidence=0.9,
    )
    citation_id = citation_binding_id(
        assertion_id=assertion_id,
        chunk_id=CHUNK_ID,
        role=CitationRole.DIRECT_SUPPORT,
        excerpt_hash=SOURCE_HASH,
    )
    citation = CitationBinding(
        citation_id=citation_id,
        assertion_id=assertion_id,
        chunk_id=CHUNK_ID,
        role=CitationRole.DIRECT_SUPPORT,
        excerpt_hash=SOURCE_HASH,
        locator="page:1",
    )
    report_id = report_draft_id(
        run_id=RUN_ID,
        title="Numerical report",
        version=1,
        assertions=(assertion,),
        citations=(citation,),
    )
    return ReportDraft(
        report_id=report_id,
        run_id=RUN_ID,
        context=CONTEXT,
        title="Numerical report",
        sections=(
            ReportSection(
                section_id="findings",
                title="Findings",
                prose=prose,
                assertion_ids=(assertion_id,),
            ),
        ),
        assertions=(assertion,),
        citations=(citation,),
        outcome=ReportPublicationOutcome.AWAIT_ANALYST_REVIEW,
        version=1,
        recorded_at=NOW,
    )


def _binding(
    *,
    report: ReportDraft,
    display_text: str,
    value: str,
    unit: str,
    source: ReportNumberSource,
    source_id: str,
) -> ReportNumberBinding:
    prose = report.sections[0].prose
    start = prose.index(display_text)
    end = start + len(display_text)
    binding_id = report_number_binding_id(
        section_id="findings",
        character_start=start,
        character_end=end,
        display_text=display_text,
        value=value,
        unit=unit,
        source=source,
        source_id=source_id,
    )
    return ReportNumberBinding(
        binding_id=binding_id,
        section_id="findings",
        character_start=start,
        character_end=end,
        display_text=display_text,
        value=value,
        unit=unit,
        source=source,
        source_id=source_id,
    )


def test_calculated_report_number_revalidates_from_frozen_inputs() -> None:
    calculator = DeterministicCalculator(qualification_hash=QUALIFICATION_HASH)
    calculation = calculator.execute(
        operation=CalculationOperation.PERCENT_CHANGE,
        inputs=(
            _calculation_input(source_ref="observation:previous", value="80"),
            _calculation_input(source_ref="observation:current", value="100"),
        ),
        as_of=NOW,
        recorded_at=NOW,
    )
    report = _report(prose="Treasury increased 25% at the frozen cutoff.")
    binding = _binding(
        report=report,
        display_text="25%",
        value="25",
        unit="percent",
        source=ReportNumberSource.CALCULATION,
        source_id=calculation.calculation_id,
    )

    validation = ReportNumericalValidator(calculator=calculator).validate(
        report=report,
        bindings=(binding,),
        calculations=(calculation,),
        validated_at=NOW,
    )

    assert validation.report_id == report.report_id
    assert validation.calculation_ids == (calculation.calculation_id,)
    assert validation.passed is True


def test_missing_number_binding_fails_closed() -> None:
    report = _report(prose="Treasury increased 25% at the frozen cutoff.")

    with pytest.raises(ReportNumericalValidatorError, match="unbound report number"):
        ReportNumericalValidator(
            calculator=DeterministicCalculator(qualification_hash=QUALIFICATION_HASH)
        ).validate(report=report, bindings=(), calculations=(), validated_at=NOW)


def test_report_edit_invalidates_existing_number_binding() -> None:
    report = _report(prose="Treasury increased 25% at the frozen cutoff.")
    citation = report.citations[0]
    binding = _binding(
        report=report,
        display_text="25%",
        value="25",
        unit="percent",
        source=ReportNumberSource.CITATION,
        source_id=citation.citation_id,
    )
    edited = _report(prose="Treasury increased 26% at the frozen cutoff.")

    with pytest.raises(ReportNumericalValidatorError, match="binding does not match report text"):
        ReportNumericalValidator(
            calculator=DeterministicCalculator(qualification_hash=QUALIFICATION_HASH)
        ).validate(report=edited, bindings=(binding,), calculations=(), validated_at=NOW)


def test_cited_source_number_requires_matching_assertion_and_citation() -> None:
    report = _report(prose="Token unlocks begin in 2027.")
    bindings = bind_cited_source_numbers(report)

    validation = ReportNumericalValidator(
        calculator=DeterministicCalculator(qualification_hash=QUALIFICATION_HASH)
    ).validate(report=report, bindings=bindings, calculations=(), validated_at=NOW)

    assert validation.passed is True
    assert bindings[0].unit == "source_literal"


def test_revalidation_rejects_a_different_calculator_qualification() -> None:
    calculator = DeterministicCalculator(qualification_hash=QUALIFICATION_HASH)
    calculation = calculator.execute(
        operation=CalculationOperation.RATIO,
        inputs=(
            _calculation_input(source_ref="observation:numerator", value="100"),
            _calculation_input(source_ref="observation:denominator", value="80"),
        ),
        as_of=NOW,
        recorded_at=NOW,
    )
    report = _report(prose="The exact ratio is 1.25.")
    binding = _binding(
        report=report,
        display_text="1.25",
        value="1.25",
        unit="ratio",
        source=ReportNumberSource.CALCULATION,
        source_id=calculation.calculation_id,
    )

    with pytest.raises(CalculationError, match="qualification hash is not active"):
        ReportNumericalValidator(
            calculator=DeterministicCalculator(qualification_hash="6" * 64)
        ).validate(
            report=report,
            bindings=(binding,),
            calculations=(calculation,),
            validated_at=NOW,
        )


class _ReviewStore:
    def __init__(
        self,
        numerical: object | None,
        lineage: object | None = None,
        citation: object | None = None,
    ) -> None:
        self.numerical = numerical
        self.lineage = lineage
        self.citation = citation
        self.saved_decisions: list[object] = []

    def get_numerical_validation(self, *, context: object, report_id: str) -> object | None:
        del context, report_id
        return self.numerical

    def get_lineage_validation(self, *, context: object, report_id: str) -> object | None:
        del context, report_id
        return self.lineage

    def get_citation_validation(self, *, context: object, report_id: str) -> object | None:
        del context, report_id
        return self.citation

    def replay_snapshot(self, *, context: object, run_id: str) -> object:
        del context, run_id
        packet = EvidencePacket.model_construct(items=(SimpleNamespace(chunk_id=CHUNK_ID),))
        return SimpleNamespace(result=packet)

    def save_review(self, *, context: object, decision: object) -> object:
        del context
        self.saved_decisions.append(decision)
        return decision


class _CitationValidator:
    def revalidate(self, **kwargs: object) -> None:
        del kwargs


class _CitationSourceResolver:
    def resolve(self, **kwargs: object) -> object:
        del kwargs
        return object()


def test_direct_review_requires_and_revalidates_durable_numerical_gate() -> None:
    report = _report(prose="Token unlocks begin in 2027.")
    calculator = DeterministicCalculator(qualification_hash=QUALIFICATION_HASH)
    validator = ReportNumericalValidator(calculator=calculator)
    validation = validator.validate(
        report=report,
        bindings=bind_cited_source_numbers(report),
        calculations=(),
        validated_at=NOW,
    )
    lineage_validator = ReportLineageValidator()
    lineage = lineage_validator.validate(
        report=report,
        numerical=validation,
        bindings=bind_exact_assertion_sentences(report=report, numerical=validation),
        validated_at=NOW,
    )
    citation = object()
    store = _ReviewStore((validation, ()), lineage, citation)
    orchestrator = ResearchOrchestrator(  # type: ignore[arg-type]
        retrieval=object(),
        store=store,
        numerical_validator=validator,
        citation_validator=_CitationValidator(),  # type: ignore[arg-type]
        citation_source_resolver=_CitationSourceResolver(),  # type: ignore[arg-type]
        lineage_validator=lineage_validator,
    )

    decision = orchestrator.review_report(
        query=SimpleNamespace(context=CONTEXT),  # type: ignore[arg-type]
        report=report,
        action=ReviewAction.APPROVE,
        rationale="Numerical and citation lineage revalidated.",
        now=NOW,
    )

    assert decision.report_id == report.report_id
    assert store.saved_decisions == [decision]

    wrong_scope = report.model_copy(
        update={
            "context": CONTEXT.model_copy(
                update={"workspace_id": UUID("00000000-0000-4000-8000-000000000099")}
            )
        }
    )
    with pytest.raises(ReportGateError, match="context does not match"):
        orchestrator.review_report(
            query=SimpleNamespace(context=CONTEXT),  # type: ignore[arg-type]
            report=wrong_scope,
            action=ReviewAction.APPROVE,
            rationale="Must not cross workspace scope.",
            now=NOW,
        )

    missing = ResearchOrchestrator(  # type: ignore[arg-type]
        retrieval=object(),
        store=_ReviewStore(None),
        numerical_validator=validator,
        citation_validator=_CitationValidator(),  # type: ignore[arg-type]
        citation_source_resolver=_CitationSourceResolver(),  # type: ignore[arg-type]
        lineage_validator=lineage_validator,
    )
    with pytest.raises(ReportGateError, match="requires durable numerical validation"):
        missing.review_report(
            query=SimpleNamespace(context=CONTEXT),  # type: ignore[arg-type]
            report=report,
            action=ReviewAction.APPROVE,
            rationale="Should remain blocked.",
            now=NOW,
        )

    missing_lineage = ResearchOrchestrator(  # type: ignore[arg-type]
        retrieval=object(),
        store=_ReviewStore((validation, ()), citation=citation),
        numerical_validator=validator,
        citation_validator=_CitationValidator(),  # type: ignore[arg-type]
        citation_source_resolver=_CitationSourceResolver(),  # type: ignore[arg-type]
        lineage_validator=lineage_validator,
    )
    with pytest.raises(ReportGateError, match="requires durable report lineage validation"):
        missing_lineage.review_report(
            query=SimpleNamespace(context=CONTEXT),  # type: ignore[arg-type]
            report=report,
            action=ReviewAction.APPROVE,
            rationale="Should remain blocked.",
            now=NOW,
        )

    missing_citation = ResearchOrchestrator(  # type: ignore[arg-type]
        retrieval=object(),
        store=_ReviewStore((validation, ()), lineage),
        numerical_validator=validator,
        citation_validator=_CitationValidator(),  # type: ignore[arg-type]
        citation_source_resolver=_CitationSourceResolver(),  # type: ignore[arg-type]
        lineage_validator=lineage_validator,
    )
    with pytest.raises(ReportGateError, match="requires durable citation validation"):
        missing_citation.review_report(
            query=SimpleNamespace(context=CONTEXT),  # type: ignore[arg-type]
            report=report,
            action=ReviewAction.APPROVE,
            rationale="Should remain blocked.",
            now=NOW,
        )


def test_non_publishing_review_records_failed_candidate_without_validation() -> None:
    report = _report(prose="Token unlocks may begin in 2027.")
    store = _ReviewStore(None)
    orchestrator = ResearchOrchestrator(  # type: ignore[arg-type]
        retrieval=object(),
        store=store,
    )

    decision = orchestrator.review_report(
        query=SimpleNamespace(context=CONTEXT),  # type: ignore[arg-type]
        report=report,
        action=ReviewAction.MARK_UNRESOLVED,
        rationale="The second bounded repair still failed citation validation.",
        now=NOW,
    )

    assert decision.report_id == report.report_id
    assert decision.action is ReviewAction.MARK_UNRESOLVED
    assert store.saved_decisions == [decision]
