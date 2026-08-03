from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import UUID

from rsi_atlas_contracts import (
    AlertLifecycle,
    ArtifactCommandContext,
    MaterialityOutcome,
    ObservationQuality,
    OverviewDataState,
    ProviderQualityState,
)
from rsi_atlas_engine.command_center import build_command_center_overview
from rsi_atlas_research import WorkflowStep

NOW = datetime(2026, 8, 3, 16, 0, tzinfo=UTC)
CONTEXT = ArtifactCommandContext(
    tenant_id=UUID("11111111-1111-4111-8111-111111111111"),
    workspace_id=UUID("22222222-2222-4222-8222-222222222222"),
    actor_id=UUID("33333333-3333-4333-8333-333333333333"),
    trace_id=UUID("44444444-4444-4444-8444-444444444444"),
)


def _workflow(step: WorkflowStep, minutes: int) -> Any:
    return SimpleNamespace(
        checkpoint=SimpleNamespace(step=step, updated_at=NOW - timedelta(minutes=minutes))
    )


def _observation(
    quality: ObservationQuality,
    provider_quality: ProviderQualityState,
    minutes: int,
) -> Any:
    return SimpleNamespace(
        header=SimpleNamespace(
            quality=quality,
            provider_quality=provider_quality,
            collected_time=NOW - timedelta(minutes=minutes),
        )
    )


def _alert(
    status: AlertLifecycle,
    severity: MaterialityOutcome,
    minutes: int,
) -> Any:
    return SimpleNamespace(
        status=status,
        severity=severity,
        detected_at=NOW - timedelta(minutes=minutes),
    )


def test_overview_classifies_disjoint_workspace_evidence() -> None:
    overview = build_command_center_overview(
        context=CONTEXT,
        workflows=(
            _workflow(WorkflowStep.PLANNED, 5),
            _workflow(WorkflowStep.AWAITING_HUMAN, 4),
            _workflow(WorkflowStep.REPAIR_REVIEW_REQUIRED, 3),
            _workflow(WorkflowStep.COMPLETED, 2),
            _workflow(WorkflowStep.ABORTED, 1),
        ),
        observations=(
            _observation(ObservationQuality.VALID, ProviderQualityState.SINGLE_SOURCE, 4),
            _observation(ObservationQuality.CONFLICTED, ProviderQualityState.CONFLICTED, 3),
            _observation(ObservationQuality.STALE, ProviderQualityState.SINGLE_SOURCE, 2),
            _observation(ObservationQuality.VALID, ProviderQualityState.UNAVAILABLE, 1),
        ),
        alerts=(
            _alert(AlertLifecycle.DETECTED, MaterialityOutcome.CRITICAL, 3),
            _alert(AlertLifecycle.AWAITING_REVIEW, MaterialityOutcome.HIGH, 2),
            _alert(AlertLifecycle.RESOLVED, MaterialityOutcome.MEDIUM, 1),
        ),
        generated_at=NOW,
    )

    assert overview.context == CONTEXT
    assert overview.workflows.model_dump(exclude={"latest_updated_at"}) == {
        "state": OverviewDataState.AVAILABLE,
        "visible_count": 5,
        "has_more": False,
        "in_progress": 1,
        "awaiting_review": 2,
        "completed": 1,
        "failed": 1,
    }
    assert overview.sources.model_dump(exclude={"latest_collected_at"}) == {
        "state": OverviewDataState.AVAILABLE,
        "visible_count": 4,
        "has_more": False,
        "healthy": 1,
        "degraded": 1,
        "stale": 1,
        "unavailable": 1,
    }
    assert overview.alerts.model_dump(exclude={"latest_detected_at"}) == {
        "state": OverviewDataState.AVAILABLE,
        "visible_count": 3,
        "has_more": False,
        "open": 2,
        "resolved": 1,
        "critical_open": 1,
        "awaiting_review": 1,
    }
    assert overview.regressions.state is OverviewDataState.UNAVAILABLE
    assert overview.regressions.passing_checks is None


def test_overview_uses_explicit_empty_and_unavailable_states() -> None:
    overview = build_command_center_overview(
        context=CONTEXT,
        workflows=(),
        observations=(),
        alerts=(),
        generated_at=NOW,
    )

    assert overview.workflows.state is OverviewDataState.EMPTY
    assert overview.sources.state is OverviewDataState.EMPTY
    assert overview.alerts.state is OverviewDataState.EMPTY
    assert overview.workflows.latest_updated_at is None
    assert overview.sources.latest_collected_at is None
    assert overview.alerts.latest_detected_at is None
    assert (
        overview.regressions.summary == "No durable production regression authority is configured."
    )


def test_overview_caps_visible_evidence_and_reports_more() -> None:
    workflows = tuple(_workflow(WorkflowStep.PLANNED, minutes) for minutes in range(201))

    overview = build_command_center_overview(
        context=CONTEXT,
        workflows=workflows,
        observations=(),
        alerts=(),
        generated_at=NOW,
    )

    assert overview.workflows.visible_count == 200
    assert overview.workflows.in_progress == 200
    assert overview.workflows.has_more is True
    assert overview.workflows.latest_updated_at == NOW
