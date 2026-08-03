"""Research workflow interrupt/resume tests."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from rsi_atlas_contracts import (
    ArtifactCommandContext,
    CitationBinding,
    CitationDependency,
    CitationDependencyValidation,
    CitationRole,
    CitationSourceMaterial,
    ComponentRank,
    CoverageCell,
    CoverageStatus,
    DataCutoffManifest,
    EvidencePacket,
    FindingCompletionStatus,
    FusedEvidenceItem,
    QueryFamily,
    ReportDraft,
    ReportLineageValidation,
    ReportNumericalValidation,
    ReportPublicationOutcome,
    ReportRepairFailureKind,
    ReportSection,
    ResearchAssertion,
    ResearchQuery,
    RetrievalAbstention,
    RetrievalDataPlane,
    ReviewAction,
    ReviewDecision,
    SpecialistFinding,
    SpecialistType,
    citation_binding_id,
    citation_dependency_id,
    citation_dependency_validation_hash,
    citation_source_material_id,
    data_cutoff_manifest_hash,
    evidence_packet_id,
    report_draft_id,
    report_numerical_content_hash,
    research_assertion_id,
    retrieval_run_id,
    specialist_finding_id,
    specialist_task_id,
)
from rsi_atlas_research import (
    CitationDependencyValidatorError,
    DeterministicCalculator,
    ReportLineageValidator,
    ReportLineageValidatorError,
    ReportNumericalValidator,
    ReportNumericalValidatorError,
    bind_exact_assertion_sentences,
)
from rsi_atlas_research.workflow import (
    InMemoryWorkflowStore,
    ReportValidationFailure,
    ResearchWorkflow,
    WorkflowAttempt,
    WorkflowCheckpoint,
    WorkflowInterrupted,
    WorkflowStep,
    workflow_id_for_query,
)

NOW = datetime(2026, 7, 19, 12, 0, tzinfo=UTC)
QUERY_ID = UUID("00000000-0000-4000-8000-0000000000aa")
PUBLICATION_ID = "publication:" + ("a" * 64)
INDEX_VERSION_ID = UUID("00000000-0000-4000-8000-0000000000cc")
RUN_ID = "retrievalrun:" + ("c" * 64)
DOCUMENT_VERSION = "canonical:" + ("e" * 64)
CHUNK_SET_ID = "chunkset:" + ("f" * 64)
CHUNK_ID = "chunk:" + ("1" * 64)
EXCERPT_HASH = "2" * 64
DECISION_ID = UUID("00000000-0000-4000-8000-0000000000dd")


class _AbstainOrchestrator:
    def retrieve(self, *, query: ResearchQuery, now: datetime | None = None) -> RetrievalAbstention:
        stamped = now or NOW
        cutoff_hash = data_cutoff_manifest_hash(
            effective_as_of=stamped,
            document_cutoff=stamped,
            publication_ids=(PUBLICATION_ID,),
            index_version_ids=(INDEX_VERSION_ID,),
            staleness_findings=(),
        )
        cutoff = DataCutoffManifest(
            effective_as_of=stamped,
            document_cutoff=stamped,
            publication_ids=(PUBLICATION_ID,),
            index_version_ids=(INDEX_VERSION_ID,),
            staleness_findings=(),
            manifest_hash=cutoff_hash,
        )
        return RetrievalAbstention(
            run_id=RUN_ID,
            query_id=query.query_id,
            plan_hash="d" * 64,
            cutoff=cutoff,
            coverage=(
                CoverageCell(
                    requirement_id="primary_evidence",
                    status=CoverageStatus.MISSING,
                    detail="no hits",
                ),
            ),
            reason="insufficient evidence for material question",
            recorded_at=stamped,
        )


class _HappyOrchestrator:
    def __init__(self) -> None:
        self.validated_report_ids: list[str] = []
        self.citation_validated_report_ids: list[str] = []
        self.lineage_validated_report_ids: list[str] = []

    def retrieve(self, *, query: ResearchQuery, now: datetime | None = None) -> EvidencePacket:
        stamped = now or NOW
        cutoff_hash = data_cutoff_manifest_hash(
            effective_as_of=stamped,
            document_cutoff=stamped,
            publication_ids=(PUBLICATION_ID,),
            index_version_ids=(INDEX_VERSION_ID,),
            staleness_findings=(),
        )
        plan_hash = "d" * 64
        run_id = retrieval_run_id(
            query_id=query.query_id, plan_hash=plan_hash, cutoff_hash=cutoff_hash
        )
        item = FusedEvidenceItem(
            chunk_id=CHUNK_ID,
            document_version_id=DOCUMENT_VERSION,
            chunk_set_id=CHUNK_SET_ID,
            publication_id=PUBLICATION_ID,
            index_version_id=INDEX_VERSION_ID,
            fusion_score=0.5,
            fusion_rank=1,
            reliability_score=0.8,
            component_ranks=(
                ComponentRank(data_plane=RetrievalDataPlane.LEXICAL, rank=1, raw_score=1.0),
            ),
            excerpt_hash=EXCERPT_HASH,
            text_preview="Fees changed.",
        )
        return EvidencePacket(
            packet_id=evidence_packet_id(
                run_id=run_id,
                plan_hash=plan_hash,
                cutoff_hash=cutoff_hash,
                items=(item,),
            ),
            run_id=run_id,
            query_id=query.query_id,
            plan_hash=plan_hash,
            cutoff=DataCutoffManifest(
                effective_as_of=stamped,
                document_cutoff=stamped,
                publication_ids=(PUBLICATION_ID,),
                index_version_ids=(INDEX_VERSION_ID,),
                staleness_findings=(),
                manifest_hash=cutoff_hash,
            ),
            items=(item,),
            coverage=(
                CoverageCell(
                    requirement_id="primary_document_evidence",
                    status=CoverageStatus.SATISFIED,
                    detail="ok",
                ),
            ),
            recorded_at=stamped,
        )

    def run_document_specialist(
        self,
        *,
        query: ResearchQuery,
        packet: EvidencePacket,
        subquestion: str | None = None,
        now: datetime | None = None,
    ) -> SpecialistFinding:
        del query, subquestion
        stamped = now or NOW
        task_id = specialist_task_id(
            run_id=packet.run_id,
            specialist_type=SpecialistType.DOCUMENT_EVIDENCE,
            subquestion="fees",
        )
        return SpecialistFinding(
            finding_id=specialist_finding_id(
                task_id=task_id,
                answer=packet.items[0].text_preview,
                completion_status=FindingCompletionStatus.SUPPORTED,
                supporting_chunk_ids=(packet.items[0].chunk_id,),
            ),
            task_id=task_id,
            specialist_type=SpecialistType.DOCUMENT_EVIDENCE,
            answer=packet.items[0].text_preview,
            supporting_chunk_ids=(packet.items[0].chunk_id,),
            completion_status=FindingCompletionStatus.SUPPORTED,
            confidence=0.9,
            recorded_at=stamped,
        )

    def draft_report(
        self,
        *,
        query: ResearchQuery,
        packet: EvidencePacket,
        finding: SpecialistFinding,
        title: str,
        now: datetime | None = None,
    ) -> ReportDraft:
        stamped = now or NOW
        assertion = ResearchAssertion(
            assertion_id=research_assertion_id(
                run_id=packet.run_id,
                finding_id=finding.finding_id,
                statement=finding.answer,
                supporting_chunk_ids=finding.supporting_chunk_ids,
            ),
            run_id=packet.run_id,
            finding_id=finding.finding_id,
            statement=finding.answer,
            supporting_chunk_ids=finding.supporting_chunk_ids,
            confidence=finding.confidence,
        )
        citation = CitationBinding(
            citation_id=citation_binding_id(
                assertion_id=assertion.assertion_id,
                chunk_id=finding.supporting_chunk_ids[0],
                role=CitationRole.DIRECT_SUPPORT,
                excerpt_hash=packet.items[0].excerpt_hash,
            ),
            assertion_id=assertion.assertion_id,
            chunk_id=finding.supporting_chunk_ids[0],
            role=CitationRole.DIRECT_SUPPORT,
            excerpt_hash=packet.items[0].excerpt_hash,
            locator="chunk:test",
        )
        return ReportDraft(
            report_id=report_draft_id(
                run_id=packet.run_id,
                title=title,
                version=1,
                assertions=(assertion,),
                citations=(citation,),
            ),
            run_id=packet.run_id,
            context=query.context,
            title=title,
            sections=(
                ReportSection(
                    section_id="findings",
                    title="Findings",
                    prose=finding.answer,
                    assertion_ids=(assertion.assertion_id,),
                ),
            ),
            assertions=(assertion,),
            citations=(citation,),
            outcome=ReportPublicationOutcome.AWAIT_ANALYST_REVIEW,
            version=1,
            recorded_at=stamped,
        )

    def review_report(
        self,
        *,
        query: ResearchQuery,
        report: ReportDraft,
        action: ReviewAction,
        rationale: str,
        decision_id: UUID,
        now: datetime | None = None,
    ) -> ReviewDecision:
        del query
        return ReviewDecision(
            decision_id=decision_id,
            report_id=report.report_id,
            context=report.context,
            action=action,
            rationale=rationale,
            recorded_at=now or NOW,
        )

    def validate_report_numbers(
        self,
        *,
        report: ReportDraft,
        now: datetime | None = None,
    ) -> ReportNumericalValidation:
        self.validated_report_ids.append(report.report_id)
        return ReportNumericalValidator(
            calculator=DeterministicCalculator(qualification_hash="9" * 64)
        ).validate(
            report=report,
            bindings=(),
            calculations=(),
            validated_at=now or NOW,
        )

    def validate_report_lineage(
        self,
        *,
        report: ReportDraft,
        numerical: ReportNumericalValidation,
        now: datetime | None = None,
    ) -> ReportLineageValidation:
        self.lineage_validated_report_ids.append(report.report_id)
        return ReportLineageValidator().validate(
            report=report,
            numerical=numerical,
            bindings=bind_exact_assertion_sentences(report=report, numerical=numerical),
            validated_at=now or NOW,
        )

    def validate_report_citations(
        self,
        *,
        report: ReportDraft,
        now: datetime | None = None,
    ) -> CitationDependencyValidation:
        self.citation_validated_report_ids.append(report.report_id)
        recorded_at = now or NOW
        citation = report.citations[0]
        assertion = report.assertions[0]
        snapshot_hash = "3" * 64
        packet_id = "evidencepacket:" + ("4" * 64)
        cutoff_hash = "5" * 64
        chunk_set_content_hash = "6" * 64
        source_element_ids = ("element:" + ("7" * 64),)
        material_id = citation_source_material_id(
            chunk_id=citation.chunk_id,
            chunk_text_hash=citation.excerpt_hash,
            source_element_ids=source_element_ids,
            page_numbers=(1,),
            document_version_id=DOCUMENT_VERSION,
            chunk_set_id=CHUNK_SET_ID,
            chunk_set_content_hash=chunk_set_content_hash,
            chunk_set_artifact_id=f"sha256:{chunk_set_content_hash}",
            chunk_set_artifact_digest=chunk_set_content_hash,
            chunk_set_recorded_at=recorded_at,
            publication_id=PUBLICATION_ID,
            index_version_id=INDEX_VERSION_ID,
            publication_recorded_at=recorded_at,
        )
        source = CitationSourceMaterial(
            material_id=material_id,
            chunk_id=citation.chunk_id,
            chunk_text_hash=citation.excerpt_hash,
            source_element_ids=source_element_ids,
            page_numbers=(1,),
            document_version_id=DOCUMENT_VERSION,
            chunk_set_id=CHUNK_SET_ID,
            chunk_set_content_hash=chunk_set_content_hash,
            chunk_set_artifact_id=f"sha256:{chunk_set_content_hash}",
            chunk_set_artifact_digest=chunk_set_content_hash,
            chunk_set_recorded_at=recorded_at,
            publication_id=PUBLICATION_ID,
            index_version_id=INDEX_VERSION_ID,
            publication_recorded_at=recorded_at,
        )
        dependency_id = citation_dependency_id(
            citation_id=citation.citation_id,
            assertion_id=assertion.assertion_id,
            source_material_id=source.material_id,
            run_id=report.run_id,
            retrieval_snapshot_hash=snapshot_hash,
            packet_id=packet_id,
            cutoff_hash=cutoff_hash,
            locator=citation.locator,
            excerpt_hash=citation.excerpt_hash,
            subject_ids=assertion.subject_ids,
        )
        dependency = CitationDependency(
            dependency_id=dependency_id,
            citation_id=citation.citation_id,
            assertion_id=assertion.assertion_id,
            source_material=source,
            run_id=report.run_id,
            retrieval_snapshot_hash=snapshot_hash,
            packet_id=packet_id,
            cutoff_hash=cutoff_hash,
            locator=citation.locator,
            excerpt_hash=citation.excerpt_hash,
            subject_ids=assertion.subject_ids,
        )
        content_hash = report_numerical_content_hash(report)
        validation_hash = citation_dependency_validation_hash(
            report_id=report.report_id,
            run_id=report.run_id,
            report_content_hash=content_hash,
            retrieval_snapshot_hash=snapshot_hash,
            dependencies=(dependency,),
            validator_version="test-citation-validator/1.0.0",
        )
        return CitationDependencyValidation(
            validation_id=f"citation-dependency-validation:{validation_hash}",
            report_id=report.report_id,
            run_id=report.run_id,
            report_content_hash=content_hash,
            retrieval_snapshot_hash=snapshot_hash,
            dependencies=(dependency,),
            validator_version="test-citation-validator/1.0.0",
            passed=True,
            validation_hash=validation_hash,
            validated_at=recorded_at,
        )


class _FailingNumericalOrchestrator(_HappyOrchestrator):
    def validate_report_numbers(
        self,
        *,
        report: ReportDraft,
        now: datetime | None = None,
    ) -> ReportNumericalValidation:
        del report, now
        raise ReportNumericalValidatorError("injected numerical validation failure")


class _FailingLineageOrchestrator(_HappyOrchestrator):
    def validate_report_lineage(
        self,
        *,
        report: ReportDraft,
        numerical: ReportNumericalValidation,
        now: datetime | None = None,
    ) -> ReportLineageValidation:
        del report, numerical, now
        raise ReportLineageValidatorError("injected report lineage failure")


class _FailingCitationOrchestrator(_HappyOrchestrator):
    def validate_report_citations(
        self,
        *,
        report: ReportDraft,
        now: datetime | None = None,
    ) -> CitationDependencyValidation:
        del report, now
        raise CitationDependencyValidatorError("injected citation dependency failure")


def _query() -> ResearchQuery:
    ctx = ArtifactCommandContext(
        workspace_id=uuid4(),
        tenant_id=uuid4(),
        actor_id=uuid4(),
        trace_id=uuid4(),
    )
    return ResearchQuery(
        query_id=QUERY_ID,
        context=ctx,
        text="What changed in fee regime?",
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        subject_ids=("btc:fees",),
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        latency_budget_ms=5_000,
        context_budget_tokens=2048,
    )


def test_workflow_aborts_on_abstention() -> None:
    workflow = ResearchWorkflow(
        orchestrator=_AbstainOrchestrator(),  # type: ignore[arg-type]
        interrupt_after=None,
    )
    checkpoint = workflow.start(query=_query(), title="Fees")
    assert checkpoint.step is WorkflowStep.ABORTED
    assert checkpoint.run_id == RUN_ID


def test_workflow_store_roundtrip() -> None:
    store = InMemoryWorkflowStore()
    wf_id = workflow_id_for_query(query_id=QUERY_ID)
    checkpoint = WorkflowCheckpoint(
        workflow_id=wf_id,
        query_id=QUERY_ID,
        step=WorkflowStep.AWAITING_HUMAN,
        updated_at=NOW,
    )
    store.save(WorkflowAttempt(checkpoint=checkpoint, title="Fees"))
    loaded = store.get(wf_id)
    assert loaded is not None
    assert loaded.checkpoint == checkpoint
    assert loaded.title == "Fees"


def test_workflow_store_lists_exact_canonical_subject_scope() -> None:
    store = InMemoryWorkflowStore()
    subject_id = "subject:10000000000040008000000000000001"
    matching = _query().model_copy(update={"subject_ids": (subject_id,)})
    other = _query().model_copy(
        update={
            "query_id": uuid4(),
            "subject_ids": ("subject:10000000000040008000000000000002",),
        }
    )
    for query in (matching, other):
        store.save(
            WorkflowAttempt(
                checkpoint=WorkflowCheckpoint(
                    workflow_id=workflow_id_for_query(query_id=query.query_id),
                    query_id=query.query_id,
                    step=WorkflowStep.PLANNED,
                    updated_at=NOW,
                ),
                title="Scoped research",
                query=query,
            )
        )

    listed = store.list(limit=50, subject_id=subject_id)

    assert [item.query for item in listed] == [matching]


def test_failed_repair_checkpoint_requires_exact_nonvalidated_binding() -> None:
    workflow_id = workflow_id_for_query(query_id=QUERY_ID)
    with pytest.raises(ValueError, match="repair review binding is incomplete"):
        WorkflowCheckpoint(
            workflow_id=workflow_id,
            query_id=QUERY_ID,
            step=WorkflowStep.REPAIR_REVIEW_REQUIRED,
            report_id="report:" + ("a" * 64),
            updated_at=NOW,
        )

    with pytest.raises(ValueError, match="repair review cannot retain validator bindings"):
        WorkflowCheckpoint(
            workflow_id=workflow_id,
            query_id=QUERY_ID,
            step=WorkflowStep.REPAIR_REVIEW_REQUIRED,
            report_id="report:" + ("a" * 64),
            numerical_validation_id="report-numerical-validation:" + ("b" * 64),
            repair_task_id="report-repair:" + ("c" * 64),
            repair_revalidation_id="report-repair-revalidation:" + ("d" * 64),
            updated_at=NOW,
        )


def test_in_memory_store_clears_prior_validation_state_for_failed_repair() -> None:
    store = InMemoryWorkflowStore()
    workflow = ResearchWorkflow(
        orchestrator=_HappyOrchestrator(),  # type: ignore[arg-type]
        store=store,
        interrupt_after=WorkflowStep.DRAFTED,
    )
    query = _query()
    try:
        workflow.start(query=query, title="Fees", now=NOW)
        raise AssertionError("expected interrupt")
    except WorkflowInterrupted as error:
        attempt = store.get(error.checkpoint.workflow_id)
    assert attempt is not None
    assert attempt.numerical_validation is not None
    assert attempt.citation_validation is not None
    assert attempt.lineage_validation is not None
    failed_checkpoint = attempt.checkpoint.model_copy(
        update={
            "step": WorkflowStep.REPAIR_REVIEW_REQUIRED,
            "numerical_validation_id": None,
            "citation_validation_id": None,
            "lineage_validation_id": None,
            "repair_task_id": "report-repair:" + ("a" * 64),
            "repair_revalidation_id": "report-repair-revalidation:" + ("b" * 64),
        }
    )

    store.save(
        WorkflowAttempt(
            checkpoint=failed_checkpoint,
            title=attempt.title,
            query=attempt.query,
            report=attempt.report,
        )
    )

    failed = store.get(failed_checkpoint.workflow_id)
    assert failed is not None
    assert failed.numerical_validation is None
    assert failed.citation_validation is None
    assert failed.lineage_validation is None


def test_repeated_repair_failure_review_is_bound_to_failed_candidate() -> None:
    store = InMemoryWorkflowStore()
    orchestrator = _HappyOrchestrator()
    query = _query()
    packet = orchestrator.retrieve(query=query, now=NOW)
    finding = orchestrator.run_document_specialist(query=query, packet=packet, now=NOW)
    original_report = orchestrator.draft_report(
        query=query,
        packet=packet,
        finding=finding,
        title="Fees",
        now=NOW,
    )
    report = ReportDraft.model_validate(
        original_report.model_copy(
            update={
                "report_id": report_draft_id(
                    run_id=original_report.run_id,
                    title=original_report.title,
                    version=3,
                    assertions=original_report.assertions,
                    citations=original_report.citations,
                ),
                "version": 3,
            }
        )
    )
    workflow_id = workflow_id_for_query(query_id=query.query_id)
    checkpoint = WorkflowCheckpoint(
        workflow_id=workflow_id,
        query_id=query.query_id,
        step=WorkflowStep.REPAIR_REVIEW_REQUIRED,
        run_id=report.run_id,
        report_id=report.report_id,
        repair_task_id="report-repair:" + ("a" * 64),
        repair_revalidation_id="report-repair-revalidation:" + ("b" * 64),
        detail="Second bounded repair failed; analyst disposition required",
        updated_at=NOW,
    )
    store.save(
        WorkflowAttempt(
            checkpoint=checkpoint,
            title="Fees",
            query=query,
            report=report,
        )
    )
    workflow = ResearchWorkflow(
        orchestrator=orchestrator,  # type: ignore[arg-type]
        store=store,
    )
    decision = ReviewDecision(
        decision_id=DECISION_ID,
        report_id=report.report_id,
        context=query.context,
        action=ReviewAction.MARK_UNRESOLVED,
        rationale="The repaired candidate still fails deterministic validation.",
        recorded_at=NOW,
    )

    result = workflow.resume(
        query=query,
        title="Fees",
        human_decision=decision,
        now=NOW,
    )

    assert result.step is WorkflowStep.ABORTED
    assert result.report_id == report.report_id
    assert result.repair_task_id == checkpoint.repair_task_id
    assert result.repair_revalidation_id == checkpoint.repair_revalidation_id


def test_workflow_interrupt_resume_complete() -> None:
    store = InMemoryWorkflowStore()
    orchestrator = _HappyOrchestrator()
    workflow = ResearchWorkflow(
        orchestrator=orchestrator,  # type: ignore[arg-type]
        store=store,
        interrupt_after=WorkflowStep.DRAFTED,
    )
    query = _query()
    try:
        workflow.start(query=query, title="Fees")
        raise AssertionError("expected interrupt")
    except WorkflowInterrupted as error:
        assert error.checkpoint.step is WorkflowStep.AWAITING_HUMAN
        assert error.checkpoint.report_id is not None
        assert error.checkpoint.numerical_validation_id is not None
        assert error.checkpoint.citation_validation_id is not None
        assert error.checkpoint.lineage_validation_id is not None
        report_id = error.checkpoint.report_id
        attempt = store.get(error.checkpoint.workflow_id)
        assert attempt is not None
        assert attempt.numerical_validation is not None
        assert attempt.numerical_validation.report_id == report_id
        assert attempt.citation_validation is not None
        assert attempt.citation_validation.report_id == report_id
        assert attempt.lineage_validation is not None
        assert attempt.lineage_validation.report_id == report_id
        assert orchestrator.validated_report_ids == [report_id]
        assert orchestrator.citation_validated_report_ids == [report_id]
        assert orchestrator.lineage_validated_report_ids == [report_id]

    # Simulate process restart: new workflow instance, same durable store.
    resumed = ResearchWorkflow(
        orchestrator=_HappyOrchestrator(),  # type: ignore[arg-type]
        store=store,
        interrupt_after=WorkflowStep.DRAFTED,
    )
    decision = ReviewDecision(
        decision_id=DECISION_ID,
        report_id=report_id,
        context=query.context,
        action=ReviewAction.APPROVE,
        rationale="Citations resolve.",
        recorded_at=NOW,
    )
    checkpoint = resumed.resume(query=query, title="Fees", human_decision=decision)
    assert checkpoint.step is WorkflowStep.COMPLETED


def test_numerical_failure_cannot_reach_human_review() -> None:
    store = InMemoryWorkflowStore()
    workflow = ResearchWorkflow(
        orchestrator=_FailingNumericalOrchestrator(),  # type: ignore[arg-type]
        store=store,
        interrupt_after=WorkflowStep.DRAFTED,
    )
    query = _query()

    try:
        workflow.start(query=query, title="Fees", now=NOW)
        raise AssertionError("expected numerical validation failure")
    except ReportValidationFailure as error:
        assert error.failure_kind is ReportRepairFailureKind.NUMERICAL_MISMATCH
        assert error.affected_section_ids == ("findings",)
        assert error.deterministic_failure_codes == ("numerical_validation_failed",)

    attempt = store.get(workflow_id_for_query(query_id=query.query_id))
    assert attempt is not None
    assert attempt.checkpoint.step is WorkflowStep.DRAFTED
    assert attempt.checkpoint.numerical_validation_id is None
    assert attempt.numerical_validation is None


def test_lineage_failure_cannot_reach_human_review() -> None:
    store = InMemoryWorkflowStore()
    workflow = ResearchWorkflow(
        orchestrator=_FailingLineageOrchestrator(),  # type: ignore[arg-type]
        store=store,
        interrupt_after=WorkflowStep.DRAFTED,
    )
    query = _query()

    try:
        workflow.start(query=query, title="Fees", now=NOW)
        raise AssertionError("expected report lineage validation failure")
    except ReportValidationFailure as error:
        assert error.failure_kind is ReportRepairFailureKind.UNSUPPORTED_CLAIM
        assert error.affected_section_ids == ("findings",)
        assert error.deterministic_failure_codes == ("lineage_validation_failed",)

    attempt = store.get(workflow_id_for_query(query_id=query.query_id))
    assert attempt is not None
    assert attempt.checkpoint.step is WorkflowStep.CITATIONS_VALIDATED
    assert attempt.checkpoint.numerical_validation_id is not None
    assert attempt.numerical_validation is not None
    assert attempt.checkpoint.citation_validation_id is not None
    assert attempt.citation_validation is not None
    assert attempt.checkpoint.lineage_validation_id is None
    assert attempt.lineage_validation is None


def test_citation_failure_cannot_reach_lineage_or_human_review() -> None:
    store = InMemoryWorkflowStore()
    workflow = ResearchWorkflow(
        orchestrator=_FailingCitationOrchestrator(),  # type: ignore[arg-type]
        store=store,
        interrupt_after=WorkflowStep.DRAFTED,
    )
    query = _query()

    try:
        workflow.start(query=query, title="Fees", now=NOW)
        raise AssertionError("expected citation dependency validation failure")
    except ReportValidationFailure as error:
        assert error.failure_kind is ReportRepairFailureKind.MISSING_CITATION
        assert error.affected_section_ids == ("findings",)
        assert error.deterministic_failure_codes == ("citation_validation_failed",)

    attempt = store.get(workflow_id_for_query(query_id=query.query_id))
    assert attempt is not None
    assert attempt.checkpoint.step is WorkflowStep.NUMERICALLY_VALIDATED
    assert attempt.numerical_validation is not None
    assert attempt.checkpoint.citation_validation_id is None
    assert attempt.citation_validation is None
    assert attempt.checkpoint.lineage_validation_id is None
    assert attempt.lineage_validation is None
