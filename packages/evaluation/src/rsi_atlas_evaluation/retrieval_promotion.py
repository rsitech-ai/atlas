"""Labelled, frozen retrieval regression and fail-closed promotion gate."""

from __future__ import annotations

import math
import resource
import sys
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from json import dumps
from pathlib import Path
from time import perf_counter_ns
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, StrictBool, StrictFloat, StrictInt, field_validator, model_validator
from rsi_atlas_contracts import (
    EvidenceCandidate,
    PromotionOutcome,
    QueryFamily,
    RetrievalDataPlane,
    evidence_candidate_id,
)
from rsi_atlas_contracts.document_parsing import DocumentContractModel
from rsi_atlas_retrieval import (
    FUSION_CONFIGURATION_HASH,
    RERANK_CONFIGURATION_HASH,
    fuse_candidates_rrf,
    rerank_fused_lexical,
)

_SHA256_PATTERN = r"^[0-9a-f]{64}$"
_CHUNK_ID_PATTERN = r"^chunk:[0-9a-f]{64}$"
_CANONICAL_ID_PATTERN = r"^canonical:[0-9a-f]{64}$"
_CHUNK_SET_ID_PATTERN = r"^chunkset:[0-9a-f]{64}$"
_PUBLICATION_ID_PATTERN = r"^publication:[0-9a-f]{64}$"
_POLICY_ID_PATTERN = r"^retrieval_policy:[a-z0-9_]{1,63}$"


def _canonical_json(payload: object) -> bytes:
    return dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


class RetrievalCandidateFixture(DocumentContractModel):
    chunk_id: str = Field(pattern=_CHUNK_ID_PATTERN)
    document_version_id: str = Field(pattern=_CANONICAL_ID_PATTERN)
    chunk_set_id: str = Field(pattern=_CHUNK_SET_ID_PATTERN)
    publication_id: str = Field(pattern=_PUBLICATION_ID_PATTERN)
    index_version_id: UUID
    data_plane: RetrievalDataPlane
    raw_score: StrictFloat
    rank: StrictInt = Field(ge=1, le=10_000)
    reliability_score: StrictFloat = Field(ge=0.0, le=1.0)
    excerpt_hash: str = Field(pattern=_SHA256_PATTERN)
    text_preview: str = Field(min_length=1, max_length=500)

    def candidate(self) -> EvidenceCandidate:
        return EvidenceCandidate(
            candidate_id=evidence_candidate_id(
                chunk_id=self.chunk_id,
                data_plane=self.data_plane,
                index_version_id=self.index_version_id,
                rank=self.rank,
            ),
            **self.model_dump(),
        )


class RetrievalRegressionCase(DocumentContractModel):
    case_id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    query_text: str = Field(min_length=1, max_length=4_000)
    query_family: QueryFamily
    relevant_chunk_ids: tuple[str, ...] = Field(default=(), max_length=64)
    expected_abstain: StrictBool
    critical: StrictBool
    candidates: tuple[RetrievalCandidateFixture, ...] = Field(default=(), max_length=1_000)

    @model_validator(mode="after")
    def expected_evidence_is_consistent(self) -> Self:
        if self.expected_abstain and self.relevant_chunk_ids:
            raise ValueError("abstention case cannot declare relevant chunks")
        if not self.expected_abstain and not self.relevant_chunk_ids:
            raise ValueError("non-abstention case requires relevant chunks")
        if len(set(self.relevant_chunk_ids)) != len(self.relevant_chunk_ids):
            raise ValueError("relevant_chunk_ids must be unique")
        available = {candidate.chunk_id for candidate in self.candidates}
        if not set(self.relevant_chunk_ids) <= available:
            raise ValueError("relevant chunks must exist in frozen candidates")
        return self


class RetrievalRegressionDataset(DocumentContractModel):
    schema_version: Literal["rsi-atlas.retrieval-promotion-dataset.v1"]
    dataset_id: Literal["retrieval-promotion-v1"]
    version: Literal["1.0.0"]
    status: Literal["frozen"]
    source_snapshot_hash: str = Field(pattern=_SHA256_PATTERN)
    cases: tuple[RetrievalRegressionCase, ...] = Field(min_length=3, max_length=1_000)

    @model_validator(mode="after")
    def case_ids_are_unique(self) -> Self:
        case_ids = tuple(case.case_id for case in self.cases)
        if len(set(case_ids)) != len(case_ids):
            raise ValueError("retrieval regression case IDs must be unique")
        cases_hash = sha256(
            _canonical_json({"cases": [case.model_dump(mode="json") for case in self.cases]})
        ).hexdigest()
        if self.source_snapshot_hash != cases_hash:
            raise ValueError("source_snapshot_hash does not match frozen cases")
        return self


