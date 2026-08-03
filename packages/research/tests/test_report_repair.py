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
    QueryFamily,
    ReportDraft,
    ReportNumberBinding,
    ReportNumberSource,
    ReportPublicationOutcome,
    ReportRepairDisposition,
    ReportRepairFailureKind,
    ReportRepairNextAction,
    ReportRepairRetrievalExpansion,
    ReportRepairRetrievalStrategy,
    ReportRepairRevalidationOutcome,
    ReportRepairSectionEdit,
    ReportSection,
    ResearchAssertion,
    ResearchQuery,
    RetrievalOutcome,
    citation_binding_id,
    report_draft_id,
    report_number_binding_id,
    report_repair_retrieval_expansion_hash,
    research_assertion_id,
)
from rsi_atlas_research import (
    ReportRepairCoordinator,
    ReportRepairError,
    ReportRepairRetrievalRequired,
    assess_report_repair_candidate,
    build_generated_report_repair_candidate,
    build_report_repair_candidate,
    create_report_repair_retrieval_expansion,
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
    run_id: str = RUN_ID,
    frozen_title: str = "Summary",
    findings_title: str = "Findings",
) -> ReportDraft:
    statement = "The exact ratio is 1.25."
    assertion_id = research_assertion_id(
        run_id=run_id,
        finding_id=FINDING_ID,
        statement=statement,
        supporting_chunk_ids=(CHUNK_ID,),
    )
    assertion = ResearchAssertion(
        assertion_id=assertion_id,
        run_id=run_id,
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
            run_id=run_id,
            title="Repair report",
            version=version,
            assertions=(assertion,),
            citations=(citation,),
        ),
        run_id=run_id,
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


def test_scoped_repair_candidate_preserves_frozen_and_lineage_scope() -> None:
    original = _report()
    task = create_report_repair_task(
        report=original,
        round_number=1,
        failure_kind=ReportRepairFailureKind.OVERSTRONG_WORDING,
        affected_section_ids=("findings",),
        numerical_bindings=(_binding(),),
        deterministic_failure_codes=("unsupported_claim",),
        created_at=NOW,
    )

    candidate = build_report_repair_candidate(
        task=task,
        original=original,
        edits=(
            ReportRepairSectionEdit(
                section_id="findings",
                title="Qualified findings",
                prose=original.sections[1].prose,
            ),
        ),
        candidate_run_id=None,
        recorded_at=NOW + timedelta(minutes=1),
    )

    assert candidate.report_id != original.report_id
    assert candidate.run_id == original.run_id
    assert candidate.version == original.version + 1
    assert candidate.sections[0] == original.sections[0]
    assert candidate.sections[1].title == "Qualified findings"
    assert candidate.sections[1].assertion_ids == original.sections[1].assertion_ids
    assert candidate.assertions == original.assertions
    assert candidate.citations == original.citations
    assert candidate.outcome == original.outcome


def test_scoped_repair_candidate_rejects_unbounded_or_noop_edits() -> None:
    original = _report()
    task = create_report_repair_task(
        report=original,
        round_number=1,
        failure_kind=ReportRepairFailureKind.OVERSTRONG_WORDING,
        affected_section_ids=("findings",),
        numerical_bindings=(_binding(),),
        deterministic_failure_codes=("unsupported_claim",),
        created_at=NOW,
    )
    finding = original.sections[1]

    with pytest.raises(ReportRepairError, match="non-empty and unique"):
        build_report_repair_candidate(
            task=task,
            original=original,
            edits=(),
            candidate_run_id=None,
            recorded_at=NOW,
        )
    duplicate = ReportRepairSectionEdit(
        section_id="findings",
        title="Qualified findings",
        prose=finding.prose,
    )
    with pytest.raises(ReportRepairError, match="non-empty and unique"):
        build_report_repair_candidate(
            task=task,
            original=original,
            edits=(duplicate, duplicate),
            candidate_run_id=None,
            recorded_at=NOW,
        )
    with pytest.raises(ReportRepairError, match="outside affected scope"):
        build_report_repair_candidate(
            task=task,
            original=original,
            edits=(
                ReportRepairSectionEdit(
                    section_id="summary",
                    title="Changed summary",
                    prose=original.sections[0].prose,
                ),
            ),
            candidate_run_id=None,
            recorded_at=NOW,
        )
    with pytest.raises(ReportRepairError, match="do not change"):
        build_report_repair_candidate(
            task=task,
            original=original,
            edits=(
                ReportRepairSectionEdit(
                    section_id="findings",
                    title=finding.title,
                    prose=finding.prose,
                ),
            ),
            candidate_run_id=None,
            recorded_at=NOW,
        )


