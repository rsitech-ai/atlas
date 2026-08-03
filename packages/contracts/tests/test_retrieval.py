"""Strict Phase 3 retrieval contract tests."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
import rsi_atlas_contracts as contracts
from pydantic import ValidationError
from rsi_atlas_contracts import (
    ArtifactCommandContext,
    ComponentRank,
    CoverageCell,
    CoverageStatus,
    DataCutoffManifest,
    EvidenceCandidate,
    EvidenceItemKind,
    EvidencePacket,
    FusedEvidenceItem,
    QueryFamily,
    ResearchQuery,
    RetrievalAbstention,
    RetrievalDataPlane,
    RetrievalItemDifference,
    RetrievalOutcome,
    RetrievalPlan,
    RetrievalReplayComparison,
    RetrievalReplayRecord,
    RetrievalStep,
    data_cutoff_manifest_hash,
    evidence_candidate_id,
    evidence_packet_id,
    retrieval_comparison_hash,
    retrieval_plan_hash,
    retrieval_run_id,
)

TENANT_ID = UUID("00000000-0000-4000-8000-000000000001")
WORKSPACE_ID = UUID("00000000-0000-4000-8000-000000000002")
ACTOR_ID = UUID("00000000-0000-4000-8000-000000000003")
TRACE_ID = UUID("00000000-0000-4000-8000-000000000004")
QUERY_ID = UUID("00000000-0000-4000-8000-0000000000aa")
PLAN_ID = UUID("00000000-0000-4000-8000-0000000000bb")
INDEX_VERSION_ID = UUID("00000000-0000-4000-8000-0000000000cc")
DOCUMENT_VERSION = "canonical:" + ("a" * 64)
CHUNK_SET_ID = "chunkset:" + ("b" * 64)
CHUNK_ID = "chunk:" + ("c" * 64)
PUBLICATION_ID = "publication:" + ("d" * 64)
EXCERPT_HASH = "e" * 64
NOW = datetime(2026, 7, 19, 12, 0, tzinfo=UTC)


def _context() -> ArtifactCommandContext:
    return ArtifactCommandContext(
        tenant_id=TENANT_ID,
        workspace_id=WORKSPACE_ID,
        actor_id=ACTOR_ID,
        trace_id=TRACE_ID,
    )


def _cutoff() -> DataCutoffManifest:
    publication_ids = (PUBLICATION_ID,)
    index_version_ids = (INDEX_VERSION_ID,)
    return DataCutoffManifest(
        effective_as_of=NOW,
        document_cutoff=NOW,
        publication_ids=publication_ids,
        index_version_ids=index_version_ids,
        staleness_findings=(),
        manifest_hash=data_cutoff_manifest_hash(
            effective_as_of=NOW,
            document_cutoff=NOW,
            publication_ids=publication_ids,
            index_version_ids=index_version_ids,
            staleness_findings=(),
        ),
    )


def test_research_query_rejects_empty_text() -> None:
    with pytest.raises(ValidationError):
        ResearchQuery(
            context=_context(),
            query_id=QUERY_ID,
            text="   ",
            document_version_ids=(DOCUMENT_VERSION,),
            chunk_set_ids=(CHUNK_SET_ID,),
            as_of=NOW,
            query_family=QueryFamily.NARRATIVE_EXPLANATION,
            latency_budget_ms=1_000,
            context_budget_tokens=1_024,
        )


def test_retrieval_step_blocks_chain_snapshot_plane() -> None:
    with pytest.raises(ValidationError, match="blocked"):
        RetrievalStep(
            step_id="chain_step",
            data_plane=RetrievalDataPlane.CHAIN_SNAPSHOT,
            retriever="chain_snapshot_v1",
            query_text="supply",
            top_k=10,
            required=True,
            expected_evidence="chain state",
        )


def test_retrieval_plan_hash_is_deterministic() -> None:
    step = RetrievalStep(
        step_id="lexical_step",
        data_plane=RetrievalDataPlane.LEXICAL,
        retriever="pg_fts_v1",
        query_text="token unlock",
        top_k=10,
        required=True,
        expected_evidence="unlock schedule prose",
    )
    plan_hash = retrieval_plan_hash(
        query_id=QUERY_ID,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        steps=(step,),
    )
    plan = RetrievalPlan(
        plan_id=PLAN_ID,
        query_id=QUERY_ID,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        steps=(step,),
        plan_hash=plan_hash,
    )
    assert plan.plan_hash == plan_hash


def test_evidence_candidate_id_must_match() -> None:
    candidate_id = evidence_candidate_id(
        chunk_id=CHUNK_ID,
        data_plane=RetrievalDataPlane.DENSE_DOCUMENT,
        index_version_id=INDEX_VERSION_ID,
        rank=1,
    )
    candidate = EvidenceCandidate(
        candidate_id=candidate_id,
        chunk_id=CHUNK_ID,
        document_version_id=DOCUMENT_VERSION,
        chunk_set_id=CHUNK_SET_ID,
        publication_id=PUBLICATION_ID,
        index_version_id=INDEX_VERSION_ID,
        data_plane=RetrievalDataPlane.DENSE_DOCUMENT,
        raw_score=0.9,
        rank=1,
        reliability_score=0.8,
        excerpt_hash=EXCERPT_HASH,
        text_preview="unlock schedule",
    )
    assert candidate.candidate_id.startswith("candidate:")
    with pytest.raises(ValidationError, match="candidate_id"):
        EvidenceCandidate(
            candidate_id="candidate:" + ("0" * 64),
            chunk_id=CHUNK_ID,
            document_version_id=DOCUMENT_VERSION,
            chunk_set_id=CHUNK_SET_ID,
            publication_id=PUBLICATION_ID,
            index_version_id=INDEX_VERSION_ID,
            data_plane=RetrievalDataPlane.DENSE_DOCUMENT,
            raw_score=0.9,
            rank=1,
            reliability_score=0.8,
            excerpt_hash=EXCERPT_HASH,
            text_preview="unlock schedule",
        )


def test_evidence_packet_and_abstention() -> None:
    cutoff = _cutoff()
    run_id = retrieval_run_id(
        query_id=QUERY_ID,
        plan_hash="f" * 64,
        cutoff_hash=cutoff.manifest_hash,
    )
    item = FusedEvidenceItem(
        chunk_id=CHUNK_ID,
        document_version_id=DOCUMENT_VERSION,
        chunk_set_id=CHUNK_SET_ID,
        publication_id=PUBLICATION_ID,
        index_version_id=INDEX_VERSION_ID,
        fusion_score=0.5,
        fusion_rank=1,
        reliability_score=0.7,
        component_ranks=(
            ComponentRank(
                data_plane=RetrievalDataPlane.LEXICAL,
                rank=1,
                raw_score=1.0,
            ),
        ),
        excerpt_hash=EXCERPT_HASH,
        text_preview="unlock schedule",
    )
    packet_id = evidence_packet_id(
        run_id=run_id,
        plan_hash="f" * 64,
        cutoff_hash=cutoff.manifest_hash,
        items=(item,),
    )
    packet = EvidencePacket(
        packet_id=packet_id,
        run_id=run_id,
        query_id=QUERY_ID,
        plan_hash="f" * 64,
        cutoff=cutoff,
        items=(item,),
        coverage=(
            CoverageCell(
                requirement_id="primary_prose",
                status=CoverageStatus.SATISFIED,
                detail="lexical hit present",
            ),
        ),
        recorded_at=NOW,
    )
    assert packet.outcome.value == "packet"
    assert packet.items[0].item_kind is EvidenceItemKind.SOURCE_CONTENT

    abstention = RetrievalAbstention(
        run_id=run_id,
        query_id=QUERY_ID,
        plan_hash="f" * 64,
        cutoff=cutoff,
        coverage=(
            CoverageCell(
                requirement_id="primary_prose",
                status=CoverageStatus.MISSING,
                detail="no active publication hits",
            ),
        ),
        reason="insufficient evidence for material question",
        recorded_at=NOW,
    )
    assert abstention.outcome.value == "abstain"


def test_replay_record_pins_rerank_context_and_component_versions() -> None:
    record = RetrievalReplayRecord(
        run_id="retrievalrun:" + ("1" * 64),
        query_hash="2" * 64,
        plan_hash="3" * 64,
        cutoff_hash="4" * 64,
        fusion_configuration_hash="5" * 64,
        rerank_configuration_hash="6" * 64,
        context_policy_hash="7" * 64,
        component_versions=(
            "embedding:offline_onnx_candidate",
            "fusion:intent_weighted_rrf_v1",
            "reranker:lexical_overlap_rerank_v1",
        ),
        packet_id=None,
        outcome=RetrievalOutcome.ABSTAIN,
        code_version="phase3-dev-2",
    )

    assert record.rerank_configuration_hash == "6" * 64
    assert record.context_policy_hash == "7" * 64
    assert record.component_versions[0] == "embedding:offline_onnx_candidate"


def _query_contract() -> ResearchQuery:
    return ResearchQuery(
        context=_context(),
        query_id=QUERY_ID,
        text="token unlock schedule",
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )


def _plan_contract() -> RetrievalPlan:
    step = RetrievalStep(
        step_id="lexical_primary",
        data_plane=RetrievalDataPlane.LEXICAL,
        retriever="pg_fts_v1",
        query_text="token unlock schedule",
        top_k=20,
        required=True,
        expected_evidence="source passages",
    )
    return RetrievalPlan(
        plan_id=PLAN_ID,
        query_id=QUERY_ID,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        steps=(step,),
        plan_hash=retrieval_plan_hash(
            query_id=QUERY_ID,
            query_family=QueryFamily.NARRATIVE_EXPLANATION,
            steps=(step,),
        ),
    )


def _candidate_contract() -> EvidenceCandidate:
    return EvidenceCandidate(
        candidate_id=evidence_candidate_id(
            chunk_id=CHUNK_ID,
            data_plane=RetrievalDataPlane.LEXICAL,
            index_version_id=INDEX_VERSION_ID,
            rank=1,
        ),
        chunk_id=CHUNK_ID,
        document_version_id=DOCUMENT_VERSION,
        chunk_set_id=CHUNK_SET_ID,
        publication_id=PUBLICATION_ID,
        index_version_id=INDEX_VERSION_ID,
        data_plane=RetrievalDataPlane.LEXICAL,
        raw_score=1.0,
        rank=1,
        reliability_score=0.9,
        excerpt_hash=EXCERPT_HASH,
        text_preview="token unlock schedule",
    )


def _packet_contract(*, plan: RetrievalPlan) -> EvidencePacket:
    cutoff = _cutoff()
    run_id = retrieval_run_id(
        query_id=QUERY_ID,
        plan_hash=plan.plan_hash,
        cutoff_hash=cutoff.manifest_hash,
    )
    item = FusedEvidenceItem(
        chunk_id=CHUNK_ID,
        document_version_id=DOCUMENT_VERSION,
        chunk_set_id=CHUNK_SET_ID,
        publication_id=PUBLICATION_ID,
        index_version_id=INDEX_VERSION_ID,
        fusion_score=0.5,
        fusion_rank=1,
        reliability_score=0.9,
        component_ranks=(
            ComponentRank(
                data_plane=RetrievalDataPlane.LEXICAL,
                rank=1,
                raw_score=1.0,
            ),
        ),
        excerpt_hash=EXCERPT_HASH,
        text_preview="token unlock schedule",
    )
    return EvidencePacket(
        packet_id=evidence_packet_id(
            run_id=run_id,
            plan_hash=plan.plan_hash,
            cutoff_hash=cutoff.manifest_hash,
            items=(item,),
        ),
        run_id=run_id,
        query_id=QUERY_ID,
        plan_hash=plan.plan_hash,
        cutoff=cutoff,
        items=(item,),
        coverage=(
            CoverageCell(
                requirement_id="primary_document_evidence",
                status=CoverageStatus.SATISFIED,
                detail="lexical evidence present",
            ),
        ),
        recorded_at=NOW,
    )


def _replay_contract(
    *, query: ResearchQuery, plan: RetrievalPlan, packet: EvidencePacket
) -> RetrievalReplayRecord:
    return RetrievalReplayRecord(
        run_id=packet.run_id,
        query_hash=contracts.research_query_hash(query),
        plan_hash=plan.plan_hash,
        cutoff_hash=packet.cutoff.manifest_hash,
        fusion_configuration_hash="5" * 64,
        rerank_configuration_hash="6" * 64,
        context_policy_hash="7" * 64,
        component_versions=("fusion:intent_weighted_rrf_v1",),
        packet_id=packet.packet_id,
        outcome=RetrievalOutcome.PACKET,
        code_version="phase3-dev-2",
    )


def test_frozen_retrieval_snapshot_binds_query_plan_candidates_and_result() -> None:
    snapshot_type = getattr(contracts, "RetrievalExecutionSnapshot", None)
    batch_type = getattr(contracts, "RetrievalCandidateBatch", None)
    snapshot_hash_fn = getattr(contracts, "retrieval_snapshot_hash", None)
    assert snapshot_type is not None
    assert batch_type is not None
    assert snapshot_hash_fn is not None
    query = _query_contract()
    plan = _plan_contract()
    packet = _packet_contract(plan=plan)
    replay = _replay_contract(query=query, plan=plan, packet=packet)
    batches = (
        batch_type(
            data_plane=RetrievalDataPlane.LEXICAL,
            candidates=(_candidate_contract(),),
        ),
    )
    snapshot_hash = snapshot_hash_fn(
        query=query,
        plan=plan,
        replay=replay,
        candidate_batches=batches,
        unavailable_planes=(),
        result=packet,
    )

    snapshot = snapshot_type(
        query=query,
        plan=plan,
        replay=replay,
        candidate_batches=batches,
        unavailable_planes=(),
        result=packet,
        snapshot_hash=snapshot_hash,
    )

    assert snapshot.snapshot_hash == snapshot_hash
    assert snapshot.result == packet


def test_frozen_retrieval_snapshot_rejects_mismatched_query_hash() -> None:
    snapshot_type = getattr(contracts, "RetrievalExecutionSnapshot", None)
    batch_type = getattr(contracts, "RetrievalCandidateBatch", None)
    snapshot_hash_fn = getattr(contracts, "retrieval_snapshot_hash", None)
    assert snapshot_type is not None
    assert batch_type is not None
    assert snapshot_hash_fn is not None
    query = _query_contract()
    plan = _plan_contract()
    packet = _packet_contract(plan=plan)
    replay = _replay_contract(query=query, plan=plan, packet=packet).model_copy(
        update={"query_hash": "9" * 64}
    )
    batches = (
        batch_type(
            data_plane=RetrievalDataPlane.LEXICAL,
            candidates=(_candidate_contract(),),
        ),
    )

    with pytest.raises(ValidationError, match="query_hash"):
        snapshot_type(
            query=query,
            plan=plan,
            replay=replay,
            candidate_batches=batches,
            unavailable_planes=(),
            result=packet,
            snapshot_hash=snapshot_hash_fn(
                query=query,
                plan=plan,
                replay=replay,
                candidate_batches=batches,
                unavailable_planes=(),
                result=packet,
            ),
        )


def test_replay_comparison_rejects_differences_not_present_in_results() -> None:
    plan = _plan_contract()
    packet = _packet_contract(plan=plan)
    bogus_difference = RetrievalItemDifference(
        chunk_id=CHUNK_ID,
        baseline_rank=1,
        candidate_rank=2,
        baseline_score=0.5,
        candidate_score=0.4,
    )
    comparison_hash = retrieval_comparison_hash(
        baseline_snapshot_hash="1" * 64,
        candidate_fusion_configuration_hash="2" * 64,
        candidate_rerank_configuration_hash="3" * 64,
        baseline_result=packet,
        candidate_result=packet,
        item_differences=(bogus_difference,),
    )

    with pytest.raises(ValidationError, match="item_differences"):
        RetrievalReplayComparison(
            baseline_snapshot_hash="1" * 64,
            candidate_fusion_configuration_hash="2" * 64,
            candidate_rerank_configuration_hash="3" * 64,
            baseline_result=packet,
            candidate_result=packet,
            item_differences=(bogus_difference,),
            changed=False,
            comparison_hash=comparison_hash,
        )
