"""Hybrid retrieval over active Phase 2D publications."""

from rsi_atlas_retrieval.fusion import FUSION_CONFIGURATION_HASH, fuse_candidates_rrf
from rsi_atlas_retrieval.injection_suite import INJECTION_PROBES, run_injection_suite
from rsi_atlas_retrieval.packet import (
    CONTEXT_POLICY_HASH,
    DenseQueryUnavailable,
    HybridRetrievalService,
    RetrievalReplayMismatchError,
    RetrievalServiceError,
    compare_retrieval_snapshot_without_rerank,
    recompute_retrieval_snapshot,
)
from rsi_atlas_retrieval.rerank import RERANK_CONFIGURATION_HASH, rerank_fused_lexical
from rsi_atlas_retrieval.search import HybridCandidateGenerator

__all__ = [
    "CONTEXT_POLICY_HASH",
    "FUSION_CONFIGURATION_HASH",
    "INJECTION_PROBES",
    "RERANK_CONFIGURATION_HASH",
    "DenseQueryUnavailable",
    "HybridCandidateGenerator",
    "HybridRetrievalService",
    "RetrievalReplayMismatchError",
    "RetrievalServiceError",
    "compare_retrieval_snapshot_without_rerank",
    "fuse_candidates_rrf",
    "recompute_retrieval_snapshot",
    "rerank_fused_lexical",
    "run_injection_suite",
]
