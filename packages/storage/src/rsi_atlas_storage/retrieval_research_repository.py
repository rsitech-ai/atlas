"""Persist research runs, report drafts, and immutable review decisions."""

from __future__ import annotations

from json import dumps
from typing import Any

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from rsi_atlas_contracts import (
    ArtifactCommandContext,
    EvidencePacket,
    ReportDraft,
    RetrievalAbstention,
    RetrievalExecutionSnapshot,
    ReviewDecision,
)

from rsi_atlas_storage.database import PostgresDatabase


class ReviewDecisionConflictError(RuntimeError):
    """A report already has a different immutable review decision."""


class RetrievalRunIntegrityError(RuntimeError):
    """Stored retrieval evidence failed exact-replay validation."""


class RetrievalRunConflictError(RuntimeError):
    """A deterministic run identity already stores a different result."""


class RetrievalResearchRepository:
    """Append-oriented persistence for Phase 3 research artifacts."""

    def __init__(self, database: PostgresDatabase) -> None:
        self._database = database

    def save_run(
        self,
        *,
        context: ArtifactCommandContext,
        snapshot: RetrievalExecutionSnapshot,
    ) -> None:
        command = ArtifactCommandContext.model_validate(context)
        try:
            frozen = RetrievalExecutionSnapshot.model_validate(snapshot)
        except ValueError as error:
            raise RetrievalRunIntegrityError("retrieval snapshot is invalid") from error
        query_context = frozen.query.context
        if (
            query_context.tenant_id != command.tenant_id
            or query_context.workspace_id != command.workspace_id
        ):
            raise RetrievalRunIntegrityError("snapshot context does not match command context")
        result = frozen.result
        payload = result.model_dump(mode="json")
        snapshot_payload = frozen.model_dump(mode="json")
        inserted = False
        with self._database.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO atlas_research.research_runs (
                    tenant_id, workspace_id, run_id, query_id, outcome,
                    plan_hash, cutoff_hash, payload, recorded_at,
                    snapshot_hash, snapshot_payload
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (tenant_id, workspace_id, run_id) DO NOTHING
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    result.run_id,
                    result.query_id,
                    result.outcome.value,
                    result.plan_hash,
                    result.cutoff.manifest_hash,
                    Jsonb(payload),
                    result.recorded_at,
                    frozen.snapshot_hash,
                    Jsonb(snapshot_payload),
                ),
            )
            inserted = cursor.rowcount == 1
            connection.commit()
        if inserted:
            return
        existing = self.replay_snapshot(context=command, run_id=result.run_id)
        if existing == frozen:
            return
        raise RetrievalRunConflictError(
            "retrieval run already stores a different immutable snapshot"
        )

    def get_run(self, *, context: ArtifactCommandContext, run_id: str) -> dict[str, Any] | None:
        command = ArtifactCommandContext.model_validate(context)
        row = self._database.fetch_one(
            """
            SELECT payload
            FROM atlas_research.research_runs
            WHERE tenant_id = %s AND workspace_id = %s AND run_id = %s
            """,
            (command.tenant_id, command.workspace_id, run_id),
        )
        if row is None:
            return None
        return dict(row[0])

    def replay_exact(
        self,
        *,
        context: ArtifactCommandContext,
        run_id: str,
    ) -> EvidencePacket | RetrievalAbstention | None:
        command = ArtifactCommandContext.model_validate(context)
        row = self._database.fetch_one(
            """
            SELECT query_id, outcome, plan_hash, cutoff_hash, recorded_at, payload
            FROM atlas_research.research_runs
            WHERE tenant_id = %s AND workspace_id = %s AND run_id = %s
            """,
            (command.tenant_id, command.workspace_id, run_id),
        )
        if row is None:
            return None
        payload = dict(row[5])
        try:
            outcome = payload.get("outcome")
            if outcome == "packet":
                result: EvidencePacket | RetrievalAbstention = EvidencePacket.model_validate_json(
                    dumps(payload)
                )
            elif outcome == "abstain":
                result = RetrievalAbstention.model_validate_json(dumps(payload))
            else:
                raise ValueError("stored retrieval outcome is invalid")
        except (TypeError, ValueError) as error:
            raise RetrievalRunIntegrityError("stored retrieval run is invalid") from error
        if result.run_id != run_id:
            raise RetrievalRunIntegrityError("stored retrieval run identity mismatch")
        metadata_matches = (
            result.query_id == row[0]
            and result.outcome.value == row[1]
            and result.plan_hash == row[2]
            and result.cutoff.manifest_hash == row[3]
            and result.recorded_at == row[4]
        )
        if not metadata_matches:
            raise RetrievalRunIntegrityError("stored retrieval run metadata mismatch")
        return result

    def replay_snapshot(
        self,
        *,
        context: ArtifactCommandContext,
        run_id: str,
    ) -> RetrievalExecutionSnapshot | None:
        command = ArtifactCommandContext.model_validate(context)
        row = self._database.fetch_one(
            """
            SELECT query_id, outcome, plan_hash, cutoff_hash, recorded_at,
                   payload, snapshot_hash, snapshot_payload
            FROM atlas_research.research_runs
            WHERE tenant_id = %s AND workspace_id = %s AND run_id = %s
            """,
            (command.tenant_id, command.workspace_id, run_id),
        )
        if row is None:
            return None
        if row[6] is None or row[7] is None:
            raise RetrievalRunIntegrityError("stored retrieval run has no frozen snapshot")
        try:
            frozen = RetrievalExecutionSnapshot.model_validate_json(dumps(dict(row[7])))
        except (TypeError, ValueError) as error:
            raise RetrievalRunIntegrityError("stored retrieval snapshot is invalid") from error
        result = frozen.result
        metadata_matches = (
            frozen.snapshot_hash == row[6]
            and result.run_id == run_id
            and result.query_id == row[0]
            and result.outcome.value == row[1]
            and result.plan_hash == row[2]
            and result.cutoff.manifest_hash == row[3]
            and result.recorded_at == row[4]
            and result.model_dump(mode="json") == dict(row[5])
            and frozen.query.context.tenant_id == command.tenant_id
            and frozen.query.context.workspace_id == command.workspace_id
        )
        if not metadata_matches:
            raise RetrievalRunIntegrityError("stored retrieval snapshot metadata mismatch")
        return frozen

    def save_report(self, *, context: ArtifactCommandContext, report: ReportDraft) -> None:
        command = ArtifactCommandContext.model_validate(context)
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO atlas_research.report_drafts (
                    tenant_id, workspace_id, report_id, run_id, version, payload, recorded_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (tenant_id, workspace_id, report_id) DO NOTHING
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    report.report_id,
                    report.run_id,
                    report.version,
                    Jsonb(report.model_dump(mode="json")),
                    report.recorded_at,
                ),
            )
            connection.commit()

    def get_report(
        self, *, context: ArtifactCommandContext, report_id: str
    ) -> dict[str, Any] | None:
        command = ArtifactCommandContext.model_validate(context)
        row = self._database.fetch_one(
            """
            SELECT payload
            FROM atlas_research.report_drafts
            WHERE tenant_id = %s AND workspace_id = %s AND report_id = %s
            """,
            (command.tenant_id, command.workspace_id, report_id),
        )
        if row is None:
            return None
        return dict(row[0])

    def save_review(
        self,
        *,
        context: ArtifactCommandContext,
        decision: ReviewDecision,
    ) -> ReviewDecision:
        command = ArtifactCommandContext.model_validate(context)
        existing = self.get_review(
            context=command,
            report_id=decision.report_id,
        )
        if existing is not None:
            return _same_review_or_raise(existing=existing, proposed=decision)
        try:
            with self._database.connect() as connection:
                connection.execute(
                    """
                    INSERT INTO atlas_research.review_decisions (
                        tenant_id, workspace_id, decision_id, report_id,
                        action, rationale, payload, recorded_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        command.tenant_id,
                        command.workspace_id,
                        decision.decision_id,
                        decision.report_id,
                        decision.action.value,
                        decision.rationale,
                        Jsonb(decision.model_dump(mode="json")),
                        decision.recorded_at,
                    ),
                )
                connection.commit()
            return decision
        except UniqueViolation as error:
            existing = self.get_review(
                context=command,
                report_id=decision.report_id,
            )
            if existing is not None:
                return _same_review_or_raise(existing=existing, proposed=decision)
            raise ReviewDecisionConflictError(
                "review decision identity conflicts with immutable history"
            ) from error

    def get_review(
        self,
        *,
        context: ArtifactCommandContext,
        report_id: str,
    ) -> ReviewDecision | None:
        command = ArtifactCommandContext.model_validate(context)
        row = self._database.fetch_one(
            """
            SELECT payload
            FROM atlas_research.review_decisions
            WHERE tenant_id = %s AND workspace_id = %s AND report_id = %s
            ORDER BY recorded_at ASC
            LIMIT 1
            """,
            (command.tenant_id, command.workspace_id, report_id),
        )
        if row is None:
            return None
        return ReviewDecision.model_validate_json(dumps(dict(row[0])))

    def list_reviews(
        self, *, context: ArtifactCommandContext, report_id: str
    ) -> list[dict[str, Any]]:
        command = ArtifactCommandContext.model_validate(context)
        with self._database.connect(autocommit=True) as connection:
            rows = connection.execute(
                """
                SELECT decision_id, action, rationale, payload, recorded_at
                FROM atlas_research.review_decisions
                WHERE tenant_id = %s AND workspace_id = %s AND report_id = %s
                ORDER BY recorded_at ASC
                """,
                (command.tenant_id, command.workspace_id, report_id),
            ).fetchall()
        return [
            {
                "decision_id": row[0],
                "action": row[1],
                "rationale": row[2],
                "payload": dict(row[3]),
                "recorded_at": row[4],
            }
            for row in rows
        ]


def _same_review_or_raise(
    *,
    existing: ReviewDecision,
    proposed: ReviewDecision,
) -> ReviewDecision:
    same_intent = (
        existing.decision_id == proposed.decision_id
        and existing.report_id == proposed.report_id
        and existing.context.tenant_id == proposed.context.tenant_id
        and existing.context.workspace_id == proposed.context.workspace_id
        and existing.action is proposed.action
        and existing.rationale == proposed.rationale
    )
    if same_intent:
        return existing
    raise ReviewDecisionConflictError("report already has a different immutable review decision")