class RetrievalPromotionPolicy(DocumentContractModel):
    schema_version: Literal["rsi-atlas.retrieval-promotion-policy.v1"]
    policy_id: str = Field(pattern=_POLICY_ID_PATTERN)
    version: Literal["1.0.0"]
    fusion_configuration_hash: str = Field(pattern=_SHA256_PATTERN)
    rerank_configuration_hash: str = Field(pattern=_SHA256_PATTERN)
    final_k: StrictInt = Field(ge=1, le=200)
    minimum_mean_reciprocal_rank: StrictFloat = Field(ge=0.0, le=1.0)
    minimum_recall_at_k: StrictFloat = Field(ge=0.0, le=1.0)
    minimum_abstention_accuracy: StrictFloat = Field(ge=0.0, le=1.0)
    maximum_critical_failures: StrictInt = Field(ge=0)
    maximum_mrr_drop: StrictFloat = Field(ge=0.0, le=1.0)
    maximum_recall_drop: StrictFloat = Field(ge=0.0, le=1.0)
    maximum_p95_latency_ms: StrictFloat = Field(gt=0.0)
    maximum_peak_rss_mib: StrictFloat = Field(gt=0.0)
    rollback_target: str = Field(pattern=_POLICY_ID_PATTERN)
    owner_sealed_holdout_required: Literal[True]

    @model_validator(mode="after")
    def pinned_runtime_matches_available_policy(self) -> Self:
        if self.fusion_configuration_hash != FUSION_CONFIGURATION_HASH:
            raise ValueError("pinned fusion configuration is unavailable")
        if self.rerank_configuration_hash != RERANK_CONFIGURATION_HASH:
            raise ValueError("pinned rerank configuration is unavailable")
        return self


class RetrievalRegressionMetrics(DocumentContractModel):
    evaluated_case_count: StrictInt = Field(ge=1)
    mean_reciprocal_rank: StrictFloat = Field(ge=0.0, le=1.0)
    recall_at_k: StrictFloat = Field(ge=0.0, le=1.0)
    abstention_accuracy: StrictFloat = Field(ge=0.0, le=1.0)
    critical_failure_count: StrictInt = Field(ge=0)
    p95_latency_ms: StrictFloat = Field(ge=0.0)
    peak_rss_mib: StrictFloat = Field(ge=0.0)


class RetrievalPromotionReport(DocumentContractModel):
    schema_version: Literal["rsi-atlas.retrieval-promotion-report.v1"] = (
        "rsi-atlas.retrieval-promotion-report.v1"
    )
    dataset_id: str
    dataset_version: str
    dataset_content_hash: str = Field(pattern=_SHA256_PATTERN)
    policy_id: str = Field(pattern=_POLICY_ID_PATTERN)
    policy_version: str
    policy_content_hash: str = Field(pattern=_SHA256_PATTERN)
    candidate_policy_id: str = Field(pattern=_POLICY_ID_PATTERN)
    baseline_metrics: RetrievalRegressionMetrics
    candidate_metrics: RetrievalRegressionMetrics
    outcome: PromotionOutcome
    reasons: tuple[str, ...] = Field(min_length=1)
    rollback_required: StrictBool
    rollback_target: str = Field(pattern=_POLICY_ID_PATTERN)
    authorizes_production: Literal[False] = False
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def created_at_is_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError("created_at must be timezone-aware UTC")
        return value

    @model_validator(mode="after")
    def rejection_requires_rollback(self) -> Self:
        if self.outcome is PromotionOutcome.REJECT and not self.rollback_required:
            raise ValueError("rejected retrieval candidate requires rollback")
        if self.outcome is not PromotionOutcome.REJECT and self.rollback_required:
            raise ValueError("non-rejected retrieval candidate cannot require rollback")
        return self


def default_retrieval_promotion_fixture_path() -> Path:
    return (
        Path(__file__).resolve().parents[4]
        / "fixtures"
        / "evaluation"
        / "retrieval_promotion_v1.json"
    )


def default_retrieval_promotion_policy_path() -> Path:
    return Path(__file__).resolve().parents[4] / "config" / "retrieval" / "promotion_policy_v1.json"


def _load_json_model(path: Path, model: type[DocumentContractModel]) -> DocumentContractModel:
    try:
        payload = path.read_bytes()
    except OSError as error:
        raise ValueError(f"retrieval promotion artifact is unavailable: {path}") from error
    try:
        return model.model_validate_json(payload)
    except ValueError as error:
        raise ValueError(f"retrieval promotion artifact is invalid: {path}") from error


def _peak_rss_mib() -> float:
    value = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if sys.platform != "darwin":
        value *= 1024.0
    return value / (1024.0 * 1024.0)


def _percentile_95(values: list[float]) -> float:
    ordered = sorted(values)
    index = max(0, math.ceil(len(ordered) * 0.95) - 1)
    return ordered[index]


