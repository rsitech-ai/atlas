"""Bounded targeted report repair tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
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
    ReportRepairNextAction,
    ReportRepairRevalidationOutcome,
    ReportSection,
    ResearchAssertion,
    citation_binding_id,
    report_draft_id,
    report_number_binding_id,
    research_assertion_id,
)
from rsi_atlas_research import (
    ReportRepairCoordinator,
    ReportRepairError,
    ReportRepairRetrievalRequired,
    assess_report_repair_candidate,
    create_report_repair_task,
    record_report_repair_revalidation,
)
from rsi_atlas_research.citation_dependencies import CitationDependencyValidatorError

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


def _report(
    *,
    version: int = 1,
    frozen_title: str = "Summary",
    findings_title: str = "Findings",
) -> ReportDraft:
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
            title=findings_title,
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
    assert task.task_id == (
        "report-repair:c542e6aa2a2947900cfe7dafebca6a65e39025c043cd90e12c026df61a1991aa"
    )
    legacy_payload = task.model_dump(mode="python")
    legacy_payload.pop("prior_revalidation_id")
    assert type(task).model_validate(legacy_payload) == task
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
            candidate=_report(version=2, findings_title="Revised findings"),
            original_numerical_bindings=(_binding(),),
            candidate_numerical_bindings=(_binding(value="1.26"),),
            evaluated_at=NOW,
        )
    with pytest.raises(ReportRepairError, match="does not change an affected section"):
        assess_report_repair_candidate(
            task=task,
            original=report,
            candidate=_report(version=2),
            original_numerical_bindings=(_binding(),),
            candidate_numerical_bindings=(_binding(),),
            evaluated_at=NOW,
        )


def test_repair_candidate_can_only_request_full_revalidation() -> None:
    report = _report()
    task = create_report_repair_task(
        report=report,
        round_number=1,
        failure_kind=ReportRepairFailureKind.UNSUPPORTED_CLAIM,
        affected_section_ids=("findings",),
        numerical_bindings=(_binding(),),
        deterministic_failure_codes=("unsupported_claim",),
        created_at=NOW,
    )

    assessment = assess_report_repair_candidate(
        task=task,
        original=report,
        candidate=_report(version=2, findings_title="Revised findings"),
        original_numerical_bindings=(_binding(),),
        candidate_numerical_bindings=(_binding(),),
        evaluated_at=NOW,
    )

    assert assessment.disposition is ReportRepairDisposition.REQUIRES_FULL_REVALIDATION
    assert assessment.deterministic_failures_cleared is False
    assert assessment.next_round_allowed is True


def test_first_failed_revalidation_is_the_only_authority_for_round_two() -> None:
    original = _report()
    candidate = _report(version=2, findings_title="Revised findings")
    task = create_report_repair_task(
        report=original,
        round_number=1,
        failure_kind=ReportRepairFailureKind.UNSUPPORTED_CLAIM,
        affected_section_ids=("findings",),
        numerical_bindings=(_binding(),),
        deterministic_failure_codes=("unsupported_claim",),
        created_at=NOW,
    )
    assessment = assess_report_repair_candidate(
        task=task,
        original=original,
        candidate=candidate,
        original_numerical_bindings=(_binding(),),
        candidate_numerical_bindings=(_binding(),),
        evaluated_at=NOW,
    )
    failed = record_report_repair_revalidation(
        task=task,
        assessment=assessment,
        numerical_validation_id="report-numerical-validation:" + ("6" * 64),
        citation_validation_id=None,
        lineage_validation_id=None,
        deterministic_failure_codes=("unsupported_claim",),
        evaluated_at=NOW,
    )

    assert failed.outcome is ReportRepairRevalidationOutcome.FAILED
    assert failed.next_action is ReportRepairNextAction.START_SECOND_REPAIR
    second = create_report_repair_task(
        report=candidate,
        round_number=2,
        failure_kind=ReportRepairFailureKind.UNSUPPORTED_CLAIM,
        affected_section_ids=("findings",),
        numerical_bindings=(_binding(),),
        deterministic_failure_codes=("unsupported_claim",),
        created_at=NOW,
        prior_revalidation=failed,
    )
    assert second.prior_revalidation_id == failed.revalidation_id

    with pytest.raises(ReportRepairError, match="failed round-one revalidation"):
        create_report_repair_task(
            report=candidate,
            round_number=2,
            failure_kind=ReportRepairFailureKind.UNSUPPORTED_CLAIM,
            affected_section_ids=("findings",),
            numerical_bindings=(_binding(),),
            deterministic_failure_codes=("unsupported_claim",),
            created_at=NOW,
        )


def test_second_failed_revalidation_requires_human_review() -> None:
    original = _report()
    first_candidate = _report(version=2, findings_title="Revised findings")
    first_task = create_report_repair_task(
        report=original,
        round_number=1,
        failure_kind=ReportRepairFailureKind.UNSUPPORTED_CLAIM,
        affected_section_ids=("findings",),
        numerical_bindings=(_binding(),),
        deterministic_failure_codes=("unsupported_claim",),
        created_at=NOW,
    )
    first_assessment = assess_report_repair_candidate(
        task=first_task,
        original=original,
        candidate=first_candidate,
        original_numerical_bindings=(_binding(),),
        candidate_numerical_bindings=(_binding(),),
        evaluated_at=NOW,
    )
    first_failed = record_report_repair_revalidation(
        task=first_task,
        assessment=first_assessment,
        numerical_validation_id="report-numerical-validation:" + ("6" * 64),
        citation_validation_id=None,
        lineage_validation_id=None,
        deterministic_failure_codes=("unsupported_claim",),
        evaluated_at=NOW,
    )
    second_task = create_report_repair_task(
        report=first_candidate,
        round_number=2,
        failure_kind=ReportRepairFailureKind.UNSUPPORTED_CLAIM,
        affected_section_ids=("findings",),
        numerical_bindings=(_binding(),),
        deterministic_failure_codes=("unsupported_claim",),
        created_at=NOW,
        prior_revalidation=first_failed,
    )
    second_candidate = _report(version=3, findings_title="Final findings")
    second_assessment = assess_report_repair_candidate(
        task=second_task,
        original=first_candidate,
        candidate=second_candidate,
        original_numerical_bindings=(_binding(),),
        candidate_numerical_bindings=(_binding(),),
        evaluated_at=NOW,
    )

    repeated_failure = record_report_repair_revalidation(
        task=second_task,
        assessment=second_assessment,
        numerical_validation_id="report-numerical-validation:" + ("7" * 64),
        citation_validation_id=None,
        lineage_validation_id=None,
        deterministic_failure_codes=("unsupported_claim",),
        evaluated_at=NOW,
    )

    assert repeated_failure.outcome is ReportRepairRevalidationOutcome.FAILED
    assert repeated_failure.next_action is ReportRepairNextAction.REVIEW_REPEATED_FAILURE


def test_fully_revalidated_candidate_still_routes_to_analyst_review() -> None:
    original = _report()
    candidate = _report(version=2, findings_title="Revised findings")
    task = create_report_repair_task(
        report=original,
        round_number=1,
        failure_kind=ReportRepairFailureKind.OVERSTRONG_WORDING,
        affected_section_ids=("findings",),
        numerical_bindings=(_binding(),),
        deterministic_failure_codes=("unsupported_claim",),
        created_at=NOW,
    )
    assessment = assess_report_repair_candidate(
        task=task,
        original=original,
        candidate=candidate,
        original_numerical_bindings=(_binding(),),
        candidate_numerical_bindings=(_binding(),),
        evaluated_at=NOW,
    )
    passed = record_report_repair_revalidation(
        task=task,
        assessment=assessment,
        numerical_validation_id="report-numerical-validation:" + ("6" * 64),
        citation_validation_id="citation-dependency-validation:" + ("7" * 64),
        lineage_validation_id="report-lineage-validation:" + ("8" * 64),
        deterministic_failure_codes=(),
        evaluated_at=NOW,
    )

    assert passed.outcome is ReportRepairRevalidationOutcome.PASSED
    assert passed.next_action is ReportRepairNextAction.REVIEW_REPAIRED_REPORT

    with pytest.raises(ReportRepairError, match="all deterministic validation artifacts"):
        record_report_repair_revalidation(
            task=task,
            assessment=assessment,
            numerical_validation_id=None,
            citation_validation_id=None,
            lineage_validation_id=None,
            deterministic_failure_codes=(),
            evaluated_at=NOW,
        )


class _RepairStore:
    def __init__(self, report: ReportDraft) -> None:
        self.reports = {report.report_id: report}
        self.tasks = {}
        self.assessments = {}
        self.revalidations = {}

    def get_report(self, *, context, report_id):
        del context
        report = self.reports.get(report_id)
        return report.model_dump(mode="json") if report is not None else None

    def save_report(self, *, context, report):
        del context
        self.reports[report.report_id] = report

    def get_numerical_validation(self, *, context, report_id):
        del context, report_id
        return None

    def list_repair_tasks_for_run(self, *, context, run_id):
        del context
        return tuple(
            task
            for task in self.tasks.values()
            if self.reports[task.original_report_id].run_id == run_id
        )

    def get_repair_task(self, *, context, task_id):
        del context
        return self.tasks.get(task_id)

    def save_repair_task(self, *, context, task):
        del context
        self.tasks[task.task_id] = task

    def get_repair_assessment_for_task(self, *, context, task_id):
        del context
        return self.assessments.get(task_id)

    def save_repair_assessment(self, *, context, assessment):
        del context
        self.assessments[assessment.task_id] = assessment

    def get_repair_revalidation_for_task(self, *, context, task_id):
        del context
        return self.revalidations.get(task_id)

    def save_repair_revalidation(self, *, context, revalidation):
        del context
        self.revalidations[revalidation.task_id] = revalidation


class _RepairValidators:
    def __init__(self, *, fail_citations: bool = False) -> None:
        self.fail_citations = fail_citations

    def validate_report_numbers(self, *, report, now):
        del report, now
        return SimpleNamespace(validation_id="report-numerical-validation:" + ("6" * 64))

    def validate_report_citations(self, *, report, now):
        del report, now
        if self.fail_citations:
            raise CitationDependencyValidatorError("fixture citation failure")
        return SimpleNamespace(validation_id="citation-dependency-validation:" + ("7" * 64))

    def validate_report_lineage(self, *, report, numerical, now):
        del report, numerical, now
        return SimpleNamespace(validation_id="report-lineage-validation:" + ("8" * 64))


def test_coordinator_runs_server_validators_and_is_idempotent() -> None:
    original = _report()
    store = _RepairStore(original)
    coordinator = ReportRepairCoordinator(store=store, validators=_RepairValidators())
    task = coordinator.start(
        context=CONTEXT,
        report=original,
        failure_kind=ReportRepairFailureKind.OVERSTRONG_WORDING,
        affected_section_ids=("findings",),
        deterministic_failure_codes=("unsupported_claim",),
        now=NOW,
    )
    assert (
        coordinator.start(
            context=CONTEXT,
            report=original,
            failure_kind=ReportRepairFailureKind.OVERSTRONG_WORDING,
            affected_section_ids=("findings",),
            deterministic_failure_codes=("unsupported_claim",),
            now=NOW + timedelta(seconds=1),
        )
        == task
    )
    candidate = _report(version=2, findings_title="Revised findings")

    result = coordinator.submit_candidate(
        context=CONTEXT,
        task_id=task.task_id,
        candidate=candidate,
        now=NOW,
    )

    assert result.revalidation.next_action is ReportRepairNextAction.REVIEW_REPAIRED_REPORT
    assert (
        coordinator.submit_candidate(
            context=CONTEXT,
            task_id=task.task_id,
            candidate=candidate,
            now=NOW,
        )
        == result
    )
    forged_section = candidate.sections[1].model_copy(update={"title": "Forged findings"})
    forged_candidate = ReportDraft.model_validate(
        candidate.model_copy(
            update={"sections": (candidate.sections[0], forged_section)}
        ).model_dump(mode="python")
    )
    with pytest.raises(ReportRepairError, match="different candidate"):
        coordinator.submit_candidate(
            context=CONTEXT,
            task_id=task.task_id,
            candidate=forged_candidate,
            now=NOW,
        )


def test_coordinator_routes_second_failure_to_review_and_blocks_retrieval_repairs() -> None:
    original = _report()
    store = _RepairStore(original)
    coordinator = ReportRepairCoordinator(
        store=store,
        validators=_RepairValidators(fail_citations=True),
    )
    first = coordinator.start(
        context=CONTEXT,
        report=original,
        failure_kind=ReportRepairFailureKind.OVERSTRONG_WORDING,
        affected_section_ids=("findings",),
        deterministic_failure_codes=("unsupported_claim",),
        now=NOW,
    )
    first_result = coordinator.submit_candidate(
        context=CONTEXT,
        task_id=first.task_id,
        candidate=_report(version=2, findings_title="Revised findings"),
        now=NOW,
    )
    assert first_result.revalidation.next_action is ReportRepairNextAction.START_SECOND_REPAIR
    second = coordinator.start(
        context=CONTEXT,
        report=original,
        failure_kind=ReportRepairFailureKind.UNSUPPORTED_CLAIM,
        affected_section_ids=("findings",),
        deterministic_failure_codes=("ignored_for_round_two",),
        now=NOW,
    )
    second_result = coordinator.submit_candidate(
        context=CONTEXT,
        task_id=second.task_id,
        candidate=_report(version=3, findings_title="Final findings"),
        now=NOW,
    )
    assert second_result.revalidation.next_action is ReportRepairNextAction.REVIEW_REPEATED_FAILURE

    separate = _RepairStore(original)
    retrieval = ReportRepairCoordinator(store=separate, validators=_RepairValidators())
    retrieval_task = retrieval.start(
        context=CONTEXT,
        report=original,
        failure_kind=ReportRepairFailureKind.MISSING_CITATION,
        affected_section_ids=("findings",),
        deterministic_failure_codes=("missing_citation",),
        now=NOW,
    )
    with pytest.raises(ReportRepairRetrievalRequired, match="new frozen retrieval run"):
        retrieval.submit_candidate(
            context=CONTEXT,
            task_id=retrieval_task.task_id,
            candidate=_report(version=2, findings_title="Revised findings"),
            now=NOW,
        )
