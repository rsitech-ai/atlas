"""Strict workspace-scoped read projections for canonical subject dossiers."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from rsi_atlas_contracts import (
    AlertLifecycle,
    ArtifactCommandContext,
    MaterialityOutcome,
)
from rsi_atlas_research import WorkflowStep

_SUBJECT_PATTERN = r"^subject:[0-9a-f]{32}$"
_SOURCE_SUBJECT_PATTERN = r"^[a-z0-9][a-z0-9:_./-]{0,127}$"
_REPORT_PATTERN = r"^report:[0-9a-f]{64}$"
_ALERT_PATTERN = r"^alert:[0-9a-f]{64}$"
_RULE_PATTERN = r"^rule:[a-z0-9][a-z0-9._-]{0,63}$"
_CANONICAL_PATTERN = r"^canonical:[0-9a-f]{64}$"
_MAX_RECORDS = 200


class _ResearchQueryEvidence(Protocol):
    context: ArtifactCommandContext
    subject_ids: tuple[str, ...]
    document_version_ids: tuple[str, ...]


class _WorkflowCheckpointEvidence(Protocol):
    workflow_id: UUID
    query_id: UUID
    step: WorkflowStep
    report_id: str | None
    updated_at: datetime


class ResearchWorkflowEvidence(Protocol):
    checkpoint: _WorkflowCheckpointEvidence
    title: str
    query: _ResearchQueryEvidence | None


class AlertEvidence(Protocol):
    context: ArtifactCommandContext
    subject_id: str
    alert_id: str
    rule_id: str
    severity: MaterialityOutcome
    status: AlertLifecycle
    detected_at: datetime
    event_time: datetime
    change_summary: str
    affected_report_ids: tuple[str, ...]


class SubjectAlertBindingEvidence(Protocol):
    context: ArtifactCommandContext
    subject_id: str
    alert_id: str
    source_subject_id: str


class SubjectResearchProjection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = Field(default="1.0.0", pattern=r"^1\.0\.0$")
    context: ArtifactCommandContext
    subject_id: str = Field(pattern=_SUBJECT_PATTERN)
    workflow_id: UUID
    query_id: UUID
    title: str = Field(min_length=1, max_length=256)
    step: WorkflowStep
    report_id: str | None = Field(default=None, pattern=_REPORT_PATTERN)
    updated_at: datetime
    document_version_ids: tuple[str, ...] = Field(max_length=32)


class SubjectAlertProjection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = Field(default="1.0.0", pattern=r"^1\.0\.0$")
    context: ArtifactCommandContext
    subject_id: str = Field(pattern=_SUBJECT_PATTERN)
    source_subject_id: str = Field(pattern=_SOURCE_SUBJECT_PATTERN)
    alert_id: str = Field(pattern=_ALERT_PATTERN)
    rule_id: str = Field(pattern=_RULE_PATTERN)
    severity: MaterialityOutcome
    status: AlertLifecycle
    detected_at: datetime
    event_time: datetime
    change_summary: str = Field(min_length=1, max_length=512)
    affected_report_ids: tuple[str, ...] = Field(max_length=64)


def build_subject_research_projection(
    *,
    context: ArtifactCommandContext,
    subject_id: str,
    workflows: Iterable[ResearchWorkflowEvidence],
) -> tuple[SubjectResearchProjection, ...]:
    """Filter durable workflows by exact canonical subject identity."""

    command = ArtifactCommandContext.model_validate(context)
    records: list[SubjectResearchProjection] = []
    seen: set[UUID] = set()
    for workflow in workflows:
        query = workflow.query
        if query is None or subject_id not in query.subject_ids:
            continue
        if (
            query.context.tenant_id != command.tenant_id
            or query.context.workspace_id != command.workspace_id
        ):
            raise ValueError("research workflow has mismatched workspace context")
        checkpoint = workflow.checkpoint
        if checkpoint.workflow_id in seen:
            raise ValueError("research workflow identity is duplicated")
        seen.add(checkpoint.workflow_id)
        records.append(
            SubjectResearchProjection(
                context=command,
                subject_id=subject_id,
                workflow_id=checkpoint.workflow_id,
                query_id=checkpoint.query_id,
                title=workflow.title,
                step=checkpoint.step,
                report_id=checkpoint.report_id,
                updated_at=checkpoint.updated_at,
                document_version_ids=query.document_version_ids,
            )
        )
        if len(records) == _MAX_RECORDS:
            break
    return tuple(records)


def build_subject_alert_projection(
    *,
    context: ArtifactCommandContext,
    subject_id: str,
    bound_alerts: Iterable[tuple[SubjectAlertBindingEvidence, AlertEvidence]],
) -> tuple[SubjectAlertProjection, ...]:
    """Filter durable alerts by exact canonical subject identity."""

    command = ArtifactCommandContext.model_validate(context)
    records: list[SubjectAlertProjection] = []
    seen: set[str] = set()
    for binding, alert in bound_alerts:
        if binding.subject_id != subject_id:
            raise ValueError("alert binding has mismatched canonical subject")
        if (
            binding.context.tenant_id != command.tenant_id
            or binding.context.workspace_id != command.workspace_id
            or alert.context.tenant_id != command.tenant_id
            or alert.context.workspace_id != command.workspace_id
        ):
            raise ValueError("alert has mismatched workspace context")
        if binding.alert_id != alert.alert_id or binding.source_subject_id != alert.subject_id:
            raise ValueError("alert binding does not match source authority")
        if alert.alert_id in seen:
            raise ValueError("alert identity is duplicated")
        seen.add(alert.alert_id)
        records.append(
            SubjectAlertProjection(
                context=command,
                subject_id=subject_id,
                source_subject_id=binding.source_subject_id,
                alert_id=alert.alert_id,
                rule_id=alert.rule_id,
                severity=alert.severity,
                status=alert.status,
                detected_at=alert.detected_at,
                event_time=alert.event_time,
                change_summary=alert.change_summary,
                affected_report_ids=alert.affected_report_ids,
            )
        )
        if len(records) == _MAX_RECORDS:
            break
    return tuple(records)


__all__ = [
    "SubjectAlertProjection",
    "SubjectResearchProjection",
    "build_subject_alert_projection",
    "build_subject_research_projection",
]
