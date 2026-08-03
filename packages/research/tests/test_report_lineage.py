"""Sentence-level assertion, citation, and numerical lineage tests."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
from rsi_atlas_contracts import (
    ArtifactCommandContext,
    CitationBinding,
    CitationRole,
    ReportDraft,
    ReportPublicationOutcome,
    ReportSection,
    ResearchAssertion,
    citation_binding_id,
    report_draft_id,
    research_assertion_id,
)
from rsi_atlas_research import (
    AUTOMATED_DEVELOPMENT_QUALIFICATION_HASH,
    DeterministicCalculator,
    ReportLineageValidator,
    ReportLineageValidatorError,
    ReportNumericalValidator,
    bind_cited_source_numbers,
    bind_exact_assertion_sentences,
)

NOW = datetime(2026, 8, 3, 12, 0, tzinfo=UTC)
RUN_ID = "retrievalrun:" + ("1" * 64)
FINDING_ID = "finding:" + ("2" * 64)
CHUNK_ID = "chunk:" + ("3" * 64)
EXCERPT_HASH = "4" * 64
CONTEXT = ArtifactCommandContext(
    tenant_id=UUID("00000000-0000-4000-8000-000000000001"),
    workspace_id=UUID("00000000-0000-4000-8000-000000000002"),
    actor_id=UUID("00000000-0000-4000-8000-000000000003"),
    trace_id=UUID("00000000-0000-4000-8000-000000000004"),
)


def _report(*, assertion_statement: str, prose: str) -> ReportDraft:
    assertion_id = research_assertion_id(
        run_id=RUN_ID,
        finding_id=FINDING_ID,
        statement=assertion_statement,
        supporting_chunk_ids=(CHUNK_ID,),
    )
    assertion = ResearchAssertion(
        assertion_id=assertion_id,
        run_id=RUN_ID,
        finding_id=FINDING_ID,
        statement=assertion_statement,
        supporting_chunk_ids=(CHUNK_ID,),
        confidence=0.9,
    )
    citation_id = citation_binding_id(
        assertion_id=assertion_id,
        chunk_id=CHUNK_ID,
        role=CitationRole.DIRECT_SUPPORT,
        excerpt_hash=EXCERPT_HASH,
    )
    citation = CitationBinding(
        citation_id=citation_id,
        assertion_id=assertion_id,
        chunk_id=CHUNK_ID,
        role=CitationRole.DIRECT_SUPPORT,
        excerpt_hash=EXCERPT_HASH,
        locator="page:1",
    )
    return ReportDraft(
        report_id=report_draft_id(
            run_id=RUN_ID,
            title="Lineage report",
            version=1,
            assertions=(assertion,),
            citations=(citation,),
        ),
        run_id=RUN_ID,
        context=CONTEXT,
        title="Lineage report",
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


def _numerical_validation(report: ReportDraft):
    calculator = DeterministicCalculator(
        qualification_hash=AUTOMATED_DEVELOPMENT_QUALIFICATION_HASH
    )
    return ReportNumericalValidator(calculator=calculator).validate(
        report=report,
        bindings=bind_cited_source_numbers(report),
        calculations=(),
        validated_at=NOW,
    )


def test_exact_assertion_sentence_freezes_complete_lineage() -> None:
    statement = "Token unlocks begin in 2027."
    report = _report(assertion_statement=statement, prose=statement)
    numerical = _numerical_validation(report)
    bindings = bind_exact_assertion_sentences(report=report, numerical=numerical)

    validation = ReportLineageValidator().validate(
        report=report,
        numerical=numerical,
        bindings=bindings,
        validated_at=NOW,
    )

    assert validation.report_id == report.report_id
    assert validation.numerical_validation_id == numerical.validation_id
    assert validation.bindings[0].assertion_ids == (report.assertions[0].assertion_id,)
    assert validation.bindings[0].citation_ids == (report.citations[0].citation_id,)


def test_prose_only_material_claim_fails_closed() -> None:
    statement = "Token unlocks begin in 2027."
    report = _report(
        assertion_statement=statement,
        prose=f"{statement} This guarantees price gains.",
    )
    numerical = _numerical_validation(report)

    with pytest.raises(ReportLineageValidatorError, match="unbound report prose"):
        bind_exact_assertion_sentences(report=report, numerical=numerical)


def test_report_edit_invalidates_frozen_sentence_span() -> None:
    statement = "Token unlocks begin in 2027."
    report = _report(assertion_statement=statement, prose=statement)
    numerical = _numerical_validation(report)
    bindings = bind_exact_assertion_sentences(report=report, numerical=numerical)
    edited = _report(
        assertion_statement="Token unlocks begin in 2028.",
        prose="Token unlocks begin in 2028.",
    )
    edited_numerical = _numerical_validation(edited)

    with pytest.raises(ReportLineageValidatorError, match="sentence text hash"):
        ReportLineageValidator().validate(
            report=edited,
            numerical=edited_numerical,
            bindings=bindings,
            validated_at=NOW,
        )
