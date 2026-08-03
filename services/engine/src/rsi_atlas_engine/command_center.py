"""Authoritative read aggregation for the native Command Center."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Protocol

from rsi_atlas_contracts import (
    AlertLifecycle,
    AlertOverview,
    ArtifactCommandContext,
    CommandCenterOverview,
    MaterialityOutcome,
    ObservationQuality,
    OverviewDataState,
    ProviderQualityState,
    RegressionOverview,
    SourceOverview,
    WorkflowOverview,
)
from rsi_atlas_research import WorkflowStep


class _WorkflowCheckpointEvidence(Protocol):
    step: WorkflowStep
    updated_at: datetime


class WorkflowEvidence(Protocol):
    checkpoint: _WorkflowCheckpointEvidence


class _ObservationHeaderEvidence(Protocol):
    quality: ObservationQuality
    provider_quality: ProviderQualityState
    collected_time: datetime


class ObservationEvidence(Protocol):
    header: _ObservationHeaderEvidence


class AlertEvidence(Protocol):
    status: AlertLifecycle
    severity: MaterialityOutcome
    detected_at: datetime


_AWAITING_REVIEW_STEPS = frozenset(
    {WorkflowStep.AWAITING_HUMAN, WorkflowStep.REPAIR_REVIEW_REQUIRED}
)
_CLOSED_ALERT_STATES = frozenset(
    {AlertLifecycle.RESOLVED, AlertLifecycle.DISMISSED, AlertLifecycle.SUPERSEDED}
)
_UNAVAILABLE_PROVIDER_STATES = frozenset(
    {ProviderQualityState.UNAVAILABLE, ProviderQualityState.INVALID}
)
_HEALTHY_PROVIDER_STATES = frozenset(
    {ProviderQualityState.SINGLE_SOURCE, ProviderQualityState.CROSS_VERIFIED}
)
COMMAND_CENTER_VISIBLE_LIMIT = 200


def _state(total: int) -> OverviewDataState:
    return OverviewDataState.EMPTY if total == 0 else OverviewDataState.AVAILABLE


def build_command_center_overview(
    *,
    context: ArtifactCommandContext,
    workflows: Sequence[WorkflowEvidence],
    observations: Sequence[ObservationEvidence],
    alerts: Sequence[AlertEvidence],
    generated_at: datetime | None = None,
) -> CommandCenterOverview:
    """Build bounded disjoint counts without inventing missing authority."""

    now = generated_at or datetime.now(UTC)
    visible_workflows = workflows[:COMMAND_CENTER_VISIBLE_LIMIT]
    workflow_visible_count = len(visible_workflows)
    workflow_awaiting = sum(
        item.checkpoint.step in _AWAITING_REVIEW_STEPS for item in visible_workflows
    )
    workflow_completed = sum(
        item.checkpoint.step is WorkflowStep.COMPLETED for item in visible_workflows
    )
    workflow_failed = sum(
        item.checkpoint.step is WorkflowStep.ABORTED for item in visible_workflows
    )
    workflow_in_progress = (
        workflow_visible_count - workflow_awaiting - workflow_completed - workflow_failed
    )

    visible_observations = observations[:COMMAND_CENTER_VISIBLE_LIMIT]
    source_visible_count = len(visible_observations)
    source_stale = sum(
        item.header.quality is ObservationQuality.STALE for item in visible_observations
    )
    source_unavailable = sum(
        item.header.quality is not ObservationQuality.STALE
        and item.header.provider_quality in _UNAVAILABLE_PROVIDER_STATES
        for item in visible_observations
    )
    source_healthy = sum(
        item.header.quality is ObservationQuality.VALID
        and item.header.provider_quality in _HEALTHY_PROVIDER_STATES
        for item in visible_observations
    )
    source_degraded = source_visible_count - source_stale - source_unavailable - source_healthy

    visible_alerts = alerts[:COMMAND_CENTER_VISIBLE_LIMIT]
    alert_visible_count = len(visible_alerts)
    alert_resolved = sum(item.status in _CLOSED_ALERT_STATES for item in visible_alerts)
    alert_open = alert_visible_count - alert_resolved
    critical_open = sum(
        item.status not in _CLOSED_ALERT_STATES and item.severity is MaterialityOutcome.CRITICAL
        for item in visible_alerts
    )
    alerts_awaiting_review = sum(
        item.status is AlertLifecycle.AWAITING_REVIEW for item in visible_alerts
    )

    return CommandCenterOverview(
        context=context,
        generated_at=now,
        workflows=WorkflowOverview(
            state=_state(workflow_visible_count),
            visible_count=workflow_visible_count,
            has_more=len(workflows) > COMMAND_CENTER_VISIBLE_LIMIT,
            in_progress=workflow_in_progress,
            awaiting_review=workflow_awaiting,
            completed=workflow_completed,
            failed=workflow_failed,
            latest_updated_at=max(
                (item.checkpoint.updated_at for item in visible_workflows), default=None
            ),
        ),
        sources=SourceOverview(
            state=_state(source_visible_count),
            visible_count=source_visible_count,
            has_more=len(observations) > COMMAND_CENTER_VISIBLE_LIMIT,
            healthy=source_healthy,
            degraded=source_degraded,
            stale=source_stale,
            unavailable=source_unavailable,
            latest_collected_at=max(
                (item.header.collected_time for item in visible_observations), default=None
            ),
        ),
        alerts=AlertOverview(
            state=_state(alert_visible_count),
            visible_count=alert_visible_count,
            has_more=len(alerts) > COMMAND_CENTER_VISIBLE_LIMIT,
            open=alert_open,
            resolved=alert_resolved,
            critical_open=critical_open,
            awaiting_review=alerts_awaiting_review,
            latest_detected_at=max((item.detected_at for item in visible_alerts), default=None),
        ),
        regressions=RegressionOverview(
            state=OverviewDataState.UNAVAILABLE,
            passing_checks=None,
            failing_checks=None,
            latest_completed_at=None,
            summary="No durable production regression authority is configured.",
        ),
    )


__all__ = [
    "COMMAND_CENTER_VISIBLE_LIMIT",
    "AlertEvidence",
    "ObservationEvidence",
    "WorkflowEvidence",
    "build_command_center_overview",
]