def test_generated_repair_candidate_replaces_only_affected_lineage() -> None:
    original = _report()
    task = create_report_repair_task(
        report=original,
        round_number=1,
        failure_kind=ReportRepairFailureKind.MISSING_CITATION,
        affected_section_ids=("findings",),
        numerical_bindings=(_binding(),),
        deterministic_failure_codes=("citation_validation_failed",),
        created_at=NOW,
    )
    expanded_run_id = "retrievalrun:" + ("f" * 64)
    generated = _report(
        run_id=expanded_run_id,
        findings_title="Evidence-backed findings",
    )

    candidate = build_generated_report_repair_candidate(
        task=task,
        original=original,
        generated=generated,
        recorded_at=NOW + timedelta(minutes=1),
    )

    original_assertion_id = original.sections[0].assertion_ids[0]
    generated_assertion_id = generated.sections[1].assertion_ids[0]
    assert candidate.run_id == expanded_run_id
    assert candidate.version == 2
    assert candidate.sections[0] == original.sections[0]
    assert candidate.sections[1] == generated.sections[1]
    assert candidate.sections[0].assertion_ids == (original_assertion_id,)
    assert candidate.sections[1].assertion_ids == (generated_assertion_id,)
    assert {item.assertion_id for item in candidate.assertions} == {
        original_assertion_id,
        generated_assertion_id,
    }
    assert {item.assertion_id for item in candidate.citations} == {
        original_assertion_id,
        generated_assertion_id,
    }

    with pytest.raises(ReportRepairError, match="generated report lacks affected section"):
        build_generated_report_repair_candidate(
            task=task,
            original=original,
            generated=generated.model_copy(update={"sections": (generated.sections[0],)}),
            recorded_at=NOW,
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
        self.expansions = {}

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

    def list_repair_retrieval_expansions_for_task(self, *, context, task_id):
        del context
        expansion = self.expansions.get(task_id)
        return (expansion,) if expansion is not None else ()

    def save_repair_retrieval_expansion(self, *, context, expansion):
        del context
        self.expansions[expansion.task_id] = expansion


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


def test_coordinator_can_start_numerical_repair_without_a_passing_validation() -> None:
    base = _report()
    invalid_section = base.sections[1].model_copy(
        update={"prose": base.sections[1].prose + " The reported value is 42%."}
    )
    original = ReportDraft.model_validate(
        base.model_copy(update={"sections": (base.sections[0], invalid_section)}).model_dump(
            mode="python"
        )
    )
    store = _RepairStore(original)

    task = ReportRepairCoordinator(store=store, validators=_RepairValidators()).start(
        context=CONTEXT,
        report=original,
        failure_kind=ReportRepairFailureKind.NUMERICAL_MISMATCH,
        affected_section_ids=("findings",),
        deterministic_failure_codes=("numerical_validation_failed",),
        now=NOW,
    )

    assert task.authoritative_calculation_ids == ()
    assert task.affected_section_ids == ("findings",)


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


def test_coordinator_derives_scoped_candidate_without_client_forged_report() -> None:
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

    candidate = coordinator.build_scoped_candidate(
        context=CONTEXT,
        task_id=task.task_id,
        edits=(
            ReportRepairSectionEdit(
                section_id="findings",
                title="Qualified findings",
                prose=original.sections[1].prose,
            ),
        ),
        expanded_run_id=None,
        now=NOW + timedelta(minutes=1),
    )

    assert candidate.sections[0] == original.sections[0]
    assert candidate.sections[1].title == "Qualified findings"
    assert candidate.run_id == original.run_id

    with pytest.raises(ReportRepairError, match="does not accept expanded retrieval"):
        coordinator.build_scoped_candidate(
            context=CONTEXT,
            task_id=task.task_id,
            edits=(
                ReportRepairSectionEdit(
                    section_id="findings",
                    title="Another title",
                    prose=original.sections[1].prose,
                ),
            ),
            expanded_run_id="retrievalrun:" + ("f" * 64),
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


def test_evidence_repair_expansion_binds_old_and_new_frozen_snapshots() -> None:
    original = _report()
    task = create_report_repair_task(
        report=original,
        round_number=1,
        failure_kind=ReportRepairFailureKind.MISSING_CITATION,
        affected_section_ids=("findings",),
        numerical_bindings=(_binding(),),
        deterministic_failure_codes=("missing_citation",),
        created_at=NOW,
    )
    original_query = ResearchQuery(
        context=CONTEXT,
        query_id=UUID("00000000-0000-4000-8000-000000000010"),
        text="What supports the exact ratio?",
        document_version_ids=("canonical:" + ("a" * 64),),
        chunk_set_ids=("chunkset:" + ("b" * 64),),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    expanded_query = original_query.model_copy(
        update={
            "query_id": UUID("00000000-0000-4000-8000-000000000011"),
            "text": "What primary evidence supports the exact ratio?",
            "document_version_ids": (
                "canonical:" + ("a" * 64),
                "canonical:" + ("c" * 64),
            ),
            "chunk_set_ids": (
                "chunkset:" + ("b" * 64),
                "chunkset:" + ("d" * 64),
            ),
        }
    )
    original_snapshot = SimpleNamespace(
        query=original_query,
        result=SimpleNamespace(run_id=original.run_id),
        snapshot_hash="e" * 64,
    )
    expanded_snapshot = SimpleNamespace(
        query=expanded_query,
        result=SimpleNamespace(
            run_id="retrievalrun:" + ("f" * 64),
            outcome=RetrievalOutcome.PACKET,
            packet_id="evidencepacket:" + ("1" * 64),
        ),
        snapshot_hash="2" * 64,
    )

    expansion = create_report_repair_retrieval_expansion(
        task=task,
        original_report=original,
        original_snapshot=original_snapshot,
        expanded_snapshot=expanded_snapshot,
        created_at=NOW,
    )

    assert isinstance(expansion, ReportRepairRetrievalExpansion)
    assert expansion.strategy is ReportRepairRetrievalStrategy.EXACT_CITATION_SEARCH
    assert expansion.original_run_id == original.run_id
    assert expansion.expanded_run_id == expanded_snapshot.result.run_id
    assert expansion.packet_id == expanded_snapshot.result.packet_id

    expanded_candidate = original.model_copy(
        update={
            "report_id": report_draft_id(
                run_id=expansion.expanded_run_id,
                title=original.title,
                version=2,
                assertions=original.assertions,
                citations=original.citations,
            ),
            "run_id": expansion.expanded_run_id,
            "sections": (
                original.sections[0],
                original.sections[1].model_copy(update={"title": "Revised findings"}),
            ),
            "version": 2,
        }
    )
    assessment = assess_report_repair_candidate(
        task=task,
        original=original,
        candidate=expanded_candidate,
        original_numerical_bindings=(_binding(),),
        candidate_numerical_bindings=(_binding(),),
        authorized_candidate_run_id=expansion.expanded_run_id,
        evaluated_at=NOW,
    )
    assert assessment.candidate_report_id == expanded_candidate.report_id

    with pytest.raises(ReportRepairError, match="must retain original evidence scope"):
        create_report_repair_retrieval_expansion(
            task=task,
            original_report=original,
            original_snapshot=original_snapshot,
            expanded_snapshot=SimpleNamespace(
                query=expanded_query.model_copy(
                    update={
                        "document_version_ids": ("canonical:" + ("c" * 64),),
                        "chunk_set_ids": ("chunkset:" + ("d" * 64),),
                    }
                ),
                result=expanded_snapshot.result,
                snapshot_hash=expanded_snapshot.snapshot_hash,
            ),
            created_at=NOW,
        )


def test_coordinator_only_accepts_exact_packet_expansion_run() -> None:
    original = _report()
    store = _RepairStore(original)
    coordinator = ReportRepairCoordinator(store=store, validators=_RepairValidators())
    task = coordinator.start(
        context=CONTEXT,
        report=original,
        failure_kind=ReportRepairFailureKind.MISSING_CITATION,
        affected_section_ids=("findings",),
        deterministic_failure_codes=("missing_citation",),
        now=NOW,
    )
    expanded_run_id = "retrievalrun:" + ("f" * 64)
    expansion_hash = report_repair_retrieval_expansion_hash(
        task_id=task.task_id,
        original_report_id=original.report_id,
        original_run_id=original.run_id,
        original_snapshot_hash="e" * 64,
        expanded_query_hash="d" * 64,
        expanded_run_id=expanded_run_id,
        expanded_snapshot_hash="c" * 64,
        strategy=ReportRepairRetrievalStrategy.EXACT_CITATION_SEARCH,
        outcome=RetrievalOutcome.PACKET,
        packet_id="evidencepacket:" + ("1" * 64),
    )
    store.expansions[task.task_id] = ReportRepairRetrievalExpansion(
        expansion_id=f"report-repair-retrieval:{expansion_hash}",
        task_id=task.task_id,
        original_report_id=original.report_id,
        original_run_id=original.run_id,
        original_snapshot_hash="e" * 64,
        expanded_query_hash="d" * 64,
        expanded_run_id=expanded_run_id,
        expanded_snapshot_hash="c" * 64,
        strategy=ReportRepairRetrievalStrategy.EXACT_CITATION_SEARCH,
        outcome=RetrievalOutcome.PACKET,
        packet_id="evidencepacket:" + ("1" * 64),
        created_at=NOW,
    )
    expanded_candidate = coordinator.build_scoped_candidate(
        context=CONTEXT,
        task_id=task.task_id,
        edits=(
            ReportRepairSectionEdit(
                section_id="findings",
                title="Revised findings",
                prose=original.sections[1].prose,
            ),
        ),
        expanded_run_id=expanded_run_id,
        now=NOW,
    )
    assert expanded_candidate.run_id == expanded_run_id

    generated_candidate = coordinator.build_generated_candidate(
        context=CONTEXT,
        task_id=task.task_id,
        generated=_report(
            run_id=expanded_run_id,
            findings_title="Generated evidence findings",
        ),
        expanded_run_id=expanded_run_id,
        now=NOW,
    )
    assert generated_candidate.sections[0] == original.sections[0]
    assert generated_candidate.sections[1].title == "Generated evidence findings"
    assert generated_candidate.run_id == expanded_run_id

    with pytest.raises(ReportRepairRetrievalRequired, match="does not authorize"):
        coordinator.build_scoped_candidate(
            context=CONTEXT,
            task_id=task.task_id,
            edits=(
                ReportRepairSectionEdit(
                    section_id="findings",
                    title="Revised findings",
                    prose=original.sections[1].prose,
                ),
            ),
            expanded_run_id="retrievalrun:" + ("9" * 64),
            now=NOW,
        )

    result = coordinator.submit_candidate(
        context=CONTEXT,
        task_id=task.task_id,
        candidate=expanded_candidate,
        now=NOW,
    )

    assert result.assessment.candidate_report_id == expanded_candidate.report_id
