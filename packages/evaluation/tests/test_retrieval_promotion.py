"""Frozen labelled retrieval-promotion gate tests."""

from __future__ import annotations

from datetime import UTC, datetime

import rsi_atlas_evaluation as evaluation
from rsi_atlas_contracts import PromotionOutcome

NOW = datetime(2026, 8, 3, 12, 0, tzinfo=UTC)


def test_current_ranking_policy_passes_labelled_gate_without_authorizing_production() -> None:
    run_gate = getattr(evaluation, "run_retrieval_promotion_gate", None)
    assert run_gate is not None

    report = run_gate(created_at=NOW)

    assert report.outcome is PromotionOutcome.CONTINUE_SHADOW_EVALUATION
    assert report.authorizes_production is False
    assert report.candidate_metrics.critical_failure_count == 0
    assert report.candidate_metrics.mean_reciprocal_rank >= 0.95
    assert report.candidate_metrics.recall_at_k == 1.0
    assert report.rollback_required is False
    assert report.rollback_target == "retrieval_policy:lexical_overlap_rerank_v1"


def test_harmful_no_rerank_candidate_is_rejected_with_rollback() -> None:
    run_gate = getattr(evaluation, "run_retrieval_promotion_gate", None)
    assert run_gate is not None

    report = run_gate(candidate_rerank=False, created_at=NOW)

    assert report.outcome is PromotionOutcome.REJECT
    assert report.authorizes_production is False
    assert report.rollback_required is True
    assert "mean_reciprocal_rank_below_floor" in report.reasons
    assert report.candidate_metrics.mean_reciprocal_rank < 0.95


def test_retrieval_promotion_fixture_and_policy_are_content_addressed() -> None:
    dataset_path = getattr(evaluation, "default_retrieval_promotion_fixture_path", None)
    policy_path = getattr(evaluation, "default_retrieval_promotion_policy_path", None)
    run_gate = getattr(evaluation, "run_retrieval_promotion_gate", None)
    assert dataset_path is not None
    assert policy_path is not None
    assert run_gate is not None

    report = run_gate(created_at=NOW)

    assert dataset_path().is_file()
    assert policy_path().is_file()
    assert len(report.dataset_content_hash) == 64
    assert len(report.policy_content_hash) == 64
    assert report.dataset_id == "retrieval-promotion-v1"
    assert report.policy_id == "retrieval_policy:lexical_overlap_rerank_v1"
