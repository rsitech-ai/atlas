"""Assemble EvidencePacket or honest abstention from hybrid retrieval."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from hashlib import sha256
from json import dumps
from uuid import UUID, uuid4

from rsi_atlas_contracts import (
    DataCutoffManifest,
    DocumentProcessingLifecycle,
    EvidenceCandidate,
    EvidencePacket,
    FusedEvidenceItem,
    QueryFamily,
    ResearchQuery,
    RetrievalAbstention,
    RetrievalCandidateBatch,
    RetrievalDataPlane,
    RetrievalExecutionSnapshot,
    RetrievalItemDifference,
    RetrievalOutcome,
    RetrievalPlan,
    RetrievalReplayComparison,
    RetrievalReplayRecord,
    RetrievalStep,
    data_cutoff_manifest_hash,
    evidence_packet_id,
    research_query_hash,
    retrieval_comparison_hash,
    retrieval_plan_hash,
    retrieval_run_id,
    retrieval_snapshot_hash,
)
from rsi_atlas_contracts.artifact import ArtifactCommandContext
from rsi_atlas_storage.document_processing_repository import DocumentProcessingRepository

from rsi_atlas_retrieval.coverage import evaluate_coverage, should_abstain
from rsi_atlas_retrieval.fusion import FUSION_CONFIGURATION_HASH, fuse_candidates_rrf
from rsi_atlas_retrieval.rerank import RERANK_CONFIGURATION_HASH, rerank_fused_lexical
from rsi_atlas_retrieval.search import HybridCandidateGenerator, vector_literal

EmbedFn = Callable[[str], tuple[float, ...]]

_CONTEXT_POLICY = {
    "coverage": "deterministic_coverage_v1",
    "final_k": 20,
    "missing_evidence": "dense_query_embedding_unavailable_v1",
}
CONTEXT_POLICY_HASH = sha256(
    dumps(_CONTEXT_POLICY, sort_keys=True, separators=(",", ":")).encode("utf-8")
).hexdigest()
NO_RERANK_CONFIGURATION_HASH = sha256(b'{"method":"none"}').hexdigest()


class RetrievalServiceError(ValueError):
    """Raised when hybrid retrieval fails closed."""


class DenseQueryUnavailable(RetrievalServiceError):
    """Raised when the governed dense-query embedding boundary is unavailable."""


class RetrievalReplayMismatchError(RetrievalServiceError):
    """Raised when frozen candidates do not reproduce the stored result."""


class HybridRetrievalService:
    """Run hybrid retrieval against active publications (RRF + lexical rerank)."""

    def __init__(
        self,
        *,
        processing: DocumentProcessingRepository,
        embed_text: EmbedFn,
        generator: HybridCandidateGenerator | None = None,
        lexical_rerank: bool = True,
        embedding_version: str = "embedding:caller_supplied_unqualified",
    ) -> None:
        self._processing = processing
        self._embed_text = embed_text
        self._generator = generator or HybridCandidateGenerator(processing=processing)
        self._lexical_rerank = lexical_rerank
        self._embedding_version = embedding_version

    def build_default_plan(self, *, query: ResearchQuery) -> RetrievalPlan:
        steps = (
            RetrievalStep(
                step_id="dense_primary",
                data_plane=RetrievalDataPlane.DENSE_DOCUMENT,
                retriever="pgvector_dense_v1",
                query_text=query.text,
                top_k=40,
                required=True,
                expected_evidence="semantically related document passages",
            ),
            RetrievalStep(
                step_id="lexical_primary",
                data_plane=RetrievalDataPlane.LEXICAL,
                retriever="pg_fts_v1",
                query_text=query.text,
                top_k=40,
                required=True,
                expected_evidence="lexical and identifier-bearing passages",
            ),
            RetrievalStep(
                step_id="exact_identifiers",
                data_plane=RetrievalDataPlane.EXACT_IDENTIFIER,
                retriever="exact_identifier_v1",
                query_text=query.text,
                top_k=200,
                required=query.query_family is QueryFamily.EXACT_LOOKUP,
                expected_evidence="exact EVM/Solana/Bitcoin identifier hits",
            ),
        )
        plan_hash = retrieval_plan_hash(
            query_id=query.query_id,
            query_family=query.query_family,
            steps=steps,
        )
        return RetrievalPlan(
            plan_id=uuid4(),
            query_id=query.query_id,
            query_family=query.query_family,
            steps=steps,
            plan_hash=plan_hash,
        )

    def retrieve(
        self,
        *,
        query: ResearchQuery,
        plan: RetrievalPlan | None = None,
        now: datetime | None = None,
    ) -> EvidencePacket | RetrievalAbstention:
        return self.retrieve_snapshot(query=query, plan=plan, now=now).result

    def retrieve_snapshot(
        self,
        *,
        query: ResearchQuery,
        plan: RetrievalPlan | None = None,
        now: datetime | None = None,
    ) -> RetrievalExecutionSnapshot:
        recorded_at = now or datetime.now(UTC)
        active_plan = plan or self.build_default_plan(query=query)
        if active_plan.query_id != query.query_id:
            raise RetrievalServiceError("plan query_id mismatch")
        if active_plan.query_family is not query.query_family:
            raise RetrievalServiceError("plan query_family mismatch")

        cutoff = self._freeze_cutoff(context=query.context, query=query, as_of=query.as_of)
        candidates_by_plane: dict[RetrievalDataPlane, tuple[EvidenceCandidate, ...]] = {}
        unavailable_planes: set[RetrievalDataPlane] = set()
        try:
            query_vector = vector_literal(self._embed_text(query.text))
        except DenseQueryUnavailable:
            query_vector = None
            unavailable_planes.add(RetrievalDataPlane.DENSE_DOCUMENT)
        for document_version_id, chunk_set_id in zip(
            query.document_version_ids, query.chunk_set_ids, strict=True
        ):
            for step in active_plan.steps:
                if step.data_plane is RetrievalDataPlane.DENSE_DOCUMENT:
                    if query_vector is None:
                        continue
                    dense = self._generator.generate_dense(
                        context=query.context,
                        document_version_id=document_version_id,
                        chunk_set_id=chunk_set_id,
                        query_vector=query_vector,
                        top_k=step.top_k,
                    )
                    candidates_by_plane[step.data_plane] = (
                        candidates_by_plane.get(step.data_plane, ()) + dense
                    )
                elif step.data_plane is RetrievalDataPlane.LEXICAL:
                    lexical = self._generator.generate_lexical(
                        context=query.context,
                        document_version_id=document_version_id,
                        chunk_set_id=chunk_set_id,
                        query_text=step.query_text,
                        top_k=step.top_k,
                    )
                    candidates_by_plane[step.data_plane] = (
                        candidates_by_plane.get(step.data_plane, ()) + lexical
                    )
                elif step.data_plane is RetrievalDataPlane.EXACT_IDENTIFIER:
                    exact = self._generator.generate_exact(
                        context=query.context,
                        document_version_id=document_version_id,
                        chunk_set_id=chunk_set_id,
                        query_text=step.query_text,
                        top_k=step.top_k,
                    )
                    candidates_by_plane[step.data_plane] = (
                        candidates_by_plane.get(step.data_plane, ()) + exact
                    )
                else:
                    raise RetrievalServiceError(f"unsupported data plane {step.data_plane}")

        unavailable = tuple(sorted(unavailable_planes, key=lambda plane: plane.value))
        result = _assemble_result_from_frozen_candidates(
            query=query,
            plan=active_plan,
            cutoff=cutoff,
            candidates_by_plane=candidates_by_plane,
            unavailable_planes=unavailable,
            recorded_at=recorded_at,
            lexical_rerank=self._lexical_rerank,
        )
        replay = self.build_replay_record(query=query, plan=active_plan, result=result)
        batches = tuple(
            RetrievalCandidateBatch(data_plane=plane, candidates=candidates)
            for plane, candidates in sorted(
                candidates_by_plane.items(), key=lambda item: item[0].value
            )
            if candidates
        )
        snapshot_hash = retrieval_snapshot_hash(
            query=query,
            plan=active_plan,
            replay=replay,
            candidate_batches=batches,
            unavailable_planes=unavailable,
            result=result,
        )
        return RetrievalExecutionSnapshot(
            query=query,
            plan=active_plan,
            replay=replay,
            candidate_batches=batches,
            unavailable_planes=unavailable,
            result=result,
            snapshot_hash=snapshot_hash,
        )

    def build_replay_record(
        self,
        *,
        query: ResearchQuery,
        plan: RetrievalPlan,
        result: EvidencePacket | RetrievalAbstention,
    ) -> RetrievalReplayRecord:
        return RetrievalReplayRecord(
            run_id=result.run_id,
            query_hash=research_query_hash(query),
            plan_hash=plan.plan_hash,
            cutoff_hash=result.cutoff.manifest_hash,
            fusion_configuration_hash=FUSION_CONFIGURATION_HASH,
            rerank_configuration_hash=(
                RERANK_CONFIGURATION_HASH if self._lexical_rerank else NO_RERANK_CONFIGURATION_HASH
            ),
            context_policy_hash=CONTEXT_POLICY_HASH,
            component_versions=(
                self._embedding_version,
                "fusion:intent_weighted_rrf_v1",
                ("reranker:lexical_overlap_rerank_v1" if self._lexical_rerank else "reranker:none"),
            ),
            packet_id=result.packet_id if isinstance(result, EvidencePacket) else None,
            outcome=(
                RetrievalOutcome.PACKET
                if isinstance(result, EvidencePacket)
                else RetrievalOutcome.ABSTAIN
            ),
            code_version="phase3-dev-2",
        )

    def _freeze_cutoff(
        self,
        *,
        context: ArtifactCommandContext,
        query: ResearchQuery,
        as_of: datetime,
    ) -> DataCutoffManifest:
        publication_ids: list[str] = []
        index_version_ids: list[UUID] = []
        for _document_version_id, chunk_set_id in zip(
            query.document_version_ids, query.chunk_set_ids, strict=True
        ):
            versions = self._processing.list_retrieval_index_versions(
                context=context, chunk_set_id=chunk_set_id
            )
            active = [row for row in versions if row["searchable"]]
            if not active:
                continue
            # Prefer the active pointer's index version.
            chosen = active[-1]
            index_version_id = chosen["index_version_id"]
            assert isinstance(index_version_id, UUID)
            manifest = self._processing.get_retrieval_publication_manifest(
                context=context,
                index_version_id=index_version_id,
                lifecycle=DocumentProcessingLifecycle.PUBLISHED,
            )
            if manifest is None:
                continue
            publication_ids.append(str(manifest["publication_id"]))
            index_version_ids.append(index_version_id)

        if not publication_ids:
            # Empty cutoff still needs valid shape for abstention; use sentinel hashes.
            # Callers get MISSING coverage when no active publications exist.
            dummy_pub = "publication:" + ("0" * 64)
            dummy_index = UUID("00000000-0000-4000-8000-000000000000")
            publication_ids = [dummy_pub]
            index_version_ids = [dummy_index]

        pub_tuple = tuple(publication_ids)
        idx_tuple = tuple(index_version_ids)
        return DataCutoffManifest(
            effective_as_of=as_of,
            document_cutoff=as_of,
            publication_ids=pub_tuple,
            index_version_ids=idx_tuple,
            staleness_findings=(),
            manifest_hash=data_cutoff_manifest_hash(
                effective_as_of=as_of,
                document_cutoff=as_of,
                publication_ids=pub_tuple,
                index_version_ids=idx_tuple,
                staleness_findings=(),
            ),
        )


def recompute_retrieval_snapshot(
    snapshot: RetrievalExecutionSnapshot,
) -> EvidencePacket | RetrievalAbstention:
    """Recompute a run exclusively from its validated frozen candidates."""
    frozen = RetrievalExecutionSnapshot.model_validate(snapshot)
    if frozen.replay.fusion_configuration_hash != FUSION_CONFIGURATION_HASH:
        raise RetrievalServiceError("frozen fusion configuration is unavailable")
    if frozen.replay.context_policy_hash != CONTEXT_POLICY_HASH:
        raise RetrievalServiceError("frozen context policy is unavailable")
    if frozen.replay.rerank_configuration_hash == RERANK_CONFIGURATION_HASH:
        lexical_rerank = True
    elif frozen.replay.rerank_configuration_hash == NO_RERANK_CONFIGURATION_HASH:
        lexical_rerank = False
    else:
        raise RetrievalServiceError("frozen rerank configuration is unavailable")
    candidates_by_plane = {batch.data_plane: batch.candidates for batch in frozen.candidate_batches}
    recomputed = _assemble_result_from_frozen_candidates(
        query=frozen.query,
        plan=frozen.plan,
        cutoff=frozen.result.cutoff,
        candidates_by_plane=candidates_by_plane,
        unavailable_planes=frozen.unavailable_planes,
        recorded_at=frozen.result.recorded_at,
        lexical_rerank=lexical_rerank,
    )
    if recomputed != frozen.result:
        raise RetrievalReplayMismatchError("frozen candidates do not reproduce stored result")
    return recomputed


def compare_retrieval_snapshot_without_rerank(
    snapshot: RetrievalExecutionSnapshot,
) -> RetrievalReplayComparison:
    """Compare the frozen baseline with the governed no-rerank candidate policy."""
    frozen = RetrievalExecutionSnapshot.model_validate(snapshot)
    baseline = recompute_retrieval_snapshot(frozen)
    candidates_by_plane = {batch.data_plane: batch.candidates for batch in frozen.candidate_batches}
    candidate = _assemble_result_from_frozen_candidates(
        query=frozen.query,
        plan=frozen.plan,
        cutoff=frozen.result.cutoff,
        candidates_by_plane=candidates_by_plane,
        unavailable_planes=frozen.unavailable_planes,
        recorded_at=frozen.result.recorded_at,
        lexical_rerank=False,
    )
    baseline_items = _items_by_chunk(baseline)
    candidate_items = _items_by_chunk(candidate)
    differences: list[RetrievalItemDifference] = []
    for chunk_id in sorted(set(baseline_items) | set(candidate_items)):
        baseline_item = baseline_items.get(chunk_id)
        candidate_item = candidate_items.get(chunk_id)
        baseline_rank = baseline_item.fusion_rank if baseline_item is not None else None
        candidate_rank = candidate_item.fusion_rank if candidate_item is not None else None
        baseline_score = baseline_item.fusion_score if baseline_item is not None else None
        candidate_score = candidate_item.fusion_score if candidate_item is not None else None
        if baseline_rank == candidate_rank and baseline_score == candidate_score:
            continue
        differences.append(
            RetrievalItemDifference(
                chunk_id=chunk_id,
                baseline_rank=baseline_rank,
                candidate_rank=candidate_rank,
                baseline_score=baseline_score,
                candidate_score=candidate_score,
            )
        )
    difference_tuple = tuple(differences)
    comparison_hash = retrieval_comparison_hash(
        baseline_snapshot_hash=frozen.snapshot_hash,
        candidate_fusion_configuration_hash=FUSION_CONFIGURATION_HASH,
        candidate_rerank_configuration_hash=NO_RERANK_CONFIGURATION_HASH,
        baseline_result=baseline,
        candidate_result=candidate,
        item_differences=difference_tuple,
    )
    return RetrievalReplayComparison(
        baseline_snapshot_hash=frozen.snapshot_hash,
        candidate_fusion_configuration_hash=FUSION_CONFIGURATION_HASH,
        candidate_rerank_configuration_hash=NO_RERANK_CONFIGURATION_HASH,
        baseline_result=baseline,
        candidate_result=candidate,
        item_differences=difference_tuple,
        changed=baseline != candidate,
        comparison_hash=comparison_hash,
    )


def _items_by_chunk(
    result: EvidencePacket | RetrievalAbstention,
) -> dict[str, FusedEvidenceItem]:
    if not isinstance(result, EvidencePacket):
        return {}
    return {item.chunk_id: item for item in result.items}


def _assemble_result_from_frozen_candidates(
    *,
    query: ResearchQuery,
    plan: RetrievalPlan,
    cutoff: DataCutoffManifest,
    candidates_by_plane: dict[RetrievalDataPlane, tuple[EvidenceCandidate, ...]],
    unavailable_planes: tuple[RetrievalDataPlane, ...],
    recorded_at: datetime,
    lexical_rerank: bool,
) -> EvidencePacket | RetrievalAbstention:
    run_id = retrieval_run_id(
        query_id=query.query_id,
        plan_hash=plan.plan_hash,
        cutoff_hash=cutoff.manifest_hash,
    )
    fused = fuse_candidates_rrf(
        candidates_by_plane=candidates_by_plane,
        query_family=query.query_family,
        final_k=20,
    )
    if lexical_rerank and fused:
        fused = rerank_fused_lexical(query=query.text, items=fused, final_k=20)
    unavailable = frozenset(unavailable_planes)
    coverage = evaluate_coverage(
        query_family=query.query_family,
        items=fused,
        unavailable_planes=unavailable,
    )
    if should_abstain(coverage) or not fused:
        return RetrievalAbstention(
            run_id=run_id,
            query_id=query.query_id,
            plan_hash=plan.plan_hash,
            cutoff=cutoff,
            coverage=coverage
            if coverage
            else evaluate_coverage(
                query_family=query.query_family,
                items=(),
                unavailable_planes=unavailable,
            ),
            reason="insufficient evidence for material question",
            recorded_at=recorded_at,
        )
    packet_id = evidence_packet_id(
        run_id=run_id,
        plan_hash=plan.plan_hash,
        cutoff_hash=cutoff.manifest_hash,
        items=fused,
    )
    return EvidencePacket(
        packet_id=packet_id,
        run_id=run_id,
        query_id=query.query_id,
        plan_hash=plan.plan_hash,
        cutoff=cutoff,
        items=fused,
        coverage=coverage,
        missing_evidence=(
            ("dense_query_embedding_unavailable",)
            if RetrievalDataPlane.DENSE_DOCUMENT in unavailable
            else ()
        ),
        recorded_at=recorded_at,
    )
