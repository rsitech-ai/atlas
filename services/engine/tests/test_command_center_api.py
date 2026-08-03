from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

from fastapi.testclient import TestClient
from rsi_atlas_contracts import (
    AlertLifecycle,
    ArtifactCommandContext,
    MaterialityOutcome,
    ObservationQuality,
    ProviderQualityState,
)
from rsi_atlas_engine.api import create_app
from rsi_atlas_research import WorkflowStep

TENANT_ID = UUID("00000000-0000-4000-8000-000000000001")
WORKSPACE_ID = UUID("00000000-0000-4000-8000-000000000002")
ACTOR_ID = UUID("00000000-0000-4000-8000-000000000003")
TRACE_ID = UUID("00000000-0000-4000-8000-000000000004")
NOW = datetime.now(UTC) - timedelta(minutes=1)


def _headers() -> dict[str, str]:
    return {
        "x-rsi-tenant-id": str(TENANT_ID),
        "x-rsi-actor-id": str(ACTOR_ID),
        "x-rsi-trace-id": str(TRACE_ID),
    }


def _assert_context(context: ArtifactCommandContext) -> None:
    assert context.tenant_id == TENANT_ID
    assert context.workspace_id == WORKSPACE_ID
    assert context.actor_id == ACTOR_ID
    assert context.trace_id == TRACE_ID


class ResearchStub:
    def list_workflows(self, *, context: ArtifactCommandContext, limit: int) -> list[object]:
        _assert_context(context)
        assert limit == 201
        return [
            SimpleNamespace(
                checkpoint=SimpleNamespace(
                    step=WorkflowStep.AWAITING_HUMAN,
                    updated_at=NOW,
                )
            )
        ]


class CollectorStub:
    def list_recent_observations(
        self,
        *,
        context: ArtifactCommandContext,
        limit: int,
    ) -> list[object]:
        _assert_context(context)
        assert limit == 201
        return [
            SimpleNamespace(
                header=SimpleNamespace(
                    quality=ObservationQuality.VALID,
                    provider_quality=ProviderQualityState.CROSS_VERIFIED,
                    collected_time=NOW,
                )
            )
        ]


class MonitoringStub:
    def list_alerts(self, *, context: ArtifactCommandContext, limit: int) -> list[object]:
        _assert_context(context)
        assert limit == 201
        return [
            SimpleNamespace(
                status=AlertLifecycle.DETECTED,
                severity=MaterialityOutcome.CRITICAL,
                detected_at=NOW,
            )
        ]


def test_command_center_returns_strict_workspace_scoped_overview() -> None:
    client = TestClient(
        create_app(
            research_service=ResearchStub(),  # type: ignore[arg-type]
            collector_service=CollectorStub(),  # type: ignore[arg-type]
            monitoring_service=MonitoringStub(),  # type: ignore[arg-type]
        )
    )

    response = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/command-center",
        headers=_headers(),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["schema_version"] == "1.0.0"
    assert body["context"] == {
        "tenant_id": str(TENANT_ID),
        "workspace_id": str(WORKSPACE_ID),
        "actor_id": str(ACTOR_ID),
        "trace_id": str(TRACE_ID),
    }
    assert body["workflows"]["awaiting_review"] == 1
    assert body["workflows"]["visible_count"] == 1
    assert body["workflows"]["has_more"] is False
    assert body["sources"]["healthy"] == 1
    assert body["alerts"]["critical_open"] == 1
    assert body["regressions"] == {
        "state": "unavailable",
        "passing_checks": None,
        "failing_checks": None,
        "latest_completed_at": None,
        "summary": "No durable production regression authority is configured.",
    }


def test_command_center_dependency_failure_is_sanitized() -> None:
    class FailingResearch:
        def list_workflows(self, **_kwargs: object) -> list[object]:
            raise RuntimeError("private database path")

    client = TestClient(
        create_app(
            research_service=FailingResearch(),  # type: ignore[arg-type]
            collector_service=CollectorStub(),  # type: ignore[arg-type]
            monitoring_service=MonitoringStub(),  # type: ignore[arg-type]
        )
    )

    response = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/command-center",
        headers=_headers(),
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Command Center workspace evidence is temporarily unavailable."
    }
