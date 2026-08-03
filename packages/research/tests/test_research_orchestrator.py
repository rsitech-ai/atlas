"""Research orchestration persistence-boundary tests."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from rsi_atlas_contracts import (
    ArtifactCommandContext,
    CoverageCell,
    CoverageStatus,
    DataCutoffManifest,
    QueryFamily,
    ResearchQuery,
    RetrievalAbstention,
    RetrievalDataPlane,
    RetrievalExecutionSnapshot,
    RetrievalOutcome,
    RetrievalPlan,
    RetrievalReplayRecord,
    RetrievalStep,
    data_cutoff_manifest_hash,
    research_query_hash,
    retrieval_plan_hash,
    retrieval_run_id,
    retrieval_snapshot_hash,
)
from rsi_atlas_research import ResearchOrchestrator

NOW = datetime(2026, 8, 3, tzinfo=UTC)
PUBLICATION_ID = "publication:" + ("a" * 64)
INDEX_VERSION_ID = UUID("00000000-0000-4000-8000-000000000001")


def _query() -> ResearchQuery:
    return ResearchQuery(
        context=ArtifactCommandContext(
            tenant_id=uuid4(),
            workspace_id=uuid4(),
            actor_id=uuid4(),
            trace_id=uuid4(),
        ),
        query_id=uuid4(),
        text="Bitcoin unlock schedule",
        document_version_ids=("canonical:" + ("b" * 64),),
        chunk_set_ids=("chunkset:" + ("c" * 64),),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )


class _Retrieval:
    def build_default_plan(self, *, query: ResearchQuery) -> RetrievalPlan:
        steps = (
            RetrievalStep(
                step_id="lexical_documents",
                data_plane=RetrievalDataPlane.LEXICAL,
                retriever="postgres_lexical_v1",
                query_text=query.text,
                top_k=40,
                expected_evidence="source passages",
            ),
        )
        return RetrievalPlan(
            plan_id=uuid4(),
            query_id=query.query_id,
            query_family=query.query_family,
            steps=steps,
            plan_hash=retrieval_plan_hash(
                query_id=query.query_id,
                query_family=query.query_family,
                steps=steps,
            ),
        )

    def retrieve(
        self,
        *,
        query: ResearchQuery,
        plan: RetrievalPlan,
        now: datetime | None = None,
    ) -> RetrievalAbstention:
        recorded_at = now or NOW
        cutoff_hash = data_cutoff_manifest_hash(
            effective_as_of=query.as_of,
            document_cutoff=query.as_of,
            publication_ids=(PUBLICATION_ID,),
            index_version_ids=(INDEX_VERSION_ID,),
            staleness_findings=(),
        )
        cutoff = DataCutoffManifest(
            effective_as_of=query.as_of,
            document_cutoff=query.as_of,
            publication_ids=(PUBLICATION_ID,),
            index_version_ids=(INDEX_VERSION_ID,),
            staleness_findings=(),
            manifest_hash=cutoff_hash,
        )
        return RetrievalAbstention(
            run_id=retrieval_run_id(
                query_id=query.query_id,
                plan_hash=plan.plan_hash,
                cutoff_hash=cutoff_hash,
            ),
            query_id=query.query_id,
            plan_hash=plan.plan_hash,
            cutoff=cutoff,
            coverage=(
                CoverageCell(
                    requirement_id="primary_document_evidence",
                    status=CoverageStatus.MISSING,
                    detail="no matching evidence",
                ),
            ),
            reason="insufficient evidence for material question",
            recorded_at=recorded_at,
        )

    def retrieve_snapshot(
        self,
        *,
        query: ResearchQuery,
        plan: RetrievalPlan,
        now: datetime | None = None,
    ) -> RetrievalExecutionSnapshot:
        result = self.retrieve(query=query, plan=plan, now=now)
        replay = RetrievalReplayRecord(
            run_id=result.run_id,
            query_hash=research_query_hash(query),
            plan_hash=plan.plan_hash,
            cutoff_hash=result.cutoff.manifest_hash,
            fusion_configuration_hash="1" * 64,
            rerank_configuration_hash="2" * 64,
            context_policy_hash="3" * 64,
            component_versions=("fusion:test_v1",),
            packet_id=None,
            outcome=RetrievalOutcome.ABSTAIN,
            code_version="test-v1",
        )
        snapshot_hash = retrieval_snapshot_hash(
            query=query,
            plan=plan,
            replay=replay,
            candidate_batches=(),
            unavailable_planes=(),
            result=result,
        )
        return RetrievalExecutionSnapshot(
            query=query,
            plan=plan,
            replay=replay,
            candidate_batches=(),
            unavailable_planes=(),
            result=result,
            snapshot_hash=snapshot_hash,
        )


class _Store:
    def __init__(self) -> None:
        self.saved_runs: list[RetrievalExecutionSnapshot] = []

    def save_run(self, *, context: object, snapshot: RetrievalExecutionSnapshot) -> None:
        del context
        self.saved_runs.append(snapshot)


def test_retrieve_can_remain_read_only_when_persistence_is_disabled() -> None:
    store = _Store()
    orchestrator = ResearchOrchestrator(  # type: ignore[arg-type]
        retrieval=_Retrieval(),
        store=store,
    )

    result = orchestrator.retrieve(query=_query(), persist=False)

    assert isinstance(result, RetrievalAbstention)
    assert store.saved_runs == []


def test_retrieve_persists_the_complete_frozen_snapshot() -> None:
    store = _Store()
    query = _query()
    orchestrator = ResearchOrchestrator(  # type: ignore[arg-type]
        retrieval=_Retrieval(),
        store=store,
    )

    result = orchestrator.retrieve(query=query)

    assert len(store.saved_runs) == 1
    snapshot = store.saved_runs[0]
    assert snapshot.result == result
    assert snapshot.query == query
    assert snapshot.replay.query_hash == research_query_hash(query)
