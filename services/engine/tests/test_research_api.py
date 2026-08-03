"""Loopback research API contract tests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from json import dumps
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from rsi_atlas_contracts import (
    ArtifactCommandContext,
    CitationBinding,
    CitationRole,
    ComponentRank,
    CoverageCell,
    CoverageStatus,
    DataCutoffManifest,
    EvidencePacket,
    FindingCompletionStatus,
    FusedEvidenceItem,
    QueryFamily,
    ReportDraft,
    ReportPublicationOutcome,
    ReportRepairFailureKind,
    ReportRepairNextAction,
    ReportRepairRetrievalExpansion,
    ReportRepairRetrievalStrategy,
    ReportRepairSectionEdit,
    ReportSection,
    ResearchAssertion,
    ResearchQuery,
    RetrievalAbstention,
    RetrievalDataPlane,
    RetrievalOutcome,
    RetrievalReplayComparison,
    ReviewAction,
    ReviewDecision,
    SpecialistFinding,
    SpecialistType,
    citation_binding_id,
    data_cutoff_manifest_hash,
    evidence_packet_id,
    report_draft_id,
    report_repair_retrieval_expansion_hash,
    research_assertion_id,
    research_query_hash,
    retrieval_comparison_hash,
    retrieval_run_id,
    specialist_finding_id,
)
from rsi_atlas_engine import research as research_module
from rsi_atlas_engine.api import create_app
from rsi_atlas_engine.research import ResearchFacade, ResearchServices
from rsi_atlas_engine.research_projection import (
    ResearchContextProjection,
    ResearchProjectionService,
    ResearchWorkflowDetail,
)
from rsi_atlas_ingestion.embedding import EmbeddingError
from rsi_atlas_recovery import SafeModeBlocked, SafeModeController, SafeModeStore
from rsi_atlas_research import (
    ReportRepairWorkflowResult,
    assess_report_repair_candidate,
    build_report_repair_candidate,
    create_report_repair_task,
    record_report_repair_revalidation,
)
from rsi_atlas_research.workflow import (
    WorkflowAttempt,
    WorkflowCheckpoint,
    WorkflowStep,
    workflow_id_for_query,
)
from rsi_atlas_retrieval import DenseQueryUnavailable
from rsi_atlas_storage.retrieval_research_repository import (
    ReviewDecisionConflictError,
)

TENANT_ID = UUID("00000000-0000-4000-8000-000000000001")
WORKSPACE_ID = UUID("00000000-0000-4000-8000-000000000002")
ACTOR_ID = UUID("00000000-0000-4000-8000-000000000003")
TRACE_ID = UUID("00000000-0000-4000-8000-000000000004")
QUERY_ID = UUID("00000000-0000-4000-8000-0000000000aa")
INDEX_VERSION_ID = UUID("00000000-0000-4000-8000-0000000000cc")
DECISION_ID = UUID("00000000-0000-4000-8000-0000000000dd")
DOCUMENT_VERSION = "canonical:" + ("a" * 64)
CHUNK_SET_ID = "chunkset:" + ("b" * 64)
CHUNK_ID = "chunk:" + ("c" * 64)
PUBLICATION_ID = "publication:" + ("d" * 64)
REPORT_ID = "report:" + ("a" * 64)
EXCERPT_HASH = "e" * 64
NOW = datetime(2026, 7, 19, 12, 0, tzinfo=UTC)


def _headers() -> dict[str, str]:
    return {
        "x-rsi-tenant-id": str(TENANT_ID),
        "x-rsi-actor-id": str(ACTOR_ID),
        "x-rsi-trace-id": str(TRACE_ID),
    }


def _context() -> ArtifactCommandContext:
    return ArtifactCommandContext(
        tenant_id=TENANT_ID,
        workspace_id=WORKSPACE_ID,
        actor_id=ACTOR_ID,
        trace_id=TRACE_ID,
    )


def _packet() -> EvidencePacket:
    cutoff_hash = data_cutoff_manifest_hash(
        effective_as_of=NOW,
        document_cutoff=NOW,
        publication_ids=(PUBLICATION_ID,),
        index_version_ids=(INDEX_VERSION_ID,),
        staleness_findings=(),
    )
    cutoff = DataCutoffManifest(
        effective_as_of=NOW,
        document_cutoff=NOW,
        publication_ids=(PUBLICATION_ID,),
        index_version_ids=(INDEX_VERSION_ID,),
        staleness_findings=(),
        manifest_hash=cutoff_hash,
    )
    plan_hash = "f" * 64
    run_id = retrieval_run_id(query_id=QUERY_ID, plan_hash=plan_hash, cutoff_hash=cutoff_hash)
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
        text_preview="Token unlocks begin in 2027.",
    )
    return EvidencePacket(
        packet_id=evidence_packet_id(
            run_id=run_id,
            plan_hash=plan_hash,
            cutoff_hash=cutoff_hash,
            items=(item,),
        ),
        run_id=run_id,
        query_id=QUERY_ID,
        plan_hash=plan_hash,
        cutoff=cutoff,
        items=(item,),
        coverage=(
            CoverageCell(
                requirement_id="primary_document_evidence",
                status=CoverageStatus.SATISFIED,
                detail="ok",
            ),
        ),
        recorded_at=NOW,
    )


class FakeResearchService:
    def research_context(self, *, context: ArtifactCommandContext) -> ResearchContextProjection:
        if context.workspace_id != WORKSPACE_ID:
            return ResearchContextProjection(documents=())
        return ResearchContextProjection.model_validate(
            {
                "documents": [
                    {
                        "document_version_id": DOCUMENT_VERSION,
                        "title": "Protocol whitepaper",
                        "source_filename": "Protocol whitepaper.pdf",
                        "published_at": NOW,
                        "chunk_sets": [
                            {
                                "chunk_set_id": CHUNK_SET_ID,
                                "strategy_id": "parent_child",
                                "chunk_count": 8,
                                "index_version_id": INDEX_VERSION_ID,
                                "publication_id": PUBLICATION_ID,
                                "activated_at": NOW,
                                "is_current": True,
                            }
                        ],
                    }
                ]
            }
        )

    def retrieve(
        self, *, query: ResearchQuery, persist: bool = True
    ) -> EvidencePacket | RetrievalAbstention:
        del persist
        if "missing" in query.text:
            cutoff_hash = data_cutoff_manifest_hash(
                effective_as_of=NOW,
                document_cutoff=NOW,
                publication_ids=(PUBLICATION_ID,),
                index_version_ids=(INDEX_VERSION_ID,),
                staleness_findings=(),
            )
            return RetrievalAbstention(
                run_id=retrieval_run_id(
                    query_id=query.query_id,
                    plan_hash="f" * 64,
                    cutoff_hash=cutoff_hash,
                ),
                query_id=query.query_id,
                plan_hash="f" * 64,
                cutoff=DataCutoffManifest(
                    effective_as_of=NOW,
                    document_cutoff=NOW,
                    publication_ids=(PUBLICATION_ID,),
                    index_version_ids=(INDEX_VERSION_ID,),
                    staleness_findings=(),
                    manifest_hash=cutoff_hash,
                ),
                coverage=(
                    CoverageCell(
                        requirement_id="primary_document_evidence",
                        status=CoverageStatus.MISSING,
                        detail="none",
                    ),
                ),
                reason="insufficient evidence for material question",
                recorded_at=NOW,
            )
        return _packet()

    def replay_exact(
        self,
        *,
        context: ArtifactCommandContext,
        run_id: str,
    ) -> EvidencePacket | RetrievalAbstention | None:
        packet = _packet()
        if context.workspace_id == WORKSPACE_ID and run_id == packet.run_id:
            return packet
        return None

    def replay_recomputed(
        self,
        *,
        context: ArtifactCommandContext,
        run_id: str,
    ) -> EvidencePacket | RetrievalAbstention | None:
        return self.replay_exact(context=context, run_id=run_id)

    def replay_comparative(
        self,
        *,
        context: ArtifactCommandContext,
        run_id: str,
    ) -> RetrievalReplayComparison | None:
        packet = self.replay_exact(context=context, run_id=run_id)
        if packet is None:
            return None
        comparison_hash = retrieval_comparison_hash(
            baseline_snapshot_hash="1" * 64,
            candidate_fusion_configuration_hash="2" * 64,
            candidate_rerank_configuration_hash="3" * 64,
            baseline_result=packet,
            candidate_result=packet,
            item_differences=(),
        )
        return RetrievalReplayComparison(
            baseline_snapshot_hash="1" * 64,
            candidate_fusion_configuration_hash="2" * 64,
            candidate_rerank_configuration_hash="3" * 64,
            baseline_result=packet,
            candidate_result=packet,
            item_differences=(),
            changed=False,
            comparison_hash=comparison_hash,
        )

    def run_document_specialist(
        self,
        *,
        query: ResearchQuery,
        packet: EvidencePacket,
        subquestion: str | None = None,
    ) -> SpecialistFinding:
        del query, subquestion
        task_id = "task:" + ("1" * 64)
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
            recorded_at=NOW,
        )

    def draft_report(
        self,
        *,
        query: ResearchQuery,
        packet: EvidencePacket,
        finding: SpecialistFinding,
        title: str,
    ) -> ReportDraft:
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
            recorded_at=NOW,
        )

    def review_report(
        self,
        *,
        query: ResearchQuery,
        report: ReportDraft,
        action: ReviewAction,
        rationale: str,
    ) -> ReviewDecision:
        del query
        return ReviewDecision(
            decision_id=DECISION_ID,
            report_id=report.report_id,
            context=report.context,
            action=action,
            rationale=rationale,
            recorded_at=NOW,
        )

    def start_workflow(self, *, query: ResearchQuery, title: str) -> dict[str, object]:
        checkpoint = WorkflowCheckpoint(
            workflow_id=workflow_id_for_query(query_id=query.query_id),
            query_id=query.query_id,
            step=WorkflowStep.AWAITING_HUMAN,
            report_id=REPORT_ID,
            updated_at=NOW,
            detail=title,
        )
        return {"checkpoint": checkpoint.model_dump(mode="json"), "interrupted": True}

    def resume_workflow(
        self,
        *,
        context: ArtifactCommandContext,
        workflow_id: UUID,
        action: ReviewAction | None = None,
        rationale: str | None = None,
        decision_id: UUID | None = None,
    ) -> dict[str, object]:
        assert context == _context()
        assert workflow_id == workflow_id_for_query(query_id=QUERY_ID)
        if action is not None:
            assert rationale == "Citations resolve."
            assert decision_id == DECISION_ID
        step = WorkflowStep.COMPLETED if action is not None else WorkflowStep.AWAITING_HUMAN
        checkpoint = WorkflowCheckpoint(
            workflow_id=workflow_id,
            query_id=QUERY_ID,
            step=step,
            report_id=REPORT_ID,
            updated_at=NOW,
        )
        return {
            "checkpoint": checkpoint.model_dump(mode="json"),
            "interrupted": action is None,
        }

    def get_workflow(self, *, context: ArtifactCommandContext, workflow_id: UUID) -> object | None:
        del context, workflow_id
        return None

    def workflow_detail(
        self, *, context: ArtifactCommandContext, workflow_id: UUID
    ) -> ResearchWorkflowDetail | None:
        if context.workspace_id != WORKSPACE_ID:
            return None
        expected = workflow_id_for_query(query_id=QUERY_ID)
        if workflow_id != expected:
            return None
        return ResearchWorkflowDetail(
            checkpoint=WorkflowCheckpoint(
                workflow_id=expected,
                query_id=QUERY_ID,
                step=WorkflowStep.PLANNED,
                detail="Planning",
                updated_at=NOW,
            ),
            title="Unlock note",
        )

    def list_workflows(self, *, context: ArtifactCommandContext, limit: int = 50) -> list[object]:
        del context, limit
        return []

    def start_workflow_repair(
        self,
        *,
        context: ArtifactCommandContext,
        workflow_id: UUID,
        failure_kind: ReportRepairFailureKind,
        affected_section_ids: tuple[str, ...],
        deterministic_failure_codes: tuple[str, ...],
    ):
        assert context == _context()
        assert workflow_id == workflow_id_for_query(query_id=QUERY_ID)
        query = ResearchQuery(
            context=context,
            query_id=QUERY_ID,
            text="Bitcoin unlock schedule",
            document_version_ids=(DOCUMENT_VERSION,),
            chunk_set_ids=(CHUNK_SET_ID,),
            as_of=NOW,
            query_family=QueryFamily.NARRATIVE_EXPLANATION,
            latency_budget_ms=5_000,
            context_budget_tokens=2_048,
        )
        packet = _packet()
        finding = self.run_document_specialist(query=query, packet=packet)
        report = self.draft_report(
            query=query,
            packet=packet,
            finding=finding,
            title="Unlock note",
        )
        self.repair_original = report
        self.repair_task = create_report_repair_task(
            report=report,
            round_number=1,
            failure_kind=failure_kind,
            affected_section_ids=affected_section_ids,
            numerical_bindings=(),
            deterministic_failure_codes=deterministic_failure_codes,
            created_at=NOW,
        )
        return self.repair_task

    def submit_workflow_repair_candidate(
        self,
        *,
        context: ArtifactCommandContext,
        workflow_id: UUID,
        task_id: str,
        candidate: ReportDraft,
    ) -> ReportRepairWorkflowResult:
        assert context == _context()
        assert workflow_id == workflow_id_for_query(query_id=QUERY_ID)
        assert task_id == self.repair_task.task_id
        assessment = assess_report_repair_candidate(
            task=self.repair_task,
            original=self.repair_original,
            candidate=candidate,
            original_numerical_bindings=(),
            candidate_numerical_bindings=(),
            evaluated_at=NOW,
        )
        revalidation = record_report_repair_revalidation(
            task=self.repair_task,
            assessment=assessment,
            numerical_validation_id="report-numerical-validation:" + ("6" * 64),
            citation_validation_id="citation-dependency-validation:" + ("7" * 64),
            lineage_validation_id="report-lineage-validation:" + ("8" * 64),
            deterministic_failure_codes=(),
            evaluated_at=NOW,
        )
        return ReportRepairWorkflowResult(
            task=self.repair_task,
            assessment=assessment,
            revalidation=revalidation,
        )

    def submit_workflow_repair_edits(
        self,
        *,
        context: ArtifactCommandContext,
        workflow_id: UUID,
        task_id: str,
        edits: tuple[ReportRepairSectionEdit, ...],
        expanded_run_id: str | None,
    ) -> ReportRepairWorkflowResult:
        assert expanded_run_id is None
        candidate = build_report_repair_candidate(
            task=self.repair_task,
            original=self.repair_original,
            edits=edits,
            candidate_run_id=None,
            recorded_at=NOW,
        )
        return self.submit_workflow_repair_candidate(
            context=context,
            workflow_id=workflow_id,
            task_id=task_id,
            candidate=candidate,
        )

    def regenerate_workflow_repair_candidate(
        self,
        *,
        context: ArtifactCommandContext,
        workflow_id: UUID,
        task_id: str,
        expanded_run_id: str,
    ) -> ReportRepairWorkflowResult:
        assert expanded_run_id == "retrievalrun:" + ("f" * 64)
        original_section = self.repair_original.sections[0]
        return self.submit_workflow_repair_edits(
            context=context,
            workflow_id=workflow_id,
            task_id=task_id,
            edits=(
                ReportRepairSectionEdit(
                    section_id=original_section.section_id,
                    title="Regenerated findings",
                    prose=original_section.prose,
                ),
            ),
            expanded_run_id=None,
        )

    def expand_workflow_repair_retrieval(
        self,
        *,
        context: ArtifactCommandContext,
        workflow_id: UUID,
        task_id: str,
        query: ResearchQuery,
    ) -> ReportRepairRetrievalExpansion:
        assert context == _context()
        assert workflow_id == workflow_id_for_query(query_id=QUERY_ID)
        assert task_id == self.repair_task.task_id
        expanded_run_id = "retrievalrun:" + ("f" * 64)
        strategy = ReportRepairRetrievalStrategy.EXACT_CITATION_SEARCH
        expansion_hash = report_repair_retrieval_expansion_hash(
            task_id=task_id,
            original_report_id=self.repair_original.report_id,
            original_run_id=self.repair_original.run_id,
            original_snapshot_hash="a" * 64,
            expanded_query_hash=research_query_hash(query),
            expanded_run_id=expanded_run_id,
            expanded_snapshot_hash="b" * 64,
            strategy=strategy,
            outcome=RetrievalOutcome.PACKET,
            packet_id="evidencepacket:" + ("c" * 64),
        )
        return ReportRepairRetrievalExpansion(
            expansion_id=f"report-repair-retrieval:{expansion_hash}",
            task_id=task_id,
            original_report_id=self.repair_original.report_id,
            original_run_id=self.repair_original.run_id,
            original_snapshot_hash="a" * 64,
            expanded_query_hash=research_query_hash(query),
            expanded_run_id=expanded_run_id,
            expanded_snapshot_hash="b" * 64,
            strategy=strategy,
            outcome=RetrievalOutcome.PACKET,
            packet_id="evidencepacket:" + ("c" * 64),
            created_at=NOW,
        )


def test_research_context_route_returns_active_evidence_and_requires_identity() -> None:
    client = TestClient(create_app(research_service=FakeResearchService()))

    response = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/research-context",
        headers=_headers(),
    )

    assert response.status_code == 200
    assert response.json() == {
        "documents": [
            {
                "document_version_id": DOCUMENT_VERSION,
                "title": "Protocol whitepaper",
                "source_filename": "Protocol whitepaper.pdf",
                "published_at": "2026-07-19T12:00:00Z",
                "chunk_sets": [
                    {
                        "chunk_set_id": CHUNK_SET_ID,
                        "strategy_id": "parent_child",
                        "chunk_count": 8,
                        "index_version_id": str(INDEX_VERSION_ID),
                        "publication_id": PUBLICATION_ID,
                        "activated_at": "2026-07-19T12:00:00Z",
                        "is_current": True,
                    }
                ],
            }
        ]
    }
    assert client.get(f"/v1/workspaces/{WORKSPACE_ID}/research-context").status_code == 422
    other_workspace = UUID("00000000-0000-4000-8000-000000000099")
    assert client.get(
        f"/v1/workspaces/{other_workspace}/research-context",
        headers=_headers(),
    ).json() == {"documents": []}


def test_research_projection_groups_rows_and_validates_eligibility() -> None:
    class FakeProcessingRepository:
        def list_active_research_evidence(
            self, *, context: ArtifactCommandContext
        ) -> list[dict[str, object]]:
            assert context == _context()
            return [
                {
                    "document_version_id": DOCUMENT_VERSION,
                    "chunk_set_id": CHUNK_SET_ID,
                    "index_version_id": INDEX_VERSION_ID,
                    "publication_id": PUBLICATION_ID,
                    "index_status": "active",
                    "activated_at": NOW,
                    "published_at": NOW,
                    "strategy_id": "parent_child",
                    "chunk_count": 8,
                    "source_filename": "Protocol whitepaper.pdf",
                },
                {
                    "document_version_id": DOCUMENT_VERSION,
                    "chunk_set_id": "chunkset:" + ("f" * 64),
                    "index_version_id": UUID("00000000-0000-4000-8000-0000000000ee"),
                    "publication_id": "publication:" + ("1" * 64),
                    "index_status": "active",
                    "activated_at": NOW,
                    "published_at": NOW,
                    "strategy_id": "page_based",
                    "chunk_count": 4,
                    "source_filename": "Protocol whitepaper.pdf",
                },
            ]

    service = ResearchProjectionService(FakeProcessingRepository())

    projection = service.list_context(context=_context())

    assert len(projection.documents) == 1
    assert projection.documents[0].title == "Protocol whitepaper"
    assert [item.strategy_id for item in projection.documents[0].chunk_sets] == [
        "parent_child",
        "page_based",
    ]
    assert (
        service.assert_eligible(
            context=_context(),
            document_version_id=DOCUMENT_VERSION,
            chunk_set_id=CHUNK_SET_ID,
        )
        == projection.documents[0].chunk_sets[0]
    )
    with pytest.raises(LookupError, match="research_evidence_not_eligible"):
        service.assert_eligible(
            context=_context(),
            document_version_id=DOCUMENT_VERSION,
            chunk_set_id="chunkset:" + ("0" * 64),
        )


def test_workflow_detail_resolves_report_citations_to_persisted_chunks() -> None:
    from rsi_atlas_engine.research_projection import ResearchProjectionService

    query = ResearchQuery(
        context=_context(),
        query_id=QUERY_ID,
        text="Bitcoin unlock schedule",
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    packet = _packet()
    fake_research = FakeResearchService()
    finding = fake_research.run_document_specialist(query=query, packet=packet)
    report = fake_research.draft_report(
        query=query,
        packet=packet,
        finding=finding,
        title="Unlock note",
    )
    repaired = ReportDraft.model_validate(
        report.model_copy(
            update={
                "report_id": report_draft_id(
                    run_id=report.run_id,
                    title=report.title,
                    version=2,
                    assertions=report.assertions,
                    citations=report.citations,
                ),
                "sections": (report.sections[0].model_copy(update={"title": "Repaired findings"}),),
                "version": 2,
            }
        )
    )
    repair_task = create_report_repair_task(
        report=report,
        round_number=1,
        failure_kind=ReportRepairFailureKind.OVERSTRONG_WORDING,
        affected_section_ids=(report.sections[0].section_id,),
        numerical_bindings=(),
        deterministic_failure_codes=("unsupported_claim",),
        created_at=NOW,
    )
    repair_assessment = assess_report_repair_candidate(
        task=repair_task,
        original=report,
        candidate=repaired,
        original_numerical_bindings=(),
        candidate_numerical_bindings=(),
        evaluated_at=NOW,
    )
    repair_revalidation = record_report_repair_revalidation(
        task=repair_task,
        assessment=repair_assessment,
        numerical_validation_id=None,
        citation_validation_id=None,
        lineage_validation_id=None,
        deterministic_failure_codes=("unsupported_claim",),
        evaluated_at=NOW,
    )
    workflow_id = workflow_id_for_query(query_id=query.query_id)
    checkpoint = WorkflowCheckpoint(
        workflow_id=workflow_id,
        query_id=query.query_id,
        step=WorkflowStep.AWAITING_HUMAN,
        run_id=packet.run_id,
        packet_id=packet.packet_id,
        finding_task_id=finding.task_id,
        report_id=report.report_id,
        detail="Awaiting analyst review",
        updated_at=NOW,
    )

    class FakeProcessingRepository:
        def list_active_research_evidence(
            self, *, context: ArtifactCommandContext
        ) -> list[dict[str, object]]:
            del context
            return []

        def get_chunk_set_manifest(
            self, *, context: ArtifactCommandContext, chunk_set_id: str
        ) -> dict[str, object] | None:
            assert context == _context()
            assert chunk_set_id == CHUNK_SET_ID
            return {
                "chunk_set": {
                    "chunks": [
                        {
                            "chunk_id": CHUNK_ID,
                            "page_numbers": [1],
                        }
                    ]
                }
            }

    class FakeWorkflowRepository:
        def get_attempt(
            self, *, context: ArtifactCommandContext, workflow_id: UUID
        ) -> dict[str, object] | None:
            assert context == _context()
            assert workflow_id == checkpoint.workflow_id
            return {
                "checkpoint": checkpoint.model_dump(mode="json"),
                "title": "Unlock note",
                "query_payload": query.model_dump(mode="json"),
                "packet_payload": packet.model_dump(mode="json"),
                "finding_payload": finding.model_dump(mode="json"),
                "report_payload": report.model_dump(mode="json"),
            }

    class FakeResearchRepository:
        def get_run(
            self, *, context: ArtifactCommandContext, run_id: str
        ) -> dict[str, object] | None:
            assert context == _context()
            assert run_id == packet.run_id
            return packet.model_dump(mode="json")

        def list_reviews(
            self, *, context: ArtifactCommandContext, report_id: str
        ) -> list[dict[str, object]]:
            assert context == _context()
            assert report_id == report.report_id
            return []

    class FakeRepairRepository:
        def list_report_versions(
            self, *, context: ArtifactCommandContext, run_id: str
        ) -> tuple[ReportDraft, ...]:
            assert context == _context()
            assert run_id == report.run_id
            return report, repaired

        def list_repair_tasks_for_run(self, *, context: ArtifactCommandContext, run_id: str):
            assert context == _context()
            assert run_id == report.run_id
            return (repair_task,)

        def get_repair_assessment_for_task(self, *, context: ArtifactCommandContext, task_id: str):
            assert context == _context()
            assert task_id == repair_task.task_id
            return repair_assessment

        def get_repair_revalidation_for_task(
            self, *, context: ArtifactCommandContext, task_id: str
        ):
            assert context == _context()
            assert task_id == repair_task.task_id
            return repair_revalidation

        def list_repair_retrieval_expansions_for_task(
            self, *, context: ArtifactCommandContext, task_id: str
        ) -> tuple[object, ...]:
            assert context == _context()
            assert task_id == repair_task.task_id
            return ()

    service = ResearchProjectionService(
        FakeProcessingRepository(),
        workflow_repository=FakeWorkflowRepository(),
        research_repository=FakeResearchRepository(),
        repair_repository=FakeRepairRepository(),
    )

    detail = service.workflow_detail(context=_context(), workflow_id=workflow_id)

    assert detail is not None
    assert detail.checkpoint == checkpoint
    assert detail.query == query
    assert detail.packet == packet
    assert detail.abstention is None
    assert detail.finding == finding
    assert detail.report == report
    assert detail.report_versions == (report, repaired)
    assert detail.repair_cycles[0].task == repair_task
    assert detail.repair_cycles[0].assessment == repair_assessment
    assert detail.repair_cycles[0].revalidation == repair_revalidation
    assert detail.citations[0].chunk_id == report.citations[0].chunk_id
    assert detail.citations[0].text_preview == packet.items[0].text_preview
    assert detail.citations[0].page_numbers == (1,)
    assert detail.issues == ()


def test_workflow_detail_surfaces_every_material_citation_lineage_break() -> None:
    query = ResearchQuery(
        context=_context(),
        query_id=QUERY_ID,
        text="Bitcoin unlock schedule",
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    packet = _packet()
    fake_research = FakeResearchService()
    finding = fake_research.run_document_specialist(query=query, packet=packet)
    report = fake_research.draft_report(
        query=query,
        packet=packet,
        finding=finding,
        title="Unlock note",
    )
    mismatched_hash = "f" * 64
    mismatched_citation = CitationBinding(
        citation_id=citation_binding_id(
            assertion_id=report.citations[0].assertion_id,
            chunk_id=CHUNK_ID,
            role=CitationRole.DIRECT_SUPPORT,
            excerpt_hash=mismatched_hash,
        ),
        assertion_id=report.citations[0].assertion_id,
        chunk_id=CHUNK_ID,
        role=CitationRole.DIRECT_SUPPORT,
        excerpt_hash=mismatched_hash,
        locator=report.citations[0].locator,
    )
    mismatched_report = ReportDraft(
        report_id=report_draft_id(
            run_id=packet.run_id,
            title=report.title,
            version=report.version,
            assertions=report.assertions,
            citations=(mismatched_citation,),
        ),
        run_id=packet.run_id,
        context=report.context,
        title=report.title,
        sections=report.sections,
        assertions=report.assertions,
        citations=(mismatched_citation,),
        outcome=report.outcome,
        version=report.version,
        recorded_at=report.recorded_at,
    )
    alternate_item = packet.items[0].model_copy(update={"chunk_id": "chunk:" + ("1" * 64)})
    alternate_packet = EvidencePacket(
        packet_id=evidence_packet_id(
            run_id=packet.run_id,
            plan_hash=packet.plan_hash,
            cutoff_hash=packet.cutoff.manifest_hash,
            items=(alternate_item,),
        ),
        run_id=packet.run_id,
        query_id=packet.query_id,
        plan_hash=packet.plan_hash,
        cutoff=packet.cutoff,
        items=(alternate_item,),
        coverage=packet.coverage,
        recorded_at=packet.recorded_at,
    )

    class FakeProcessingRepository:
        def list_active_research_evidence(
            self, *, context: ArtifactCommandContext
        ) -> list[dict[str, object]]:
            del context
            return []

        def get_chunk_set_manifest(
            self, *, context: ArtifactCommandContext, chunk_set_id: str
        ) -> dict[str, object] | None:
            del context, chunk_set_id
            return {"chunk_set": {"chunks": []}}

    class FakeWorkflowRepository:
        report_value = mismatched_report
        packet_value = packet

        def get_attempt(
            self, *, context: ArtifactCommandContext, workflow_id: UUID
        ) -> dict[str, object] | None:
            del context
            checkpoint = WorkflowCheckpoint(
                workflow_id=workflow_id,
                query_id=query.query_id,
                step=WorkflowStep.AWAITING_HUMAN,
                run_id=self.packet_value.run_id,
                packet_id=self.packet_value.packet_id,
                finding_task_id=finding.task_id,
                report_id=self.report_value.report_id,
                updated_at=NOW,
            )
            return {
                "checkpoint": checkpoint.model_dump(mode="json"),
                "title": "Unlock note",
                "query_payload": query.model_dump(mode="json"),
                "packet_payload": self.packet_value.model_dump(mode="json"),
                "finding_payload": finding.model_dump(mode="json"),
                "report_payload": self.report_value.model_dump(mode="json"),
            }

    class FakeResearchRepository:
        packet_value = packet

        def get_run(
            self, *, context: ArtifactCommandContext, run_id: str
        ) -> dict[str, object] | None:
            del context, run_id
            return self.packet_value.model_dump(mode="json")

        def list_reviews(
            self, *, context: ArtifactCommandContext, report_id: str
        ) -> list[dict[str, object]]:
            del context, report_id
            return []

    workflow_repository = FakeWorkflowRepository()
    research_repository = FakeResearchRepository()
    service = ResearchProjectionService(
        FakeProcessingRepository(),
        workflow_repository=workflow_repository,
        research_repository=research_repository,
    )
    workflow_id = workflow_id_for_query(query_id=query.query_id)

    mismatched_detail = service.workflow_detail(
        context=_context(),
        workflow_id=workflow_id,
    )
    assert mismatched_detail is not None

    workflow_repository.report_value = report
    workflow_repository.packet_value = alternate_packet
    research_repository.packet_value = alternate_packet
    missing_packet_detail = service.workflow_detail(
        context=_context(),
        workflow_id=workflow_id,
    )
    assert missing_packet_detail is not None

    assert {issue.code for issue in (*mismatched_detail.issues, *missing_packet_detail.issues)} == {
        "citation_packet_item_missing",
        "citation_excerpt_hash_mismatch",
        "citation_chunk_missing",
    }


def test_workflow_detail_projects_persisted_abstention_without_a_report() -> None:
    query = ResearchQuery(
        context=_context(),
        query_id=QUERY_ID,
        text="missing evidence",
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    abstention = FakeResearchService().retrieve(query=query)
    assert isinstance(abstention, RetrievalAbstention)
    workflow_id = workflow_id_for_query(query_id=query.query_id)
    checkpoint = WorkflowCheckpoint(
        workflow_id=workflow_id,
        query_id=query.query_id,
        step=WorkflowStep.ABORTED,
        run_id=abstention.run_id,
        detail=abstention.reason,
        updated_at=NOW,
    )

    class FakeProcessingRepository:
        def list_active_research_evidence(
            self, *, context: ArtifactCommandContext
        ) -> list[dict[str, object]]:
            del context
            return []

        def get_chunk_set_manifest(
            self, *, context: ArtifactCommandContext, chunk_set_id: str
        ) -> dict[str, object] | None:
            raise AssertionError((context, chunk_set_id))

    class FakeWorkflowRepository:
        def get_attempt(
            self, *, context: ArtifactCommandContext, workflow_id: UUID
        ) -> dict[str, object] | None:
            del context, workflow_id
            return {
                "checkpoint": checkpoint.model_dump(mode="json"),
                "title": "Missing evidence note",
                "query_payload": query.model_dump(mode="json"),
                "packet_payload": None,
                "finding_payload": None,
                "report_payload": None,
            }

    class FakeResearchRepository:
        def get_run(
            self, *, context: ArtifactCommandContext, run_id: str
        ) -> dict[str, object] | None:
            del context, run_id
            return abstention.model_dump(mode="json")

        def list_reviews(
            self, *, context: ArtifactCommandContext, report_id: str
        ) -> list[dict[str, object]]:
            raise AssertionError((context, report_id))

    detail = ResearchProjectionService(
        FakeProcessingRepository(),
        workflow_repository=FakeWorkflowRepository(),
        research_repository=FakeResearchRepository(),
    ).workflow_detail(context=_context(), workflow_id=workflow_id)

    assert detail is not None
    assert detail.checkpoint.step is WorkflowStep.ABORTED
    assert detail.packet is None
    assert detail.abstention == abstention
    assert detail.report is None
    assert detail.citations == ()
    assert detail.issues == ()


def test_research_retrieve_and_report_routes() -> None:
    client = TestClient(create_app(research_service=FakeResearchService()))
    query = ResearchQuery(
        context=_context(),
        query_id=QUERY_ID,
        text="Bitcoin unlock schedule",
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    retrieved = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research:retrieve",
        headers=_headers(),
        json=query.model_dump(mode="json"),
    )
    assert retrieved.status_code == 200
    assert retrieved.json()["outcome"] == "packet"
    packet = EvidencePacket.model_validate_json(dumps(retrieved.json()))

    replayed = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/research/runs/{packet.run_id}/replay",
        headers=_headers(),
    )
    assert replayed.status_code == 200
    assert EvidencePacket.model_validate_json(dumps(replayed.json())) == packet

    recomputed = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/research/runs/{packet.run_id}/replay/recomputed",
        headers=_headers(),
    )
    assert recomputed.status_code == 200
    assert EvidencePacket.model_validate_json(dumps(recomputed.json())) == packet

    comparative = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/research/runs/{packet.run_id}/replay/comparative",
        headers=_headers(),
    )
    assert comparative.status_code == 200
    comparison = RetrievalReplayComparison.model_validate_json(dumps(comparative.json()))
    assert comparison.baseline_result == packet
    assert comparison.changed is False

    missing_replay = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/research/runs/retrievalrun:{'0' * 64}/replay",
        headers=_headers(),
    )
    assert missing_replay.status_code == 404
    assert missing_replay.json() == {"detail": "Research run was not found."}

    finding_response = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/specialist:document",
        headers=_headers(),
        json={"query": query.model_dump(mode="json"), "packet": packet.model_dump(mode="json")},
    )
    assert finding_response.status_code == 200
    finding = SpecialistFinding.model_validate_json(dumps(finding_response.json()))

    draft_response = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/reports:draft",
        headers=_headers(),
        json={
            "query": query.model_dump(mode="json"),
            "packet": packet.model_dump(mode="json"),
            "finding": finding.model_dump(mode="json"),
            "title": "Unlock note",
        },
    )
    assert draft_response.status_code == 200
    draft = ReportDraft.model_validate_json(dumps(draft_response.json()))

    review_response = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/reports/{draft.report_id}/review",
        headers=_headers(),
        json={
            "query": query.model_dump(mode="json"),
            "report": draft.model_dump(mode="json"),
            "action": "approve",
            "rationale": "Citations resolve.",
        },
    )
    assert review_response.status_code == 200
    assert review_response.json()["action"] == "approve"


def test_query_bearing_research_routes_reject_cross_tenant_context() -> None:
    service = FakeResearchService()
    client = TestClient(create_app(research_service=service))
    query = ResearchQuery(
        context=_context().model_copy(update={"tenant_id": UUID(int=999)}),
        query_id=QUERY_ID,
        text="Bitcoin unlock schedule",
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    packet = _packet()
    finding = service.run_document_specialist(query=query, packet=packet)
    report = service.draft_report(
        query=query,
        packet=packet,
        finding=finding,
        title="Unlock note",
    )
    cases = (
        (
            f"/v1/workspaces/{WORKSPACE_ID}/research:retrieve",
            query.model_dump(mode="json"),
        ),
        (
            f"/v1/workspaces/{WORKSPACE_ID}/research/specialist:document",
            {
                "query": query.model_dump(mode="json"),
                "packet": packet.model_dump(mode="json"),
            },
        ),
        (
            f"/v1/workspaces/{WORKSPACE_ID}/research/reports:draft",
            {
                "query": query.model_dump(mode="json"),
                "packet": packet.model_dump(mode="json"),
                "finding": finding.model_dump(mode="json"),
                "title": "Unlock note",
            },
        ),
        (
            f"/v1/workspaces/{WORKSPACE_ID}/research/reports/{report.report_id}/review",
            {
                "query": query.model_dump(mode="json"),
                "report": report.model_dump(mode="json"),
                "action": "approve",
                "rationale": "Citations resolve.",
            },
        ),
    )

    for path, body in cases:
        response = client.post(path, headers=_headers(), json=body)
        assert response.status_code == 422, path
        assert response.json() == {"detail": "Workspace identity is invalid."}, path


def test_research_retrieve_can_abstain() -> None:
    client = TestClient(create_app(research_service=FakeResearchService()))
    query = ResearchQuery(
        context=_context(),
        query_id=QUERY_ID,
        text="missing evidence",
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    response = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research:retrieve",
        headers=_headers(),
        json=query.model_dump(mode="json"),
    )
    assert response.status_code == 200
    assert response.json()["outcome"] == "abstain"


def test_research_workflow_start_and_resume_routes() -> None:
    client = TestClient(create_app(research_service=FakeResearchService()))
    query = ResearchQuery(
        context=_context(),
        query_id=QUERY_ID,
        text="Bitcoin unlock schedule",
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    started = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows:start",
        headers=_headers(),
        json={"query": query.model_dump(mode="json"), "title": "Unlock note"},
    )
    assert started.status_code == 200
    body = started.json()
    assert body["interrupted"] is True
    assert body["checkpoint"]["step"] == "awaiting_human"
    workflow_id = body["checkpoint"]["workflow_id"]

    listed = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows",
        headers=_headers(),
    )
    assert listed.status_code == 200

    resumed = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows/{workflow_id}:resume",
        headers=_headers(),
        json={
            "action": "approve",
            "rationale": "Citations resolve.",
            "decision_id": str(DECISION_ID),
        },
    )
    assert resumed.status_code == 200
    assert resumed.json()["checkpoint"]["step"] == "completed"
    assert resumed.json()["interrupted"] is False


def test_research_workflow_repair_routes_are_typed_and_server_authoritative() -> None:
    service = FakeResearchService()
    client = TestClient(create_app(research_service=service))
    workflow_id = workflow_id_for_query(query_id=QUERY_ID)
    started = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows/{workflow_id}/repairs:start",
        headers=_headers(),
        json={
            "failure_kind": "overstrong_wording",
            "affected_section_ids": ["findings"],
            "deterministic_failure_codes": ["unsupported_claim"],
        },
    )
    assert started.status_code == 200, started.text
    task_id = started.json()["task"]["task_id"]
    original = service.repair_original
    candidate = ReportDraft.model_validate(
        original.model_copy(
            update={
                "report_id": report_draft_id(
                    run_id=original.run_id,
                    title=original.title,
                    version=2,
                    assertions=original.assertions,
                    citations=original.citations,
                ),
                "sections": (
                    original.sections[0].model_copy(update={"title": "Repaired findings"}),
                ),
                "version": 2,
            }
        )
    )
    submitted = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows/{workflow_id}/repairs/{task_id}:submit",
        headers=_headers(),
        json={"candidate": candidate.model_dump(mode="json")},
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["revalidation"]["next_action"] == "review_repaired_report"

    malformed = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows/{workflow_id}/repairs:start",
        headers=_headers(),
        json={"failure_kind": "overstrong_wording"},
    )
    assert malformed.status_code == 422


def test_research_workflow_scoped_repair_edit_route_derives_candidate_server_side() -> None:
    service = FakeResearchService()
    client = TestClient(create_app(research_service=service))
    workflow_id = workflow_id_for_query(query_id=QUERY_ID)
    started = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows/{workflow_id}/repairs:start",
        headers=_headers(),
        json={
            "failure_kind": "overstrong_wording",
            "affected_section_ids": ["findings"],
            "deterministic_failure_codes": ["unsupported_claim"],
        },
    )
    assert started.status_code == 200, started.text
    task_id = started.json()["task"]["task_id"]
    original_section = service.repair_original.sections[0]

    submitted = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows/{workflow_id}/repairs/"
        f"{task_id}:submit-edits",
        headers=_headers(),
        json={
            "edits": [
                {
                    "schema_version": "1.0.0",
                    "section_id": "findings",
                    "title": "Qualified findings",
                    "prose": original_section.prose,
                }
            ]
        },
    )

    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["assessment"]["candidate_report_id"] != (
        service.repair_original.report_id
    )
    assert submitted.json()["revalidation"]["next_action"] == "review_repaired_report"

    malformed = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows/{workflow_id}/repairs/"
        f"{task_id}:submit-edits",
        headers=_headers(),
        json={"edits": [], "candidate": service.repair_original.model_dump(mode="json")},
    )
    assert malformed.status_code == 422

    regenerated = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows/{workflow_id}/repairs/"
        f"{task_id}:regenerate",
        headers=_headers(),
        json={"expanded_run_id": "retrievalrun:" + ("f" * 64)},
    )
    assert regenerated.status_code == 200, regenerated.text
    assert regenerated.json()["revalidation"]["next_action"] == "review_repaired_report"


def test_research_workflow_repair_retrieval_expansion_route_is_typed() -> None:
    service = FakeResearchService()
    client = TestClient(create_app(research_service=service))
    workflow_id = workflow_id_for_query(query_id=QUERY_ID)
    started = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows/{workflow_id}/repairs:start",
        headers=_headers(),
        json={
            "failure_kind": "missing_citation",
            "affected_section_ids": ["findings"],
            "deterministic_failure_codes": ["missing_citation"],
        },
    )
    assert started.status_code == 200, started.text
    task_id = started.json()["task"]["task_id"]
    expanded_query = ResearchQuery(
        context=_context(),
        query_id=UUID("00000000-0000-4000-8000-0000000000ab"),
        text="Find exact primary support for the Bitcoin unlock schedule",
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        query_family=QueryFamily.EXACT_LOOKUP,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )

    expanded = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows/{workflow_id}/repairs/{task_id}/retrieval:expand",
        headers=_headers(),
        json={"query": expanded_query.model_dump(mode="json")},
    )

    assert expanded.status_code == 200, expanded.text
    assert expanded.json()["expansion"]["task_id"] == task_id
    assert expanded.json()["expansion"]["strategy"] == "exact_citation_search"


def test_research_workflow_start_rejects_cross_tenant_query_context() -> None:
    client = TestClient(create_app(research_service=FakeResearchService()))
    query = ResearchQuery(
        context=_context().model_copy(update={"tenant_id": UUID(int=999)}),
        query_id=QUERY_ID,
        text="Bitcoin unlock schedule",
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )

    response = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows:start",
        headers=_headers(),
        json={"query": query.model_dump(mode="json"), "title": "Unlock note"},
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "Workspace identity is invalid."}


def test_research_workflow_get_returns_typed_detail_and_missing_is_404() -> None:
    client = TestClient(create_app(research_service=FakeResearchService()))
    workflow_id = workflow_id_for_query(query_id=QUERY_ID)

    response = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows/{workflow_id}",
        headers=_headers(),
    )

    assert response.status_code == 200
    assert response.json()["workflow"]["checkpoint"]["step"] == "planned"
    assert response.json()["workflow"]["title"] == "Unlock note"
    assert response.json()["workflow"]["citations"] == []
    assert response.json()["workflow"]["issues"] == []

    missing = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows/{UUID(int=0)}",
        headers=_headers(),
    )
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Workflow was not found."}


def test_research_workflow_resume_rejects_invalid_intent_and_maps_conflict() -> None:
    workflow_id = workflow_id_for_query(query_id=QUERY_ID)
    client = TestClient(create_app(research_service=FakeResearchService()))

    blank = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows/{workflow_id}:resume",
        headers=_headers(),
        json={
            "action": "approve",
            "rationale": "   ",
            "decision_id": str(DECISION_ID),
        },
    )
    assert blank.status_code == 422

    unknown = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows/{workflow_id}:resume",
        headers=_headers(),
        json={"unexpected": True},
    )
    assert unknown.status_code == 422

    class ConflictResearchService(FakeResearchService):
        def resume_workflow(
            self,
            *,
            context: ArtifactCommandContext,
            workflow_id: UUID,
            action: ReviewAction | None = None,
            rationale: str | None = None,
            decision_id: UUID | None = None,
        ) -> dict[str, object]:
            del context, workflow_id, action, rationale, decision_id
            raise ReviewDecisionConflictError("conflicting immutable decision")

    conflict_client = TestClient(create_app(research_service=ConflictResearchService()))
    conflict = conflict_client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows/{workflow_id}:resume",
        headers=_headers(),
        json={
            "action": "reject",
            "rationale": "Material citation issue.",
            "decision_id": str(DECISION_ID),
        },
    )
    assert conflict.status_code == 409
    assert conflict.json() == {"detail": "The report already has a different review decision."}


def test_safe_mode_allows_retrieval_but_blocks_workflow_mutation_and_keeps_listing_readable(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("RSI_ATLAS_DATA_ROOT", str(tmp_path / "runtime"))
    client = TestClient(
        create_app(
            status_factory=lambda: (_ for _ in ()).throw(RuntimeError("unused")),
            research_service=FakeResearchService(),
        )
    )
    query = ResearchQuery(
        context=_context(),
        query_id=QUERY_ID,
        text="Bitcoin unlock schedule",
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    assert (
        client.post("/v1/recovery/safe-mode:enter", json={"reason": "operator"}).status_code == 200
    )

    retrieval = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research:retrieve",
        headers=_headers(),
        json=query.model_dump(mode="json"),
    )
    assert retrieval.status_code == 200
    assert retrieval.json()["outcome"] == "packet"

    started = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows:start",
        headers=_headers(),
        json={"query": query.model_dump(mode="json"), "title": "Unlock note"},
    )
    assert started.status_code == 423
    assert started.json() == {"detail": "Safe Mode blocks workflow_resumption."}

    workflow_id = workflow_id_for_query(query_id=query.query_id)
    resumed = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows/{workflow_id}:resume",
        headers=_headers(),
        json={"query": query.model_dump(mode="json"), "title": "Unlock note"},
    )
    assert resumed.status_code == 423
    assert resumed.json() == {"detail": "Safe Mode blocks workflow_resumption."}

    listed = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows",
        headers=_headers(),
    )
    assert listed.status_code == 200
    assert listed.json() == {"workflows": []}


def test_research_facade_allows_degraded_retrieval_but_guards_workflow_calls(
    tmp_path: Path,
) -> None:
    controller = SafeModeController(SafeModeStore(tmp_path / "runtime"))
    services = ResearchServices(
        orchestrator=FakeResearchService(),  # type: ignore[arg-type]
        database=object(),  # type: ignore[arg-type]
        workflow_repository=object(),  # type: ignore[arg-type]
        research_repository=object(),  # type: ignore[arg-type]
        safe_mode=controller,
    )
    research = ResearchFacade(services)
    query = ResearchQuery(
        context=_context(),
        query_id=QUERY_ID,
        text="Bitcoin unlock schedule",
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    controller.enter(reason="operator", entered_at=NOW)

    assert isinstance(research.retrieve(query=query), EvidencePacket)
    with pytest.raises(SafeModeBlocked, match="workflow_resumption"):
        research.start_workflow(query=query, title="Unlock note")


def test_research_facade_rejects_workflow_start_for_ineligible_evidence(
    tmp_path: Path,
) -> None:
    class EmptyProcessingRepository:
        def list_active_research_evidence(
            self, *, context: ArtifactCommandContext
        ) -> list[dict[str, object]]:
            del context
            return []

    controller = SafeModeController(SafeModeStore(tmp_path / "runtime"))
    services = ResearchServices(
        orchestrator=FakeResearchService(),  # type: ignore[arg-type]
        database=object(),  # type: ignore[arg-type]
        workflow_repository=object(),  # type: ignore[arg-type]
        research_repository=object(),  # type: ignore[arg-type]
        safe_mode=controller,
        processing_repository=EmptyProcessingRepository(),  # type: ignore[arg-type]
    )
    research = ResearchFacade(services)
    query = ResearchQuery(
        context=_context(),
        query_id=QUERY_ID,
        text="Bitcoin unlock schedule",
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )

    with pytest.raises(LookupError, match="research_evidence_not_eligible"):
        research.start_workflow(query=query, title="Unlock note")


def test_research_facade_resumes_from_persisted_inputs_and_exact_decision_intent(
    tmp_path: Path,
) -> None:
    query = ResearchQuery(
        context=_context(),
        query_id=QUERY_ID,
        text="Bitcoin unlock schedule",
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    packet = _packet()
    orchestrator = FakeResearchService()
    finding = orchestrator.run_document_specialist(query=query, packet=packet)
    report = orchestrator.draft_report(
        query=query,
        packet=packet,
        finding=finding,
        title="Unlock note",
    )
    workflow_id = workflow_id_for_query(query_id=query.query_id)
    checkpoint = WorkflowCheckpoint(
        workflow_id=workflow_id,
        query_id=query.query_id,
        step=WorkflowStep.AWAITING_HUMAN,
        run_id=packet.run_id,
        packet_id=packet.packet_id,
        finding_task_id=finding.task_id,
        report_id=report.report_id,
        updated_at=NOW,
    )
    attempt = WorkflowAttempt(
        checkpoint=checkpoint,
        title="Unlock note",
        query=query,
        packet=packet,
        finding=finding,
        report=report,
    )

    class FakeWorkflow:
        decision: ReviewDecision | None = None
        current_checkpoint = checkpoint

        def get(self, requested_workflow_id: UUID) -> WorkflowAttempt | None:
            assert requested_workflow_id == workflow_id
            return attempt.model_copy(update={"checkpoint": self.current_checkpoint})

        def resume(
            self,
            *,
            query: ResearchQuery,
            title: str,
            workflow_id: UUID | None = None,
            human_decision: ReviewDecision | None = None,
            now: datetime | None = None,
        ) -> WorkflowCheckpoint:
            assert query == attempt.query
            assert title == attempt.title
            assert workflow_id == attempt.checkpoint.workflow_id
            assert now == NOW
            self.decision = human_decision
            self.current_checkpoint = checkpoint.model_copy(
                update={"step": WorkflowStep.COMPLETED, "updated_at": NOW}
            )
            return self.current_checkpoint

    workflow = FakeWorkflow()

    class FakeProcessingRepository:
        include_chunk = True

        def list_active_research_evidence(
            self, *, context: ArtifactCommandContext
        ) -> list[dict[str, object]]:
            del context
            return []

        def get_chunk_set_manifest(
            self, *, context: ArtifactCommandContext, chunk_set_id: str
        ) -> dict[str, object] | None:
            del context, chunk_set_id
            if not self.include_chunk:
                return {"chunk_set": {"chunks": []}}
            return {"chunk_set": {"chunks": [{"chunk_id": CHUNK_ID, "page_numbers": [1]}]}}

    class FakeWorkflowRepository:
        def get_attempt(
            self, *, context: ArtifactCommandContext, workflow_id: UUID
        ) -> dict[str, object] | None:
            del context, workflow_id
            return {
                "checkpoint": checkpoint.model_dump(mode="json"),
                "title": attempt.title,
                "query_payload": query.model_dump(mode="json"),
                "packet_payload": packet.model_dump(mode="json"),
                "finding_payload": finding.model_dump(mode="json"),
                "report_payload": report.model_dump(mode="json"),
            }

    class FakeResearchRepository:
        def get_run(
            self, *, context: ArtifactCommandContext, run_id: str
        ) -> dict[str, object] | None:
            del context, run_id
            return packet.model_dump(mode="json")

        def list_reviews(
            self, *, context: ArtifactCommandContext, report_id: str
        ) -> list[dict[str, object]]:
            del context, report_id
            return []

        def get_review(
            self, *, context: ArtifactCommandContext, report_id: str
        ) -> ReviewDecision | None:
            del context
            assert report_id == report.report_id
            return workflow.decision

        def list_report_versions(
            self, *, context: ArtifactCommandContext, run_id: str
        ) -> tuple[ReportDraft, ...]:
            del context
            assert run_id == report.run_id
            return (report,)

        def list_repair_tasks_for_run(
            self, *, context: ArtifactCommandContext, run_id: str
        ) -> tuple[object, ...]:
            del context
            assert run_id == report.run_id
            return ()

        def get_repair_assessment_for_task(self, **kwargs: object) -> None:
            raise AssertionError(kwargs)

        def get_repair_revalidation_for_task(self, **kwargs: object) -> None:
            raise AssertionError(kwargs)

    controller = SafeModeController(SafeModeStore(tmp_path / "runtime"))

    class FakeServices:
        safe_mode = controller
        processing_repository = FakeProcessingRepository()
        workflow_repository = FakeWorkflowRepository()
        research_repository = FakeResearchRepository()

        def workflow_for(self, context: ArtifactCommandContext) -> FakeWorkflow:
            assert context == _context()
            return workflow

    facade = ResearchFacade(FakeServices())  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="review intent is incomplete"):
        facade.resume_workflow(
            context=_context(),
            workflow_id=workflow_id,
            action=ReviewAction.APPROVE,
            rationale="   ",
            decision_id=DECISION_ID,
            now=NOW,
        )

    FakeServices.processing_repository.include_chunk = False
    with pytest.raises(ValueError, match="citations do not resolve"):
        facade.resume_workflow(
            context=_context(),
            workflow_id=workflow_id,
            action=ReviewAction.APPROVE,
            rationale="Evidence and citation verified.",
            decision_id=DECISION_ID,
            now=NOW,
        )
    FakeServices.processing_repository.include_chunk = True

    response = facade.resume_workflow(
        context=_context(),
        workflow_id=workflow_id,
        action=ReviewAction.APPROVE,
        rationale="  Evidence and citation verified.  ",
        decision_id=DECISION_ID,
        now=NOW,
    )

    assert response["checkpoint"]["step"] == "completed"
    assert workflow.decision is not None
    assert workflow.decision.decision_id == DECISION_ID
    assert workflow.decision.report_id == report.report_id
    assert workflow.decision.rationale == "Evidence and citation verified."

    repeated = facade.resume_workflow(
        context=_context(),
        workflow_id=workflow_id,
        action=ReviewAction.APPROVE,
        rationale="Evidence and citation verified.",
        decision_id=DECISION_ID,
        now=NOW,
    )
    assert repeated["checkpoint"]["step"] == "completed"

    resumed_with_stored_decision = facade.resume_workflow(
        context=_context(),
        workflow_id=workflow_id,
        now=NOW,
    )
    assert resumed_with_stored_decision["checkpoint"]["step"] == "completed"

    with pytest.raises(ReviewDecisionConflictError):
        facade.resume_workflow(
            context=_context(),
            workflow_id=workflow_id,
            action=ReviewAction.REJECT,
            rationale="Material citation issue.",
            decision_id=UUID("00000000-0000-4000-8000-0000000000ef"),
            now=NOW,
        )

    workflow.current_checkpoint = checkpoint
    workflow.decision = None
    FakeServices.processing_repository.include_chunk = False
    rejected = facade.resume_workflow(
        context=_context(),
        workflow_id=workflow_id,
        action=ReviewAction.REJECT,
        rationale="Citation lineage requires correction.",
        decision_id=UUID("00000000-0000-4000-8000-0000000000ef"),
        now=NOW,
    )
    assert rejected["checkpoint"]["step"] == "completed"
    assert workflow.decision is not None
    assert workflow.decision.action is ReviewAction.REJECT


def test_research_facade_resolves_repeated_repair_failure_without_approval(
    tmp_path: Path,
) -> None:
    query = ResearchQuery(
        context=_context(),
        query_id=QUERY_ID,
        text="Bitcoin unlock schedule",
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    packet = _packet()
    orchestrator = FakeResearchService()
    finding = orchestrator.run_document_specialist(query=query, packet=packet)
    report = orchestrator.draft_report(
        query=query,
        packet=packet,
        finding=finding,
        title="Unlock note",
    )
    workflow_id = workflow_id_for_query(query_id=query.query_id)
    repair_checkpoint = WorkflowCheckpoint(
        workflow_id=workflow_id,
        query_id=query.query_id,
        step=WorkflowStep.REPAIR_REVIEW_REQUIRED,
        run_id=report.run_id,
        report_id=report.report_id,
        repair_task_id="report-repair:" + ("a" * 64),
        repair_revalidation_id="report-repair-revalidation:" + ("b" * 64),
        updated_at=NOW,
    )
    attempt = WorkflowAttempt(
        checkpoint=repair_checkpoint,
        title="Unlock note",
        query=query,
        packet=packet,
        finding=finding,
        report=report,
    )

    class FakeWorkflow:
        current = attempt
        decision: ReviewDecision | None = None

        def get(self, requested_workflow_id: UUID) -> WorkflowAttempt | None:
            assert requested_workflow_id == workflow_id
            return self.current

        def resume(
            self,
            *,
            query: ResearchQuery,
            title: str,
            workflow_id: UUID | None = None,
            human_decision: ReviewDecision | None = None,
            now: datetime | None = None,
        ) -> WorkflowCheckpoint:
            assert title == "Unlock note"
            assert workflow_id == self.current.checkpoint.workflow_id
            assert now == NOW
            assert human_decision is not None
            self.decision = human_decision
            checkpoint = self.current.checkpoint.model_copy(update={"step": WorkflowStep.ABORTED})
            self.current = self.current.model_copy(update={"checkpoint": checkpoint})
            return checkpoint

    workflow = FakeWorkflow()

    class FakeResearchRepository:
        def get_review(
            self, *, context: ArtifactCommandContext, report_id: str
        ) -> ReviewDecision | None:
            assert context == _context()
            assert report_id == report.report_id
            return workflow.decision

    controller = SafeModeController(SafeModeStore(tmp_path / "runtime"))

    class FakeServices:
        safe_mode = controller
        processing_repository = None
        workflow_repository = object()
        research_repository = FakeResearchRepository()

        def workflow_for(self, context: ArtifactCommandContext) -> FakeWorkflow:
            assert context == _context()
            return workflow

    facade = ResearchFacade(FakeServices())  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="approval is unavailable"):
        facade.resume_workflow(
            context=_context(),
            workflow_id=workflow_id,
            action=ReviewAction.APPROVE,
            rationale="Must not approve a deterministically failed candidate.",
            decision_id=DECISION_ID,
            now=NOW,
        )

    response = facade.resume_workflow(
        context=_context(),
        workflow_id=workflow_id,
        action=ReviewAction.MARK_UNRESOLVED,
        rationale="Second repair still fails citation validation.",
        decision_id=DECISION_ID,
        now=NOW,
    )
    assert response["checkpoint"]["step"] == "aborted"
    assert workflow.decision is not None
    assert workflow.decision.report_id == report.report_id
    assert workflow.decision.action is ReviewAction.MARK_UNRESOLVED

    repeated = facade.resume_workflow(
        context=_context(),
        workflow_id=workflow_id,
        action=ReviewAction.MARK_UNRESOLVED,
        rationale="Second repair still fails citation validation.",
        decision_id=DECISION_ID,
        now=NOW,
    )
    assert repeated["checkpoint"]["step"] == "aborted"


def test_research_facade_binds_second_failed_candidate_to_repair_review(
    tmp_path: Path,
) -> None:
    query = ResearchQuery(
        context=_context(),
        query_id=QUERY_ID,
        text="Bitcoin unlock schedule",
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    packet = _packet()
    orchestrator = FakeResearchService()
    finding = orchestrator.run_document_specialist(query=query, packet=packet)
    original = orchestrator.draft_report(
        query=query,
        packet=packet,
        finding=finding,
        title="Unlock note",
    )
    candidate = ReportDraft.model_validate(
        original.model_copy(
            update={
                "report_id": report_draft_id(
                    run_id=original.run_id,
                    title=original.title,
                    version=2,
                    assertions=original.assertions,
                    citations=original.citations,
                ),
                "sections": (original.sections[0].model_copy(update={"title": "Failed repair"}),),
                "version": 2,
            }
        )
    )
    workflow_id = workflow_id_for_query(query_id=query.query_id)
    attempt = WorkflowAttempt(
        checkpoint=WorkflowCheckpoint(
            workflow_id=workflow_id,
            query_id=query.query_id,
            step=WorkflowStep.AWAITING_HUMAN,
            run_id=original.run_id,
            report_id=original.report_id,
            updated_at=NOW,
        ),
        title="Unlock note",
        query=query,
        packet=packet,
        finding=finding,
        report=original,
    )
    task_id = "report-repair:" + ("a" * 64)
    revalidation_id = "report-repair-revalidation:" + ("b" * 64)
    task = SimpleNamespace(task_id=task_id, original_report_id=original.report_id)
    revalidation = SimpleNamespace(
        task_id=task_id,
        revalidation_id=revalidation_id,
        candidate_report_id=candidate.report_id,
        next_action=ReportRepairNextAction.REVIEW_REPEATED_FAILURE,
    )
    result = SimpleNamespace(task=task, assessment=object(), revalidation=revalidation)

    class FakeWorkflow:
        def get(self, requested_workflow_id: UUID) -> WorkflowAttempt | None:
            assert requested_workflow_id == workflow_id
            return attempt

    class FakeRepairCoordinator:
        def submit_candidate(self, **kwargs: object) -> object:
            assert kwargs["task_id"] == task_id
            assert kwargs["candidate"] == candidate
            return result

    class FakeResearchRepository:
        def get_repair_task(self, **kwargs: object) -> object:
            assert kwargs["task_id"] == task_id
            return task

        def get_report(self, **kwargs: object) -> dict[str, object]:
            assert kwargs["report_id"] == original.report_id
            return original.model_dump(mode="json")

        def list_repair_retrieval_expansions_for_task(self, **kwargs: object) -> tuple[object, ...]:
            assert kwargs["task_id"] == task_id
            return ()

    class FakeWorkflowRepository:
        saved: dict[str, object] | None = None

        def save_attempt(self, **kwargs: object) -> None:
            self.saved = kwargs

    workflow_repo = FakeWorkflowRepository()
    controller = SafeModeController(SafeModeStore(tmp_path / "runtime"))

    class FakeServices:
        safe_mode = controller
        processing_repository = None
        research_repository = FakeResearchRepository()
        workflow_repository = workflow_repo

        def workflow_for(self, context: ArtifactCommandContext) -> FakeWorkflow:
            assert context == _context()
            return FakeWorkflow()

        def repair_coordinator(self) -> FakeRepairCoordinator:
            return FakeRepairCoordinator()

    facade = ResearchFacade(FakeServices())  # type: ignore[arg-type]

    returned = facade.submit_workflow_repair_candidate(
        context=_context(),
        workflow_id=workflow_id,
        task_id=task_id,
        candidate=candidate,
        now=NOW,
    )

    assert returned is result
    assert workflow_repo.saved is not None
    assert workflow_repo.saved["step"] == "repair_review_required"
    assert workflow_repo.saved["report_id"] == candidate.report_id
    checkpoint = workflow_repo.saved["checkpoint"]
    assert isinstance(checkpoint, dict)
    assert checkpoint["repair_task_id"] == task_id
    assert checkpoint["repair_revalidation_id"] == revalidation_id
    assert workflow_repo.saved["numerical_validation_id"] is None
    assert workflow_repo.saved["citation_validation_id"] is None
    assert workflow_repo.saved["lineage_validation_id"] is None

    revalidation.candidate_report_id = original.report_id
    workflow_repo.saved = None
    with pytest.raises(RuntimeError, match="repair candidate binding mismatch"):
        facade.submit_workflow_repair_candidate(
            context=_context(),
            workflow_id=workflow_id,
            task_id=task_id,
            candidate=candidate,
            now=NOW,
        )
    assert workflow_repo.saved is None


def test_lazy_embedder_initializes_once_under_concurrent_first_use(tmp_path: Path) -> None:
    controller = SafeModeController(SafeModeStore(tmp_path / "runtime"))
    resolver_entered = Event()
    release_resolver = Event()
    resolver_calls = 0

    class FakeEmbedder:
        def embed_text(self, text: str) -> tuple[float, ...]:
            del text
            return (1.0,)

    def resolve() -> FakeEmbedder:
        nonlocal resolver_calls
        resolver_calls += 1
        resolver_entered.set()
        assert release_resolver.wait(timeout=2)
        return FakeEmbedder()

    embedder = research_module._LazySafeModeEmbedder(  # type: ignore[attr-defined]
        safe_mode=controller,
        resolver=resolve,
    )
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(embedder.embed_text, "btc") for _ in range(8)]
        assert resolver_entered.wait(timeout=2)
        release_resolver.set()
        assert [future.result(timeout=2) for future in futures] == [(1.0,)] * 8

    assert resolver_calls == 1


def test_lazy_embedder_translates_expected_model_unavailability_for_degraded_retrieval(
    tmp_path: Path,
) -> None:
    controller = SafeModeController(SafeModeStore(tmp_path / "runtime"))
    controller.enter(reason="recovery validation", entered_at=NOW)

    def resolver():
        raise AssertionError("safe mode must block model resolution")

    embedder = research_module._LazySafeModeEmbedder(  # type: ignore[attr-defined]
        safe_mode=controller,
        resolver=resolver,
    )

    with pytest.raises(DenseQueryUnavailable, match="dense_query_embedding_unavailable"):
        embedder.embed_text("btc")


def test_lazy_embedder_does_not_hide_invalid_model_output(tmp_path: Path) -> None:
    controller = SafeModeController(SafeModeStore(tmp_path / "runtime"))

    class BrokenEmbedder:
        def embed_text(self, text: str) -> tuple[float, ...]:
            del text
            raise EmbeddingError("onnx output dimension mismatch")

    embedder = research_module._LazySafeModeEmbedder(  # type: ignore[attr-defined]
        safe_mode=controller,
        resolver=BrokenEmbedder,
    )

    with pytest.raises(EmbeddingError, match="onnx output dimension mismatch"):
        embedder.embed_text("btc")
