"""Unit tests for RRF fusion, coverage, and packet identity."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
import rsi_atlas_retrieval as retrieval
from pydantic import ValidationError
from rsi_atlas_contracts import (
    ArtifactCommandContext,
    EvidenceCandidate,
    EvidencePacket,
    QueryFamily,
    ResearchQuery,
    RetrievalDataPlane,
    evidence_candidate_id,
)
from rsi_atlas_retrieval.coverage import evaluate_coverage, should_abstain
from rsi_atlas_retrieval.fusion import FUSION_CONFIGURATION_HASH, fuse_candidates_rrf
from rsi_atlas_retrieval.packet import DenseQueryUnavailable, HybridRetrievalService

INDEX_VERSION_ID = UUID("00000000-0000-4000-8000-0000000000cc")
DOCUMENT_VERSION = "canonical:" + ("a" * 64)
CHUNK_SET_ID = "chunkset:" + ("b" * 64)
CHUNK_A = "chunk:" + ("c" * 64)
CHUNK_B = "chunk:" + ("d" * 64)
PUBLICATION_ID = "publication:" + ("e" * 64)
EXCERPT = "f" * 64


def _candidate(
    *,
    chunk_id: str,
    plane: RetrievalDataPlane,
    rank: int,
    score: float,
) -> EvidenceCandidate:
    return EvidenceCandidate(
        candidate_id=evidence_candidate_id(
            chunk_id=chunk_id,
            data_plane=plane,
            index_version_id=INDEX_VERSION_ID,
            rank=rank,
        ),
        chunk_id=chunk_id,
        document_version_id=DOCUMENT_VERSION,
        chunk_set_id=CHUNK_SET_ID,
        publication_id=PUBLICATION_ID,
        index_version_id=INDEX_VERSION_ID,
        data_plane=plane,
        raw_score=score,
        rank=rank,
        reliability_score=0.9,
        excerpt_hash=EXCERPT,
        text_preview="token unlock schedule",
    )


def test_rrf_fusion_is_deterministic_and_inspectable() -> None:
    dense = (
        _candidate(chunk_id=CHUNK_A, plane=RetrievalDataPlane.DENSE_DOCUMENT, rank=1, score=0.9),
        _candidate(chunk_id=CHUNK_B, plane=RetrievalDataPlane.DENSE_DOCUMENT, rank=2, score=0.5),
    )
    lexical = (
        _candidate(chunk_id=CHUNK_B, plane=RetrievalDataPlane.LEXICAL, rank=1, score=1.0),
        _candidate(chunk_id=CHUNK_A, plane=RetrievalDataPlane.LEXICAL, rank=2, score=0.4),
    )
    fused = fuse_candidates_rrf(
        candidates_by_plane={
            RetrievalDataPlane.DENSE_DOCUMENT: dense,
            RetrievalDataPlane.LEXICAL: lexical,
        },
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        final_k=10,
    )
    assert len(fused) == 2
    assert fused[0].fusion_rank == 1
    assert fused[1].fusion_rank == 2
    assert len(fused[0].component_ranks) == 2
    again = fuse_candidates_rrf(
        candidates_by_plane={
            RetrievalDataPlane.DENSE_DOCUMENT: dense,
            RetrievalDataPlane.LEXICAL: lexical,
        },
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        final_k=10,
    )
    assert [item.chunk_id for item in fused] == [item.chunk_id for item in again]
    assert FUSION_CONFIGURATION_HASH


def test_coverage_abstains_when_empty() -> None:
    coverage = evaluate_coverage(
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        items=(),
    )
    assert should_abstain(coverage)


def test_exact_lookup_requires_exact_component() -> None:
    dense_only = fuse_candidates_rrf(
        candidates_by_plane={
            RetrievalDataPlane.DENSE_DOCUMENT: (
                _candidate(
                    chunk_id=CHUNK_A,
                    plane=RetrievalDataPlane.DENSE_DOCUMENT,
                    rank=1,
                    score=0.8,
                ),
            )
        },
        query_family=QueryFamily.EXACT_LOOKUP,
        final_k=5,
    )
    coverage = evaluate_coverage(query_family=QueryFamily.EXACT_LOOKUP, items=dense_only)
    assert should_abstain(coverage)


class _ActiveProcessing:
    def list_retrieval_index_versions(self, **kwargs):
        del kwargs
        return [{"searchable": True, "index_version_id": INDEX_VERSION_ID}]

    def get_retrieval_publication_manifest(self, **kwargs):
        del kwargs
        return {"publication_id": PUBLICATION_ID}


class _LexicalOnlyGenerator:
    def generate_dense(self, **kwargs):
        del kwargs
        raise AssertionError("dense generation must be skipped when embedding is unavailable")

    def generate_lexical(self, **kwargs):
        del kwargs
        return (
            _candidate(
                chunk_id=CHUNK_A,
                plane=RetrievalDataPlane.LEXICAL,
                rank=1,
                score=0.8,
            ),
        )

    def generate_exact(self, **kwargs):
        del kwargs
        return ()


class _TwoCandidateGenerator(_LexicalOnlyGenerator):
    def generate_lexical(self, **kwargs):
        del kwargs
        unrelated = _candidate(
            chunk_id=CHUNK_A,
            plane=RetrievalDataPlane.LEXICAL,
            rank=1,
            score=0.9,
        ).model_copy(update={"text_preview": "unrelated evidence"})
        exact_words = _candidate(
            chunk_id=CHUNK_B,
            plane=RetrievalDataPlane.LEXICAL,
            rank=2,
            score=0.8,
        )
        return (unrelated, exact_words)


def _research_query() -> ResearchQuery:
    return ResearchQuery(
        context=ArtifactCommandContext(
            tenant_id=uuid4(),
            workspace_id=uuid4(),
            actor_id=uuid4(),
            trace_id=uuid4(),
        ),
        query_id=uuid4(),
        text="token unlock schedule",
        document_version_ids=(DOCUMENT_VERSION,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=datetime(2026, 8, 3, tzinfo=UTC),
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )


def test_embedding_unavailability_degrades_to_visible_lexical_retrieval() -> None:
    def unavailable(_text: str) -> tuple[float, ...]:
        raise DenseQueryUnavailable("dense_query_embedding_unavailable")

    service = HybridRetrievalService(
        processing=_ActiveProcessing(),
        embed_text=unavailable,
        generator=_LexicalOnlyGenerator(),
    )

    result = service.retrieve(query=_research_query())

    assert isinstance(result, EvidencePacket)
    assert result.items[0].component_ranks[0].data_plane is RetrievalDataPlane.LEXICAL
    assert result.missing_evidence == ("dense_query_embedding_unavailable",)
    dense_coverage = next(
        cell for cell in result.coverage if cell.requirement_id == "dense_document_retrieval"
    )
    assert dense_coverage.status.value == "partially_satisfied"


def test_unexpected_embedding_failure_is_not_silently_degraded() -> None:
    def broken(_text: str) -> tuple[float, ...]:
        raise RuntimeError("unexpected embedder defect")

    service = HybridRetrievalService(
        processing=_ActiveProcessing(),
        embed_text=broken,
        generator=_LexicalOnlyGenerator(),
    )

    with pytest.raises(RuntimeError, match="unexpected embedder defect"):
        service.retrieve(query=_research_query())


def test_frozen_snapshot_recomputes_from_candidates_without_active_index_access() -> None:
    def unavailable(_text: str) -> tuple[float, ...]:
        raise DenseQueryUnavailable("dense_query_embedding_unavailable")

    service = HybridRetrievalService(
        processing=_ActiveProcessing(),
        embed_text=unavailable,
        generator=_LexicalOnlyGenerator(),
    )
    retrieve_snapshot = getattr(service, "retrieve_snapshot", None)
    recompute = getattr(retrieval, "recompute_retrieval_snapshot", None)
    assert retrieve_snapshot is not None
    assert recompute is not None

    snapshot = retrieve_snapshot(query=_research_query())
    recomputed = recompute(snapshot)

    assert recomputed == snapshot.result
    assert len(snapshot.candidate_batches) == 1
    assert snapshot.candidate_batches[0].candidates[0].chunk_id == CHUNK_A
    assert snapshot.unavailable_planes == (RetrievalDataPlane.DENSE_DOCUMENT,)
    assert snapshot.replay.rerank_configuration_hash
    assert snapshot.replay.context_policy_hash


def test_comparative_replay_reports_deterministic_rank_changes_on_frozen_candidates() -> None:
    def unavailable(_text: str) -> tuple[float, ...]:
        raise DenseQueryUnavailable("dense_query_embedding_unavailable")

    service = HybridRetrievalService(
        processing=_ActiveProcessing(),
        embed_text=unavailable,
        generator=_TwoCandidateGenerator(),
    )
    compare = getattr(retrieval, "compare_retrieval_snapshot_without_rerank", None)
    assert compare is not None
    snapshot = service.retrieve_snapshot(query=_research_query())

    comparison = compare(snapshot)

    assert comparison.baseline_snapshot_hash == snapshot.snapshot_hash
    assert comparison.baseline_result.items[0].chunk_id == CHUNK_B
    assert comparison.candidate_result.items[0].chunk_id == CHUNK_A
    assert comparison.changed is True
    by_chunk = {item.chunk_id: item for item in comparison.item_differences}
    assert by_chunk[CHUNK_A].baseline_rank == 2
    assert by_chunk[CHUNK_A].candidate_rank == 1
    assert by_chunk[CHUNK_B].baseline_rank == 1
    assert by_chunk[CHUNK_B].candidate_rank == 2


def test_recomputed_replay_revalidates_copied_snapshot_instances() -> None:
    def unavailable(_text: str) -> tuple[float, ...]:
        raise DenseQueryUnavailable("dense_query_embedding_unavailable")

    service = HybridRetrievalService(
        processing=_ActiveProcessing(),
        embed_text=unavailable,
        generator=_LexicalOnlyGenerator(),
    )
    snapshot = service.retrieve_snapshot(query=_research_query())
    tampered = snapshot.model_copy(update={"snapshot_hash": "0" * 64})

    with pytest.raises(ValidationError, match="snapshot_hash"):
        retrieval.recompute_retrieval_snapshot(tampered)
