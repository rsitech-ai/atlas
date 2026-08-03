from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError
from rsi_atlas_contracts import (
    AlertOverview,
    ArtifactCommandContext,
    CommandCenterOverview,
    OverviewDataState,
    RegressionOverview,
    SourceOverview,
    WorkflowOverview,
)

NOW = datetime(2026, 8, 3, 16, 0, tzinfo=UTC)
CONTEXT = ArtifactCommandContext(
    tenant_id=UUID("11111111-1111-4111-8111-111111111111"),
    workspace_id=UUID("22222222-2222-4222-8222-222222222222"),
    actor_id=UUID("33333333-3333-4333-8333-333333333333"),
    trace_id=UUID("44444444-4444-4444-8444-444444444444"),
)


def test_command_center_overview_accepts_disjoint_authoritative_counts() -> None:
    overview = CommandCenterOverview(
        context=CONTEXT,
        generated_at=NOW,
        workflows=WorkflowOverview(
            state=OverviewDataState.AVAILABLE,
            visible_count=5,
            has_more=False,
            in_progress=1,
            awaiting_review=2,
            completed=1,
            failed=1,
            latest_updated_at=NOW,
        ),
        sources=SourceOverview(
            state=OverviewDataState.AVAILABLE,
            visible_count=4,
            has_more=False,
            healthy=1,
            degraded=1,
            stale=1,
            unavailable=1,
            latest_collected_at=NOW,
        ),
        alerts=AlertOverview(
            state=OverviewDataState.AVAILABLE,
            visible_count=3,
            has_more=False,
            open=2,
            resolved=1,
            critical_open=1,
            awaiting_review=1,
            latest_detected_at=NOW,
        ),
        regressions=RegressionOverview(
            state=OverviewDataState.UNAVAILABLE,
            passing_checks=None,
            failing_checks=None,
            latest_completed_at=None,
            summary="No durable production regression authority is configured.",
        ),
    )

    assert overview.schema_version == "1.0.0"
    assert overview.workflows.visible_count == 5
    assert overview.regressions.state is OverviewDataState.UNAVAILABLE


@pytest.mark.parametrize(
    ("summary", "updates"),
    [
        (
            "workflow",
            {
                "state": OverviewDataState.AVAILABLE,
                "visible_count": 1,
                "has_more": False,
                "in_progress": 1,
                "awaiting_review": 1,
                "completed": 0,
                "failed": 0,
                "latest_updated_at": NOW,
            },
        ),
        (
            "source",
            {
                "state": OverviewDataState.EMPTY,
                "visible_count": 1,
                "has_more": False,
                "healthy": 1,
                "degraded": 0,
                "stale": 0,
                "unavailable": 0,
                "latest_collected_at": NOW,
            },
        ),
        (
            "alert",
            {
                "state": OverviewDataState.AVAILABLE,
                "visible_count": 1,
                "has_more": False,
                "open": 0,
                "resolved": 0,
                "critical_open": 1,
                "awaiting_review": 0,
                "latest_detected_at": NOW,
            },
        ),
    ],
)
def test_count_summaries_reject_inconsistent_state_or_totals(
    summary: str, updates: dict[str, object]
) -> None:
    model = {
        "workflow": WorkflowOverview,
        "source": SourceOverview,
        "alert": AlertOverview,
    }[summary]
    with pytest.raises(ValidationError):
        model.model_validate(updates)


def test_regression_summary_fails_closed_without_complete_run_evidence() -> None:
    with pytest.raises(ValidationError):
        RegressionOverview(
            state=OverviewDataState.AVAILABLE,
            passing_checks=5,
            failing_checks=None,
            latest_completed_at=NOW,
            summary="Incomplete counts.",
        )


def test_more_flag_requires_a_full_visible_window() -> None:
    with pytest.raises(ValidationError):
        WorkflowOverview(
            state=OverviewDataState.AVAILABLE,
            visible_count=1,
            has_more=True,
            in_progress=1,
            awaiting_review=0,
            completed=0,
            failed=0,
            latest_updated_at=NOW,
        )

    with pytest.raises(ValidationError):
        RegressionOverview(
            state=OverviewDataState.UNAVAILABLE,
            passing_checks=0,
            failing_checks=0,
            latest_completed_at=None,
            summary="Counts cannot accompany unavailable state.",
        )


def test_overview_rejects_unknown_fields_and_naive_times() -> None:
    with pytest.raises(ValidationError):
        WorkflowOverview(
            state=OverviewDataState.EMPTY,
            visible_count=0,
            has_more=False,
            in_progress=0,
            awaiting_review=0,
            completed=0,
            failed=0,
            latest_updated_at=None,
            surprise=True,  # type: ignore[call-arg]
        )

    with pytest.raises(ValidationError):
        CommandCenterOverview.model_validate(
            {
                "context": CONTEXT.model_dump(mode="json"),
                "generated_at": "2026-08-03T16:00:00",
                "workflows": {
                    "state": "empty",
                    "visible_count": 0,
                    "has_more": False,
                    "in_progress": 0,
                    "awaiting_review": 0,
                    "completed": 0,
                    "failed": 0,
                    "latest_updated_at": None,
                },
                "sources": {
                    "state": "empty",
                    "visible_count": 0,
                    "has_more": False,
                    "healthy": 0,
                    "degraded": 0,
                    "stale": 0,
                    "unavailable": 0,
                    "latest_collected_at": None,
                },
                "alerts": {
                    "state": "empty",
                    "visible_count": 0,
                    "has_more": False,
                    "open": 0,
                    "resolved": 0,
                    "critical_open": 0,
                    "awaiting_review": 0,
                    "latest_detected_at": None,
                },
                "regressions": {
                    "state": "unavailable",
                    "passing_checks": None,
                    "failing_checks": None,
                    "latest_completed_at": None,
                    "summary": "No durable production regression authority is configured.",
                },
            }
        )