def _evaluate(
    dataset: RetrievalRegressionDataset,
    *,
    policy: RetrievalPromotionPolicy,
    rerank: bool,
) -> RetrievalRegressionMetrics:
    reciprocal_ranks: list[float] = []
    relevant_total = 0
    relevant_found = 0
    abstention_matches = 0
    critical_failures = 0
    latencies_ms: list[float] = []
    for case in dataset.cases:
        candidate_lists: dict[RetrievalDataPlane, list[EvidenceCandidate]] = {}
        for fixture in case.candidates:
            candidate = fixture.candidate()
            candidate_lists.setdefault(candidate.data_plane, []).append(candidate)
        candidates_by_plane = {
            plane: tuple(candidates) for plane, candidates in candidate_lists.items()
        }
        started = perf_counter_ns()
        items = fuse_candidates_rrf(
            candidates_by_plane=candidates_by_plane,
            query_family=case.query_family,
            final_k=policy.final_k,
        )
        if rerank and items:
            items = rerank_fused_lexical(
                query=case.query_text,
                items=items,
                final_k=policy.final_k,
            )
        latencies_ms.append((perf_counter_ns() - started) / 1_000_000.0)
        actual_abstain = not items
        if actual_abstain == case.expected_abstain:
            abstention_matches += 1
        ranks = {item.chunk_id: item.fusion_rank for item in items}
        if case.relevant_chunk_ids:
            found_ranks = [
                ranks[chunk_id] for chunk_id in case.relevant_chunk_ids if chunk_id in ranks
            ]
            reciprocal_ranks.append(1.0 / min(found_ranks) if found_ranks else 0.0)
            relevant_total += len(case.relevant_chunk_ids)
            relevant_found += len(found_ranks)
            if case.critical and (not found_ranks or min(found_ranks) != 1):
                critical_failures += 1
        elif case.critical and not actual_abstain:
            critical_failures += 1
    return RetrievalRegressionMetrics(
        evaluated_case_count=len(dataset.cases),
        mean_reciprocal_rank=sum(reciprocal_ranks) / len(reciprocal_ranks),
        recall_at_k=relevant_found / relevant_total if relevant_total else 1.0,
        abstention_accuracy=abstention_matches / len(dataset.cases),
        critical_failure_count=critical_failures,
        p95_latency_ms=_percentile_95(latencies_ms),
        peak_rss_mib=_peak_rss_mib(),
    )


def run_retrieval_promotion_gate(
    *,
    candidate_rerank: bool = True,
    dataset_path: Path | None = None,
    policy_path: Path | None = None,
    created_at: datetime | None = None,
) -> RetrievalPromotionReport:
    """Evaluate a ranking policy and reject harmful promotion deterministically."""
    dataset_file = dataset_path or default_retrieval_promotion_fixture_path()
    policy_file = policy_path or default_retrieval_promotion_policy_path()
    dataset = RetrievalRegressionDataset.model_validate(
        _load_json_model(dataset_file, RetrievalRegressionDataset)
    )
    policy = RetrievalPromotionPolicy.model_validate(
        _load_json_model(policy_file, RetrievalPromotionPolicy)
    )
    baseline = _evaluate(dataset, policy=policy, rerank=True)
    candidate = _evaluate(dataset, policy=policy, rerank=candidate_rerank)
    reasons: list[str] = []
    if candidate.critical_failure_count > policy.maximum_critical_failures:
        reasons.append("critical_failure_ceiling_exceeded")
    if candidate.mean_reciprocal_rank < policy.minimum_mean_reciprocal_rank:
        reasons.append("mean_reciprocal_rank_below_floor")
    if candidate.recall_at_k < policy.minimum_recall_at_k:
        reasons.append("recall_at_k_below_floor")
    if candidate.abstention_accuracy < policy.minimum_abstention_accuracy:
        reasons.append("abstention_accuracy_below_floor")
    if baseline.mean_reciprocal_rank - candidate.mean_reciprocal_rank > policy.maximum_mrr_drop:
        reasons.append("mean_reciprocal_rank_regressed")
    if baseline.recall_at_k - candidate.recall_at_k > policy.maximum_recall_drop:
        reasons.append("recall_at_k_regressed")
    if candidate.p95_latency_ms > policy.maximum_p95_latency_ms:
        reasons.append("p95_latency_ceiling_exceeded")
    if candidate.peak_rss_mib > policy.maximum_peak_rss_mib:
        reasons.append("peak_rss_ceiling_exceeded")
    rejected = bool(reasons)
    if not reasons:
        reasons.append("owner_sealed_holdout_required_for_production")
    return RetrievalPromotionReport(
        dataset_id=dataset.dataset_id,
        dataset_version=dataset.version,
        dataset_content_hash=sha256(dataset_file.read_bytes()).hexdigest(),
        policy_id=policy.policy_id,
        policy_version=policy.version,
        policy_content_hash=sha256(policy_file.read_bytes()).hexdigest(),
        candidate_policy_id=(
            policy.policy_id if candidate_rerank else "retrieval_policy:no_rerank_candidate_v1"
        ),
        baseline_metrics=baseline,
        candidate_metrics=candidate,
        outcome=(
            PromotionOutcome.REJECT if rejected else PromotionOutcome.CONTINUE_SHADOW_EVALUATION
        ),
        reasons=tuple(reasons),
        rollback_required=rejected,
        rollback_target=policy.rollback_target,
        authorizes_production=False,
        created_at=created_at or datetime.now(UTC),
    )


__all__ = [
    "RetrievalPromotionReport",
    "default_retrieval_promotion_fixture_path",
    "default_retrieval_promotion_policy_path",
    "run_retrieval_promotion_gate",
]
