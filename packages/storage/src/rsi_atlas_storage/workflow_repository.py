"""Postgres-durable research workflow checkpoint + artifact rehydration."""

from __future__ import annotations

import re
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb
from rsi_atlas_contracts import ArtifactCommandContext

from rsi_atlas_storage.database import PostgresDatabase


class WorkflowRepository:
    """Upsert checkpoints and intermediate payloads for interrupt/resume."""

    def __init__(self, database: PostgresDatabase) -> None:
        self._database = database

    def save_attempt(
        self,
        *,
        context: ArtifactCommandContext,
        workflow_id: UUID,
        query_id: UUID,
        step: str,
        updated_at: Any,
        checkpoint: dict[str, Any],
        title: str = "",
        detail: str = "",
        run_id: str | None = None,
        packet_id: str | None = None,
        finding_task_id: str | None = None,
        report_id: str | None = None,
        repair_task_id: str | None = None,
        repair_revalidation_id: str | None = None,
        numerical_validation_id: str | None = None,
        citation_validation_id: str | None = None,
        lineage_validation_id: str | None = None,
        query_payload: dict[str, Any] | None = None,
        packet_payload: dict[str, Any] | None = None,
        finding_payload: dict[str, Any] | None = None,
        report_payload: dict[str, Any] | None = None,
        numerical_validation_payload: dict[str, Any] | None = None,
        citation_validation_payload: dict[str, Any] | None = None,
        lineage_validation_payload: dict[str, Any] | None = None,
    ) -> None:
        command = ArtifactCommandContext.model_validate(context)
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO atlas_research.research_workflow_attempts (
                    tenant_id, workspace_id, workflow_id, query_id, step,
                    run_id, packet_id, finding_task_id, report_id, detail, title,
                    checkpoint, query_payload, packet_payload, finding_payload,
                    report_payload, numerical_validation_id,
                    numerical_validation_payload, citation_validation_id,
                    citation_validation_payload, lineage_validation_id,
                    lineage_validation_payload, repair_task_id,
                    repair_revalidation_id, updated_at
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s
                )
                ON CONFLICT (tenant_id, workspace_id, workflow_id) DO UPDATE SET
                    query_id = EXCLUDED.query_id,
                    step = EXCLUDED.step,
                    run_id = EXCLUDED.run_id,
                    packet_id = EXCLUDED.packet_id,
                    finding_task_id = EXCLUDED.finding_task_id,
                    report_id = EXCLUDED.report_id,
                    detail = EXCLUDED.detail,
                    title = EXCLUDED.title,
                    checkpoint = EXCLUDED.checkpoint,
                    query_payload = COALESCE(
                        EXCLUDED.query_payload,
                        atlas_research.research_workflow_attempts.query_payload
                    ),
                    packet_payload = COALESCE(
                        EXCLUDED.packet_payload,
                        atlas_research.research_workflow_attempts.packet_payload
                    ),
                    finding_payload = COALESCE(
                        EXCLUDED.finding_payload,
                        atlas_research.research_workflow_attempts.finding_payload
                    ),
                    report_payload = CASE
                        WHEN EXCLUDED.repair_task_id IS NOT NULL THEN EXCLUDED.report_payload
                        ELSE COALESCE(
                            EXCLUDED.report_payload,
                            atlas_research.research_workflow_attempts.report_payload
                        )
                    END,
                    numerical_validation_id = CASE
                        WHEN EXCLUDED.repair_task_id IS NOT NULL
                            THEN EXCLUDED.numerical_validation_id
                        ELSE COALESCE(
                            EXCLUDED.numerical_validation_id,
                            atlas_research.research_workflow_attempts.numerical_validation_id
                        )
                    END,
                    numerical_validation_payload = CASE
                        WHEN EXCLUDED.repair_task_id IS NOT NULL
                            THEN EXCLUDED.numerical_validation_payload
                        ELSE COALESCE(
                            EXCLUDED.numerical_validation_payload,
                            atlas_research.research_workflow_attempts.numerical_validation_payload
                        )
                    END,
                    citation_validation_id = CASE
                        WHEN EXCLUDED.repair_task_id IS NOT NULL
                            THEN EXCLUDED.citation_validation_id
                        ELSE COALESCE(
                            EXCLUDED.citation_validation_id,
                            atlas_research.research_workflow_attempts.citation_validation_id
                        )
                    END,
                    citation_validation_payload = CASE
                        WHEN EXCLUDED.repair_task_id IS NOT NULL
                            THEN EXCLUDED.citation_validation_payload
                        ELSE COALESCE(
                            EXCLUDED.citation_validation_payload,
                            atlas_research.research_workflow_attempts.citation_validation_payload
                        )
                    END,
                    lineage_validation_id = CASE
                        WHEN EXCLUDED.repair_task_id IS NOT NULL THEN EXCLUDED.lineage_validation_id
                        ELSE COALESCE(
                            EXCLUDED.lineage_validation_id,
                            atlas_research.research_workflow_attempts.lineage_validation_id
                        )
                    END,
                    lineage_validation_payload = CASE
                        WHEN EXCLUDED.repair_task_id IS NOT NULL
                            THEN EXCLUDED.lineage_validation_payload
                        ELSE COALESCE(
                            EXCLUDED.lineage_validation_payload,
                            atlas_research.research_workflow_attempts.lineage_validation_payload
                        )
                    END,
                    repair_task_id = EXCLUDED.repair_task_id,
                    repair_revalidation_id = EXCLUDED.repair_revalidation_id,
                    updated_at = EXCLUDED.updated_at
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    workflow_id,
                    query_id,
                    step,
                    run_id,
                    packet_id,
                    finding_task_id,
                    report_id,
                    detail,
                    title,
                    Jsonb(checkpoint),
                    Jsonb(query_payload) if query_payload is not None else None,
                    Jsonb(packet_payload) if packet_payload is not None else None,
                    Jsonb(finding_payload) if finding_payload is not None else None,
                    Jsonb(report_payload) if report_payload is not None else None,
                    numerical_validation_id,
                    (
                        Jsonb(numerical_validation_payload)
                        if numerical_validation_payload is not None
                        else None
                    ),
                    citation_validation_id,
                    (
                        Jsonb(citation_validation_payload)
                        if citation_validation_payload is not None
                        else None
                    ),
                    lineage_validation_id,
                    (
                        Jsonb(lineage_validation_payload)
                        if lineage_validation_payload is not None
                        else None
                    ),
                    repair_task_id,
                    repair_revalidation_id,
                    updated_at,
                ),
            )
            connection.commit()

    def get_attempt(
        self, *, context: ArtifactCommandContext, workflow_id: UUID
    ) -> dict[str, Any] | None:
        command = ArtifactCommandContext.model_validate(context)
        row = self._database.fetch_one(
            """
            SELECT workflow_id, query_id, step, run_id, packet_id, finding_task_id,
                   report_id, detail, title, checkpoint, query_payload, packet_payload,
                   finding_payload, report_payload, numerical_validation_id,
                   numerical_validation_payload, citation_validation_id,
                   citation_validation_payload, lineage_validation_id,
                   lineage_validation_payload, repair_task_id,
                   repair_revalidation_id, updated_at
            FROM atlas_research.research_workflow_attempts
            WHERE tenant_id = %s AND workspace_id = %s AND workflow_id = %s
            """,
            (command.tenant_id, command.workspace_id, workflow_id),
        )
        if row is None:
            return None
        return {
            "workflow_id": row[0],
            "query_id": row[1],
            "step": row[2],
            "run_id": row[3],
            "packet_id": row[4],
            "finding_task_id": row[5],
            "report_id": row[6],
            "detail": row[7],
            "title": row[8],
            "checkpoint": dict(row[9]),
            "query_payload": dict(row[10]) if row[10] is not None else None,
            "packet_payload": dict(row[11]) if row[11] is not None else None,
            "finding_payload": dict(row[12]) if row[12] is not None else None,
            "report_payload": dict(row[13]) if row[13] is not None else None,
            "numerical_validation_id": row[14],
            "numerical_validation_payload": dict(row[15]) if row[15] is not None else None,
            "citation_validation_id": row[16],
            "citation_validation_payload": dict(row[17]) if row[17] is not None else None,
            "lineage_validation_id": row[18],
            "lineage_validation_payload": dict(row[19]) if row[19] is not None else None,
            "repair_task_id": row[20],
            "repair_revalidation_id": row[21],
            "updated_at": row[22],
        }

    def list_attempts(
        self,
        *,
        context: ArtifactCommandContext,
        limit: int = 50,
        subject_id: str | None = None,
    ) -> list[dict[str, Any]]:
        command = ArtifactCommandContext.model_validate(context)
        bound = max(1, min(limit, 201))
        if subject_id is not None and re.fullmatch(r"subject:[0-9a-f]{32}", subject_id) is None:
            raise ValueError("subject_id is invalid")
        if subject_id is None:
            query = """
                SELECT workflow_id, query_id, step, run_id, packet_id, finding_task_id,
                       report_id, detail, title, checkpoint, query_payload, updated_at
                FROM atlas_research.research_workflow_attempts
                WHERE tenant_id = %s AND workspace_id = %s
                ORDER BY updated_at DESC
                LIMIT %s
                """
            parameters: tuple[object, ...] = (
                command.tenant_id,
                command.workspace_id,
                bound,
            )
        else:
            query = """
                SELECT workflow_id, query_id, step, run_id, packet_id, finding_task_id,
                       report_id, detail, title, checkpoint, query_payload, updated_at
                FROM atlas_research.research_workflow_attempts
                WHERE tenant_id = %s AND workspace_id = %s
                  AND query_payload @> %s
                ORDER BY updated_at DESC
                LIMIT %s
                """
            parameters = (
                command.tenant_id,
                command.workspace_id,
                Jsonb({"subject_ids": [subject_id]}),
                bound,
            )
        with self._database.connect(autocommit=True) as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [
            {
                "workflow_id": row[0],
                "query_id": row[1],
                "step": row[2],
                "run_id": row[3],
                "packet_id": row[4],
                "finding_task_id": row[5],
                "report_id": row[6],
                "detail": row[7],
                "title": row[8],
                "checkpoint": dict(row[9]),
                "query_payload": dict(row[10]) if row[10] is not None else None,
                "updated_at": row[11],
            }
            for row in rows
        ]

    def list_subject_report_authority(
        self,
        *,
        context: ArtifactCommandContext,
        subject_id: str,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """List current workflow report graphs and their one immutable review."""

        command = ArtifactCommandContext.model_validate(context)
        if re.fullmatch(r"subject:[0-9a-f]{32}", subject_id) is None:
            raise ValueError("subject_id is invalid")
        bound = max(1, min(limit, 201))
        with self._database.connect(autocommit=True) as connection:
            rows = connection.execute(
                """
                SELECT attempts.workflow_id, attempts.checkpoint,
                       attempts.query_payload, attempts.finding_payload,
                       attempts.report_payload,
                       reviews.payload, attempts.updated_at
                FROM atlas_research.research_workflow_attempts AS attempts
                LEFT JOIN atlas_research.review_decisions AS reviews
                  ON reviews.tenant_id = attempts.tenant_id
                 AND reviews.workspace_id = attempts.workspace_id
                 AND reviews.report_id = attempts.report_id
                WHERE attempts.tenant_id = %s
                  AND attempts.workspace_id = %s
                  AND attempts.query_payload @> %s
                  AND attempts.report_payload IS NOT NULL
                ORDER BY attempts.updated_at DESC
                LIMIT %s
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    Jsonb({"subject_ids": [subject_id]}),
                    bound,
                ),
            ).fetchall()
        return [
            {
                "workflow_id": row[0],
                "checkpoint": dict(row[1]),
                "query_payload": dict(row[2]),
                "finding_payload": dict(row[3]),
                "report_payload": dict(row[4]),
                "review_payload": dict(row[5]) if row[5] is not None else None,
                "updated_at": row[6],
            }
            for row in rows
        ]


__all__ = ["WorkflowRepository"]
