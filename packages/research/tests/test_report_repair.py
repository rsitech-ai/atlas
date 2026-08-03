"""Bounded targeted report repair tests."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
from rsi_atlas_contracts import (
    ArtifactCommandContext,
    CitationBinding,
    CitationRole,
    ReportDraft,
    ReportNumberBinding,
    ReportNumberSource,
    ReportPublicationOutcome,
    ReportRepairDisposition,
    ReportRepairFailureKind,
    ReportSection,
    ResearchAssertion,
    citation_binding_id,
    report_draft_id,
    report_number_binding_id,
    research_assertion_id,
)
from rsi_atlas_research import (
    ReportRepairError,
    assess_report_repair_candidate,
    create_report_repair_task,
)

NOW = datetime(2026, 8, 3, 15, 0, tzinfo=UTC)
CONTEXT = ArtifactCommandContext(
    tenant_id=UUID("00000000-0000-4000-8000-000000000001"),
    workspace_id=UUID("00000000-0000-4000-8000-000000000002"),
    actor_id=UUID("00000000-0000-4000-8000-000000000003"),
    trace_id=UUID("00000000-0000-4000-8000-000000000004"),
)
RUN_ID = "retrievalrun:" + ("1" * 64)
CHUNK_ID = "chunk:" + ("2" * 64)
FINDING_ID = "finding:" + ("3" * 64)
CALCULATION_ID = "calculation:" + ("4" * 64)


def _report(*, version: int = 1, frozen_title: str = "Summary") -> ReportDraft:
    statement = "The exact ratio is 1.25."
    assertion_id = research_assertion_id(
        run_id=RUN_ID,
        finding_id=FINDING_ID,
        statement=statement,
        supporting_chunk_ids=(CHUNK_ID,),
    )
    assertion = ResearchAssertion(
        assertion_id=assertion_id,
        run_id=RUN_ID,
        finding_id=FINDING_ID,
        statement=statement,
        supporting_chunk_ids=(CHUNK_ID,),
        confidence=0.9,
    )
    citation = CitationBinding(
        citation_id=citation_binding_id(
            assertion_id=assertion_id,
            chunk_id=CHUNK_ID,
            role=CitationRole.DIRECT_SUPPORT,
            excerpt_hash="5" * 64,
        ),
        assertion_id=assertion_id,
        chunk_id=CHUNK_ID,
        role=CitationRole.DIRECT_SUPPORT,
        excerpt_hash="5" * 64,
        locator="page:1",
    )
    sections = (
        ReportSection(
            section_id="summary",
            title=frozen_title,
            prose=statement,
            assertion_ids=(assertion_id,),
        ),
        ReportSection(
            section_id="findings",
            title="Findings",
            prose=statement,
            assertion_ids=(assertion_id,),
        ),
    )
    return ReportDraft(
        report_id=report_draft_id(
            run_id=RUN_ID,
            title="Repair report",
            version=version,
            assertions=(assertion,),
            citations=(citation,),
        ),
        run_id=RUN_ID,
        context=CONTEXT,
        title="Repair report",
        sections=sections,
        assertions=(assertion,),
        citations=(citation,),
        outcome=ReportPublicationOutcome.AWAIT_ANALYST_REVIEW,
        version=version,
        recorded_at=NOW,
    )


def _binding(*, value: str = "1.25") -> ReportNumberBinding:
    display_text = "1.25"
    start = _report().sections[1].prose.index(display_text)
    binding_id = report_number_binding_id(
        section_id="findings",
        character_start=start,
        character_end=start + len(display_text),
        display_text=display_text,
        value=value,
        unit="ratio",
        source=ReportNumberSource.CALCULATION,
        source_id=CALCULATION_ID,
    )
    return ReportNumberBinding(
        binding_id=binding_id,
        section_id="findings",
        character_start=start,
        character_end=start + len(display_text),
        display_text=display_text,
        value=value,
        unit="ratio",
        source=ReportNumberSource.CALCULATION,
        source_id=CALCULATION_ID,
    )


def test_repair_task_freezes_unaffected_sections_and_is_bounded() -> None:
    report = _report()
    task = create_report_repair_task(
        report=report,
        round_number=1,
        failure_kind=ReportRepairFailureKind.OVERSTRONG_WORDING,
        affected_section_ids=("findings",),
        numerical_bindings=(_binding(),),
        deterministic_failure_codes=("unsupported_claim",),
        created_at=NOW,
    )

    assert task.round_number == 1
    assert tuple(item.section_id for item in task.frozen_sections) == ("summary",)
    assert task.authoritative_calculation_ids == (CALCULATION_ID,)

    with pytest.raises(ValueError, match="less than or equal to 2"):
        create_report_repair_task(
            report=report,
            round_number=3,
            failure_kind=ReportRepairFailureKind.OVERSTRONG_WORDING,
            affected_section_ids=("findings",),
            numerical_bindings=(_binding(),),
            deterministic_failure_codes=("unsupported_claim",),
            created_at=NOW,
        )


def test_repair_rejects_frozen_section_or_calculation_mutation() -> None:
    report = _report()
    task = create_report_repair_task(
        report=report,
        round_number=1,
        failure_kind=ReportRepairFailureKind.OVERSTRONG_WORDING,
        affected_section_ids=("findings",),
        numerical_bindings=(_binding(),),
        deterministic_failure_codes=("unsupported_claim",),
        created_at=NOW,
    )

    with pytest.raises(ReportRepairError, match="frozen section"):
        assess_report_repair_candidate(
            task=task,
            original=report,
            candidate=_report(version=2, frozen_title="Changed summary"),
            original_numerical_bindings=(_binding(),),
            candidate_numerical_bindings=(_binding(),),
            evaluated_at=NOW,
        )
    with pytest.raises(ReportRepairError, match="authoritative calculation"):
        assess_report_repair_candidate(
            task=task,
            original=report,
            candidate=_report(version=2),
            original_numerical_bindings=(_binding(),),
            candidate_numerical_bindings=(_binding(value="1.26"),),
            evaluated_at=NOW,
        )


def test_repair_candidate_can_only_request_full_revalidation() -> None:
    report = _report()
    task = create_report_repair_task(
        report=report,
        round_number=2,
        failure_kind=ReportRepairFailureKind.UNSUPPORTED_CLAIM,
        affected_section_ids=("findings",),
        numerical_bindings=(_binding(),),
        deterministic_failure_codes=("unsupported_claim",),
        created_at=NOW,
    )

    assessment = assess_report_repair_candidate(
        task=task,
        original=report,
        candidate=_report(version=2),
        original_numerical_bindings=(_binding(),),
        candidate_numerical_bindings=(_binding(),),
        evaluated_at=NOW,
    )

    assert assessment.disposition is ReportRepairDisposition.REQUIRES_FULL_REVALIDATION
    assert assessment.deterministic_failures_cleared is False
    assert assessment.next_round_allowed is False
