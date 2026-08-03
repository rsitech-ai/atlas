"""Persist research runs, report drafts, and immutable review decisions."""

from __future__ import annotations

from json import dumps
from typing import Any

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from rsi_atlas_contracts import (
    ArtifactCommandContext,
    CalculationManifest,
    CitationDependencyValidation,
    EvidencePacket,
    ReportDraft,
    ReportLineageValidation,
    ReportNumericalValidation,
    ReportRepairAssessment,
    ReportRepairFailureKind,
    ReportRepairNextAction,
    ReportRepairRetrievalExpansion,
    ReportRepairRetrievalStrategy,
    ReportRepairRevalidation,
    ReportRepairTask,
    RetrievalAbstention,
    RetrievalExecutionSnapshot,
    ReviewDecision,
    report_numerical_content_hash,
    research_query_hash,
)

from rsi_atlas_storage.database import PostgresDatabase


class ReviewDecisionConflictError(RuntimeError):
    """A report already has a different immutable review decision."""


class RetrievalRunIntegrityError(RuntimeError):
    """Stored retrieval evidence failed exact-replay validation."""


class RetrievalRunConflictError(RuntimeError):
    """A deterministic run identity already stores a different result."""


class NumericalValidationIntegrityError(RuntimeError):
    """A report numerical validation failed context or replay checks."""


class NumericalValidationConflictError(RuntimeError):
    """An immutable numerical artifact already exists with different content."""


class CitationValidationIntegrityError(RuntimeError):
    """A citation dependency validation failed scope or replay checks."""


class CitationValidationConflictError(RuntimeError):
    """An immutable citation dependency artifact stores different content."""


class LineageValidationIntegrityError(RuntimeError):
    """A report sentence-lineage validation failed scope or replay checks."""


class LineageValidationConflictError(RuntimeError):
    """An immutable sentence-lineage artifact already stores different content."""


class ReportDraftIntegrityError(RuntimeError):
    """A report draft failed command scope or exact-replay validation."""


class ReportDraftConflictError(RuntimeError):
    """A report identity or run version already stores different immutable content."""


class ReportRepairIntegrityError(RuntimeError):
    """A repair task or assessment failed report scope or dependency checks."""


class ReportRepairConflictError(RuntimeError):
    """A repair identity already stores different immutable content."""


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
        try:
            frozen = ReportDraft.model_validate_json(report.model_dump_json())
        except ValueError as error:
            raise ReportDraftIntegrityError("report draft is invalid") from error
        if (
            frozen.context.tenant_id != command.tenant_id
            or frozen.context.workspace_id != command.workspace_id
        ):
            raise ReportDraftIntegrityError("report context does not match command context")
        payload = frozen.model_dump(mode="json")
        try:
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
                        frozen.report_id,
                        frozen.run_id,
                        frozen.version,
                        Jsonb(payload),
                        frozen.recorded_at,
                    ),
                )
                row = connection.execute(
                    """
                    SELECT run_id, version, payload, recorded_at
                    FROM atlas_research.report_drafts
                    WHERE tenant_id = %s AND workspace_id = %s AND report_id = %s
                    """,
                    (command.tenant_id, command.workspace_id, frozen.report_id),
                ).fetchone()
                if row is None or (
                    row[0] != frozen.run_id
                    or row[1] != frozen.version
                    or dict(row[2]) != payload
                    or row[3] != frozen.recorded_at
                ):
                    raise ReportDraftConflictError(
                        "report identity stores different immutable content"
                    )
                connection.commit()
        except UniqueViolation as error:
            raise ReportDraftConflictError(
                "report run version stores different immutable content"
            ) from error

    def get_report(
        self, *, context: ArtifactCommandContext, report_id: str
    ) -> dict[str, Any] | None:
        command = ArtifactCommandContext.model_validate(context)
        row = self._database.fetch_one(
            """
            SELECT run_id, version, recorded_at, payload
            FROM atlas_research.report_drafts
            WHERE tenant_id = %s AND workspace_id = %s AND report_id = %s
            """,
            (command.tenant_id, command.workspace_id, report_id),
        )
        if row is None:
            return None
        try:
            report = ReportDraft.model_validate_json(dumps(dict(row[3])))
        except ValueError as error:
            raise ReportDraftIntegrityError("stored report draft is invalid") from error
        if (
            report.report_id != report_id
            or report.run_id != row[0]
            or report.version != row[1]
            or report.recorded_at != row[2]
            or report.context.tenant_id != command.tenant_id
            or report.context.workspace_id != command.workspace_id
        ):
            raise ReportDraftIntegrityError("stored report draft metadata mismatch")
        return report.model_dump(mode="json")

    def list_report_versions(
        self,
        *,
        context: ArtifactCommandContext,
        run_id: str,
    ) -> tuple[ReportDraft, ...]:
        command = ArtifactCommandContext.model_validate(context)
        with self._database.connect(autocommit=True) as connection:
            rows = connection.execute(
                """
                SELECT report_id, version
                FROM atlas_research.report_drafts
                WHERE tenant_id = %s AND workspace_id = %s AND run_id = %s
                ORDER BY version ASC
                LIMIT 10001
                """,
                (command.tenant_id, command.workspace_id, run_id),
            ).fetchall()
        if len(rows) > 10_000:
            raise ReportDraftIntegrityError("stored report version history exceeds contract bound")
        report_ids = {str(report_id) for report_id, _ in rows}
        for task in self.list_repair_tasks_for_run(context=command, run_id=run_id):
            report_ids.add(task.original_report_id)
            assessment = self.get_repair_assessment_for_task(
                context=command,
                task_id=task.task_id,
            )
            if assessment is not None:
                report_ids.add(assessment.candidate_report_id)
        if len(report_ids) > 10_000:
            raise ReportDraftIntegrityError("stored report version history exceeds contract bound")
        reports: list[ReportDraft] = []
        for report_id in report_ids:
            payload = self.get_report(
                context=command,
                report_id=report_id,
            )
            if payload is None:
                raise ReportDraftIntegrityError("stored report version is missing")
            report = ReportDraft.model_validate_json(dumps(payload))
            reports.append(report)
        reports.sort(key=lambda item: (item.version, item.recorded_at, item.report_id))
        versions = tuple(item.version for item in reports)
        if len(set(versions)) != len(versions):
            raise ReportDraftIntegrityError("stored report version history is ambiguous")
        return tuple(reports)

    def save_numerical_validation(
        self,
        *,
        context: ArtifactCommandContext,
        validation: ReportNumericalValidation,
        calculations: tuple[CalculationManifest, ...],
    ) -> None:
        command = ArtifactCommandContext.model_validate(context)
        frozen_validation = ReportNumericalValidation.model_validate_json(
            validation.model_dump_json()
        )
        frozen_calculations = tuple(
            CalculationManifest.model_validate_json(item.model_dump_json()) for item in calculations
        )
        calculation_by_id = {item.calculation_id: item for item in frozen_calculations}
        if len(calculation_by_id) != len(frozen_calculations):
            raise NumericalValidationIntegrityError("calculation manifests must be unique")
        if set(frozen_validation.calculation_ids) != set(calculation_by_id):
            raise NumericalValidationIntegrityError(
                "validation calculation_ids do not match calculation manifests"
            )

        stored_payload = self.get_report(
            context=command,
            report_id=frozen_validation.report_id,
        )
        if stored_payload is None:
            raise NumericalValidationIntegrityError("validated report is not stored")
        try:
            report = ReportDraft.model_validate_json(dumps(stored_payload))
        except ValueError as error:
            raise NumericalValidationIntegrityError("stored report is invalid") from error
        if (
            report.context.tenant_id != command.tenant_id
            or report.context.workspace_id != command.workspace_id
        ):
            raise NumericalValidationIntegrityError("stored report context does not match command")
        if report_numerical_content_hash(report) != frozen_validation.report_content_hash:
            raise NumericalValidationIntegrityError(
                "validation report_content_hash does not match stored report"
            )

        with self._database.connect() as connection:
            for calculation in frozen_calculations:
                connection.execute(
                    """
                    INSERT INTO atlas_research.calculation_manifests (
                        tenant_id, workspace_id, calculation_id, reproducibility_hash,
                        payload, as_of, recorded_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (tenant_id, workspace_id, calculation_id) DO NOTHING
                    """,
                    (
                        command.tenant_id,
                        command.workspace_id,
                        calculation.calculation_id,
                        calculation.reproducibility_hash,
                        Jsonb(calculation.model_dump(mode="json")),
                        calculation.as_of,
                        calculation.recorded_at,
                    ),
                )
                row = connection.execute(
                    """
                    SELECT payload
                    FROM atlas_research.calculation_manifests
                    WHERE tenant_id = %s AND workspace_id = %s AND calculation_id = %s
                    """,
                    (
                        command.tenant_id,
                        command.workspace_id,
                        calculation.calculation_id,
                    ),
                ).fetchone()
                if row is None or dict(row[0]) != calculation.model_dump(mode="json"):
                    raise NumericalValidationConflictError(
                        "calculation identity stores different immutable content"
                    )

            connection.execute(
                """
                INSERT INTO atlas_research.report_numerical_validations (
                    tenant_id, workspace_id, validation_id, report_id,
                    report_content_hash, validation_hash, payload, validated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (tenant_id, workspace_id, report_id) DO NOTHING
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    frozen_validation.validation_id,
                    frozen_validation.report_id,
                    frozen_validation.report_content_hash,
                    frozen_validation.validation_hash,
                    Jsonb(frozen_validation.model_dump(mode="json")),
                    frozen_validation.validated_at,
                ),
            )
            row = connection.execute(
                """
                SELECT payload
                FROM atlas_research.report_numerical_validations
                WHERE tenant_id = %s AND workspace_id = %s AND report_id = %s
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    frozen_validation.report_id,
                ),
            ).fetchone()
            if row is None or dict(row[0]) != frozen_validation.model_dump(mode="json"):
                raise NumericalValidationConflictError(
                    "report already has a different immutable numerical validation"
                )

            for ordinal, calculation_id in enumerate(frozen_validation.calculation_ids):
                connection.execute(
                    """
                    INSERT INTO atlas_research.report_numerical_calculations (
                        tenant_id, workspace_id, validation_id, calculation_id, ordinal
                    ) VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (tenant_id, workspace_id, validation_id, calculation_id)
                    DO NOTHING
                    """,
                    (
                        command.tenant_id,
                        command.workspace_id,
                        frozen_validation.validation_id,
                        calculation_id,
                        ordinal,
                    ),
                )
            rows = connection.execute(
                """
                SELECT calculation_id
                FROM atlas_research.report_numerical_calculations
                WHERE tenant_id = %s AND workspace_id = %s AND validation_id = %s
                ORDER BY ordinal
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    frozen_validation.validation_id,
                ),
            ).fetchall()
            stored_ids = tuple(str(row[0]) for row in rows)
            if stored_ids != frozen_validation.calculation_ids:
                raise NumericalValidationConflictError(
                    "stored numerical validation calculation ordering differs"
                )
            connection.commit()

    def get_numerical_validation(
        self,
        *,
        context: ArtifactCommandContext,
        report_id: str,
    ) -> tuple[ReportNumericalValidation, tuple[CalculationManifest, ...]] | None:
        command = ArtifactCommandContext.model_validate(context)
        row = self._database.fetch_one(
            """
            SELECT validation_id, report_content_hash, validation_hash, validated_at, payload
            FROM atlas_research.report_numerical_validations
            WHERE tenant_id = %s AND workspace_id = %s AND report_id = %s
            """,
            (command.tenant_id, command.workspace_id, report_id),
        )
        if row is None:
            return None
        try:
            validation = ReportNumericalValidation.model_validate_json(dumps(dict(row[4])))
        except ValueError as error:
            raise NumericalValidationIntegrityError(
                "stored numerical validation is invalid"
            ) from error
        if (
            validation.report_id != report_id
            or validation.validation_id != row[0]
            or validation.report_content_hash != row[1]
            or validation.validation_hash != row[2]
            or validation.validated_at != row[3]
        ):
            raise NumericalValidationIntegrityError("stored numerical validation metadata mismatch")
        report_payload = self.get_report(context=command, report_id=report_id)
        if report_payload is None:
            raise NumericalValidationIntegrityError("validated report is missing")
        try:
            report = ReportDraft.model_validate_json(dumps(report_payload))
        except ValueError as error:
            raise NumericalValidationIntegrityError("stored report is invalid") from error
        if report_numerical_content_hash(report) != validation.report_content_hash:
            raise NumericalValidationIntegrityError(
                "stored report no longer matches numerical validation"
            )
        with self._database.connect() as connection:
            link_rows = connection.execute(
                """
                SELECT calculation_id
                FROM atlas_research.report_numerical_calculations
                WHERE tenant_id = %s AND workspace_id = %s AND validation_id = %s
                ORDER BY ordinal
                """,
                (command.tenant_id, command.workspace_id, validation.validation_id),
            ).fetchall()
        linked_ids = tuple(str(item[0]) for item in link_rows)
        if linked_ids != validation.calculation_ids:
            raise NumericalValidationIntegrityError(
                "stored numerical validation calculation links mismatch"
            )
        calculations: list[CalculationManifest] = []
        for calculation_id in validation.calculation_ids:
            calculation_row = self._database.fetch_one(
                """
                SELECT reproducibility_hash, as_of, recorded_at, payload
                FROM atlas_research.calculation_manifests
                WHERE tenant_id = %s AND workspace_id = %s AND calculation_id = %s
                """,
                (command.tenant_id, command.workspace_id, calculation_id),
            )
            if calculation_row is None:
                raise NumericalValidationIntegrityError(
                    "stored numerical validation calculation is missing"
                )
            try:
                calculations.append(
                    CalculationManifest.model_validate_json(dumps(dict(calculation_row[3])))
                )
            except ValueError as error:
                raise NumericalValidationIntegrityError(
                    "stored calculation manifest is invalid"
                ) from error
            calculation = calculations[-1]
            if (
                calculation.calculation_id != calculation_id
                or calculation.reproducibility_hash != calculation_row[0]
                or calculation.as_of != calculation_row[1]
                or calculation.recorded_at != calculation_row[2]
            ):
                raise NumericalValidationIntegrityError(
                    "stored calculation manifest metadata mismatch"
                )
        return validation, tuple(calculations)

    def save_citation_validation(
        self,
        *,
        context: ArtifactCommandContext,
        validation: CitationDependencyValidation,
    ) -> None:
        command = ArtifactCommandContext.model_validate(context)
        frozen = CitationDependencyValidation.model_validate_json(validation.model_dump_json())
        report_payload = self.get_report(context=command, report_id=frozen.report_id)
        if report_payload is None:
            raise CitationValidationIntegrityError("citation report is not stored")
        try:
            report = ReportDraft.model_validate_json(dumps(report_payload))
        except ValueError as error:
            raise CitationValidationIntegrityError("stored citation report is invalid") from error
        if (
            report.context.tenant_id != command.tenant_id
            or report.context.workspace_id != command.workspace_id
        ):
            raise CitationValidationIntegrityError(
                "stored citation report context does not match command"
            )
        if (
            report.run_id != frozen.run_id
            or report_numerical_content_hash(report) != frozen.report_content_hash
        ):
            raise CitationValidationIntegrityError(
                "citation validation does not match stored report"
            )
        snapshot = self.replay_snapshot(context=command, run_id=frozen.run_id)
        if snapshot is None:
            raise CitationValidationIntegrityError("citation retrieval snapshot is not stored")
        if not isinstance(snapshot.result, EvidencePacket):
            raise CitationValidationIntegrityError(
                "citation validation requires a stored evidence packet"
            )
        if snapshot.snapshot_hash != frozen.retrieval_snapshot_hash:
            raise CitationValidationIntegrityError(
                "citation retrieval snapshot hash does not match validation"
            )

        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO atlas_research.report_citation_validations (
                    tenant_id, workspace_id, validation_id, report_id, run_id,
                    report_content_hash, retrieval_snapshot_hash,
                    validation_hash, payload, validated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (tenant_id, workspace_id, report_id) DO NOTHING
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    frozen.validation_id,
                    frozen.report_id,
                    frozen.run_id,
                    frozen.report_content_hash,
                    frozen.retrieval_snapshot_hash,
                    frozen.validation_hash,
                    Jsonb(frozen.model_dump(mode="json")),
                    frozen.validated_at,
                ),
            )
            row = connection.execute(
                """
                SELECT payload
                FROM atlas_research.report_citation_validations
                WHERE tenant_id = %s AND workspace_id = %s AND report_id = %s
                """,
                (command.tenant_id, command.workspace_id, frozen.report_id),
            ).fetchone()
            if row is None or dict(row[0]) != frozen.model_dump(mode="json"):
                raise CitationValidationConflictError(
                    "report already has different immutable citation dependencies"
                )
            for ordinal, dependency in enumerate(frozen.dependencies):
                connection.execute(
                    """
                    INSERT INTO atlas_research.report_citation_dependencies (
                        tenant_id, workspace_id, validation_id, dependency_id,
                        citation_id, ordinal, payload
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (tenant_id, workspace_id, validation_id, dependency_id)
                    DO NOTHING
                    """,
                    (
                        command.tenant_id,
                        command.workspace_id,
                        frozen.validation_id,
                        dependency.dependency_id,
                        dependency.citation_id,
                        ordinal,
                        Jsonb(dependency.model_dump(mode="json")),
                    ),
                )
            rows = connection.execute(
                """
                SELECT dependency_id, citation_id, payload
                FROM atlas_research.report_citation_dependencies
                WHERE tenant_id = %s AND workspace_id = %s AND validation_id = %s
                ORDER BY ordinal
                """,
                (command.tenant_id, command.workspace_id, frozen.validation_id),
            ).fetchall()
            stored_dependencies = tuple(
                (str(item[0]), str(item[1]), dict(item[2])) for item in rows
            )
            expected_dependencies = tuple(
                (
                    item.dependency_id,
                    item.citation_id,
                    item.model_dump(mode="json"),
                )
                for item in frozen.dependencies
            )
            if stored_dependencies != expected_dependencies:
                raise CitationValidationConflictError("stored citation dependency ordering differs")
            connection.commit()

    def get_citation_validation(
        self,
        *,
        context: ArtifactCommandContext,
        report_id: str,
    ) -> CitationDependencyValidation | None:
        command = ArtifactCommandContext.model_validate(context)
        row = self._database.fetch_one(
            """
            SELECT validation_id, run_id, report_content_hash,
                   retrieval_snapshot_hash, validation_hash, validated_at, payload
            FROM atlas_research.report_citation_validations
            WHERE tenant_id = %s AND workspace_id = %s AND report_id = %s
            """,
            (command.tenant_id, command.workspace_id, report_id),
        )
        if row is None:
            return None
        try:
            validation = CitationDependencyValidation.model_validate_json(dumps(dict(row[6])))
        except ValueError as error:
            raise CitationValidationIntegrityError(
                "stored citation dependency validation is invalid"
            ) from error
        if (
            validation.validation_id != row[0]
            or validation.report_id != report_id
            or validation.run_id != row[1]
            or validation.report_content_hash != row[2]
            or validation.retrieval_snapshot_hash != row[3]
            or validation.validation_hash != row[4]
            or validation.validated_at != row[5]
        ):
            raise CitationValidationIntegrityError(
                "stored citation dependency validation metadata mismatch"
            )
        report_payload = self.get_report(context=command, report_id=report_id)
        if report_payload is None:
            raise CitationValidationIntegrityError("citation report is missing")
        try:
            report = ReportDraft.model_validate_json(dumps(report_payload))
        except ValueError as error:
            raise CitationValidationIntegrityError("stored citation report is invalid") from error
        snapshot = self.replay_snapshot(context=command, run_id=validation.run_id)
        if (
            report.run_id != validation.run_id
            or report_numerical_content_hash(report) != validation.report_content_hash
            or snapshot is None
            or not isinstance(snapshot.result, EvidencePacket)
            or snapshot.snapshot_hash != validation.retrieval_snapshot_hash
        ):
            raise CitationValidationIntegrityError(
                "stored citation dependencies no longer match report or retrieval snapshot"
            )
        with self._database.connect(autocommit=True) as connection:
            rows = connection.execute(
                """
                SELECT dependency_id, citation_id, payload
                FROM atlas_research.report_citation_dependencies
                WHERE tenant_id = %s AND workspace_id = %s AND validation_id = %s
                ORDER BY ordinal
                """,
                (command.tenant_id, command.workspace_id, validation.validation_id),
            ).fetchall()
        stored_dependencies = tuple((str(item[0]), str(item[1]), dict(item[2])) for item in rows)
        expected_dependencies = tuple(
            (
                item.dependency_id,
                item.citation_id,
                item.model_dump(mode="json"),
            )
            for item in validation.dependencies
        )
        if stored_dependencies != expected_dependencies:
            raise CitationValidationIntegrityError(
                "stored report citation dependency links mismatch"
            )
        return validation

    def save_lineage_validation(
        self,
        *,
        context: ArtifactCommandContext,
        validation: ReportLineageValidation,
    ) -> None:
        command = ArtifactCommandContext.model_validate(context)
        frozen = ReportLineageValidation.model_validate_json(validation.model_dump_json())
        report_payload = self.get_report(context=command, report_id=frozen.report_id)
        if report_payload is None:
            raise LineageValidationIntegrityError("lineage report is not stored")
        try:
            report = ReportDraft.model_validate_json(dumps(report_payload))
        except ValueError as error:
            raise LineageValidationIntegrityError("stored lineage report is invalid") from error
        if (
            report.context.tenant_id != command.tenant_id
            or report.context.workspace_id != command.workspace_id
        ):
            raise LineageValidationIntegrityError(
                "stored lineage report context does not match command"
            )
        if report_numerical_content_hash(report) != frozen.report_content_hash:
            raise LineageValidationIntegrityError(
                "lineage report_content_hash does not match stored report"
            )
        stored_numerical = self.get_numerical_validation(
            context=command,
            report_id=frozen.report_id,
        )
        if stored_numerical is None:
            raise LineageValidationIntegrityError("lineage numerical validation is not stored")
        numerical, _ = stored_numerical
        if (
            numerical.validation_id != frozen.numerical_validation_id
            or numerical.report_content_hash != frozen.report_content_hash
        ):
            raise LineageValidationIntegrityError(
                "lineage validation does not match stored numerical validation"
            )

        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO atlas_research.report_lineage_validations (
                    tenant_id, workspace_id, validation_id, report_id,
                    report_content_hash, numerical_validation_id,
                    validation_hash, payload, validated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (tenant_id, workspace_id, report_id) DO NOTHING
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    frozen.validation_id,
                    frozen.report_id,
                    frozen.report_content_hash,
                    frozen.numerical_validation_id,
                    frozen.validation_hash,
                    Jsonb(frozen.model_dump(mode="json")),
                    frozen.validated_at,
                ),
            )
            row = connection.execute(
                """
                SELECT payload
                FROM atlas_research.report_lineage_validations
                WHERE tenant_id = %s AND workspace_id = %s AND report_id = %s
                """,
                (command.tenant_id, command.workspace_id, frozen.report_id),
            ).fetchone()
            if row is None or dict(row[0]) != frozen.model_dump(mode="json"):
                raise LineageValidationConflictError(
                    "report already has different immutable sentence lineage"
                )
            for ordinal, binding in enumerate(frozen.bindings):
                connection.execute(
                    """
                    INSERT INTO atlas_research.report_lineage_sentences (
                        tenant_id, workspace_id, validation_id, binding_id,
                        ordinal, payload
                    ) VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (tenant_id, workspace_id, validation_id, binding_id)
                    DO NOTHING
                    """,
                    (
                        command.tenant_id,
                        command.workspace_id,
                        frozen.validation_id,
                        binding.binding_id,
                        ordinal,
                        Jsonb(binding.model_dump(mode="json")),
                    ),
                )
            rows = connection.execute(
                """
                SELECT binding_id, payload
                FROM atlas_research.report_lineage_sentences
                WHERE tenant_id = %s AND workspace_id = %s AND validation_id = %s
                ORDER BY ordinal
                """,
                (command.tenant_id, command.workspace_id, frozen.validation_id),
            ).fetchall()
            stored_bindings = tuple((str(item[0]), dict(item[1])) for item in rows)
            expected_bindings = tuple(
                (item.binding_id, item.model_dump(mode="json")) for item in frozen.bindings
            )
            if stored_bindings != expected_bindings:
                raise LineageValidationConflictError("stored sentence-lineage ordering differs")
            connection.commit()

    def get_lineage_validation(
        self,
        *,
        context: ArtifactCommandContext,
        report_id: str,
    ) -> ReportLineageValidation | None:
        command = ArtifactCommandContext.model_validate(context)
        row = self._database.fetch_one(
            """
            SELECT validation_id, report_content_hash, numerical_validation_id,
                   validation_hash, validated_at, payload
            FROM atlas_research.report_lineage_validations
            WHERE tenant_id = %s AND workspace_id = %s AND report_id = %s
            """,
            (command.tenant_id, command.workspace_id, report_id),
        )
        if row is None:
            return None
        try:
            validation = ReportLineageValidation.model_validate_json(dumps(dict(row[5])))
        except ValueError as error:
            raise LineageValidationIntegrityError(
                "stored report lineage validation is invalid"
            ) from error
        if (
            validation.validation_id != row[0]
            or validation.report_id != report_id
            or validation.report_content_hash != row[1]
            or validation.numerical_validation_id != row[2]
            or validation.validation_hash != row[3]
            or validation.validated_at != row[4]
        ):
            raise LineageValidationIntegrityError(
                "stored report lineage validation metadata mismatch"
            )
        numerical = self.get_numerical_validation(context=command, report_id=report_id)
        if numerical is None or numerical[0].validation_id != validation.numerical_validation_id:
            raise LineageValidationIntegrityError(
                "stored report lineage numerical dependency mismatch"
            )
        with self._database.connect(autocommit=True) as connection:
            rows = connection.execute(
                """
                SELECT binding_id, payload
                FROM atlas_research.report_lineage_sentences
                WHERE tenant_id = %s AND workspace_id = %s AND validation_id = %s
                ORDER BY ordinal
                """,
                (command.tenant_id, command.workspace_id, validation.validation_id),
            ).fetchall()
        stored_bindings = tuple((str(item[0]), dict(item[1])) for item in rows)
        expected_bindings = tuple(
            (item.binding_id, item.model_dump(mode="json")) for item in validation.bindings
        )
        if stored_bindings != expected_bindings:
            raise LineageValidationIntegrityError("stored report sentence-lineage links mismatch")
        return validation

    def save_repair_task(
        self,
        *,
        context: ArtifactCommandContext,
        task: ReportRepairTask,
    ) -> None:
        command = ArtifactCommandContext.model_validate(context)
        frozen = ReportRepairTask.model_validate_json(task.model_dump_json())
        report_payload = self.get_report(context=command, report_id=frozen.original_report_id)
        if report_payload is None:
            raise ReportRepairIntegrityError("repair original report is not stored")
        try:
            report = ReportDraft.model_validate_json(dumps(report_payload))
        except ValueError as error:
            raise ReportRepairIntegrityError("stored repair report is invalid") from error
        if (
            report.context.tenant_id != command.tenant_id
            or report.context.workspace_id != command.workspace_id
            or report_numerical_content_hash(report) != frozen.original_content_hash
        ):
            raise ReportRepairIntegrityError("repair task does not match stored report")
        self._validate_repair_calculation_dependencies(context=command, task=frozen)
        self._validate_repair_round_chain(context=command, task=frozen)
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO atlas_research.report_repair_tasks (
                    tenant_id, workspace_id, task_id, original_report_id,
                    original_content_hash, round_number, failure_kind,
                    prior_revalidation_id, payload, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (tenant_id, workspace_id, task_id) DO NOTHING
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    frozen.task_id,
                    frozen.original_report_id,
                    frozen.original_content_hash,
                    frozen.round_number,
                    frozen.failure_kind.value,
                    frozen.prior_revalidation_id,
                    Jsonb(frozen.model_dump(mode="json")),
                    frozen.created_at,
                ),
            )
            row = connection.execute(
                """
                SELECT payload FROM atlas_research.report_repair_tasks
                WHERE tenant_id = %s AND workspace_id = %s AND task_id = %s
                """,
                (command.tenant_id, command.workspace_id, frozen.task_id),
            ).fetchone()
            try:
                stored = (
                    ReportRepairTask.model_validate_json(dumps(dict(row[0])))
                    if row is not None
                    else None
                )
            except ValueError:
                stored = None
            if stored != frozen:
                raise ReportRepairConflictError(
                    "repair task identity stores different immutable content"
                )
            connection.commit()

    def get_repair_task(
        self,
        *,
        context: ArtifactCommandContext,
        task_id: str,
    ) -> ReportRepairTask | None:
        command = ArtifactCommandContext.model_validate(context)
        row = self._database.fetch_one(
            """
            SELECT original_report_id, original_content_hash, round_number,
                   failure_kind, prior_revalidation_id, created_at, payload
            FROM atlas_research.report_repair_tasks
            WHERE tenant_id = %s AND workspace_id = %s AND task_id = %s
            """,
            (command.tenant_id, command.workspace_id, task_id),
        )
        if row is None:
            return None
        try:
            task = ReportRepairTask.model_validate_json(dumps(dict(row[6])))
        except ValueError as error:
            raise ReportRepairIntegrityError("stored repair task is invalid") from error
        if (
            task.task_id != task_id
            or task.original_report_id != row[0]
            or task.original_content_hash != row[1]
            or task.round_number != row[2]
            or task.failure_kind.value != row[3]
            or task.prior_revalidation_id != row[4]
            or task.created_at != row[5]
        ):
            raise ReportRepairIntegrityError("stored repair task metadata mismatch")
        report_payload = self.get_report(context=command, report_id=task.original_report_id)
        if report_payload is None:
            raise ReportRepairIntegrityError("repair original report is missing")
        try:
            report = ReportDraft.model_validate_json(dumps(report_payload))
        except ValueError as error:
            raise ReportRepairIntegrityError("stored repair report is invalid") from error
        if report_numerical_content_hash(report) != task.original_content_hash:
            raise ReportRepairIntegrityError("stored repair report content mismatch")
        self._validate_repair_calculation_dependencies(context=command, task=task)
        self._validate_repair_round_chain(context=command, task=task)
        return task

    def save_repair_assessment(
        self,
        *,
        context: ArtifactCommandContext,
        assessment: ReportRepairAssessment,
    ) -> None:
        command = ArtifactCommandContext.model_validate(context)
        frozen = ReportRepairAssessment.model_validate_json(assessment.model_dump_json())
        task = self.get_repair_task(context=command, task_id=frozen.task_id)
        if task is None:
            raise ReportRepairIntegrityError("repair task is not stored")
        candidate_payload = self.get_report(context=command, report_id=frozen.candidate_report_id)
        original_payload = self.get_report(context=command, report_id=task.original_report_id)
        if candidate_payload is None or original_payload is None:
            raise ReportRepairIntegrityError("repair candidate or original report is not stored")
        try:
            candidate = ReportDraft.model_validate_json(dumps(candidate_payload))
            original = ReportDraft.model_validate_json(dumps(original_payload))
        except ValueError as error:
            raise ReportRepairIntegrityError("stored repair report version is invalid") from error
        authorized_candidate_run_id = original.run_id
        if task.failure_kind in {
            ReportRepairFailureKind.MISSING_CITATION,
            ReportRepairFailureKind.MISSING_CONTRADICTION,
            ReportRepairFailureKind.STALE_EVIDENCE,
            ReportRepairFailureKind.ENTITY_MISMATCH,
        }:
            expansions = self.list_repair_retrieval_expansions_for_task(
                context=command,
                task_id=task.task_id,
            )
            expansion = next(
                (
                    item
                    for item in expansions
                    if item.expanded_run_id == candidate.run_id and item.packet_id is not None
                ),
                None,
            )
            if expansion is None:
                raise ReportRepairIntegrityError(
                    "repair candidate requires a packet retrieval expansion"
                )
            authorized_candidate_run_id = expansion.expanded_run_id
        if (
            candidate.context.tenant_id != command.tenant_id
            or candidate.context.workspace_id != command.workspace_id
            or candidate.run_id != authorized_candidate_run_id
            or candidate.version != original.version + 1
            or report_numerical_content_hash(candidate) != frozen.candidate_content_hash
        ):
            raise ReportRepairIntegrityError("repair candidate scope or version is invalid")
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO atlas_research.report_repair_assessments (
                    tenant_id, workspace_id, assessment_id, task_id,
                    candidate_report_id, candidate_content_hash, disposition,
                    payload, evaluated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (tenant_id, workspace_id, task_id, candidate_report_id)
                DO NOTHING
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    frozen.assessment_id,
                    frozen.task_id,
                    frozen.candidate_report_id,
                    frozen.candidate_content_hash,
                    frozen.disposition.value,
                    Jsonb(frozen.model_dump(mode="json")),
                    frozen.evaluated_at,
                ),
            )
            row = connection.execute(
                """
                SELECT payload FROM atlas_research.report_repair_assessments
                WHERE tenant_id = %s AND workspace_id = %s
                  AND task_id = %s AND candidate_report_id = %s
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    frozen.task_id,
                    frozen.candidate_report_id,
                ),
            ).fetchone()
            if row is None or dict(row[0]) != frozen.model_dump(mode="json"):
                raise ReportRepairConflictError(
                    "repair assessment identity stores different immutable content"
                )
            connection.commit()

    def save_repair_retrieval_expansion(
        self,
        *,
        context: ArtifactCommandContext,
        expansion: ReportRepairRetrievalExpansion,
    ) -> None:
        command = ArtifactCommandContext.model_validate(context)
        frozen = ReportRepairRetrievalExpansion.model_validate_json(expansion.model_dump_json())
        self._validate_repair_retrieval_expansion(context=command, expansion=frozen)
        with self._database.connect() as connection:
            task_row = connection.execute(
                """
                SELECT task_id
                FROM atlas_research.report_repair_tasks
                WHERE tenant_id = %s AND workspace_id = %s AND task_id = %s
                FOR UPDATE
                """,
                (command.tenant_id, command.workspace_id, frozen.task_id),
            ).fetchone()
            if task_row is None:
                raise ReportRepairIntegrityError("repair retrieval task is not stored")
            existing_rows = connection.execute(
                """
                SELECT expanded_query_hash
                FROM atlas_research.report_repair_retrieval_expansions
                WHERE tenant_id = %s AND workspace_id = %s AND task_id = %s
                """,
                (command.tenant_id, command.workspace_id, frozen.task_id),
            ).fetchall()
            existing_hashes = {str(row[0]) for row in existing_rows}
            if frozen.expanded_query_hash not in existing_hashes and len(existing_hashes) >= 4:
                raise ReportRepairIntegrityError(
                    "repair retrieval expansion exceeds four query variants"
                )
            connection.execute(
                """
                INSERT INTO atlas_research.report_repair_retrieval_expansions (
                    tenant_id, workspace_id, expansion_id, task_id,
                    original_report_id, original_run_id, original_snapshot_hash,
                    expanded_query_hash, expanded_run_id, expanded_snapshot_hash,
                    strategy, outcome, packet_id, payload, created_at
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                )
                ON CONFLICT (
                    tenant_id, workspace_id, task_id, expanded_query_hash
                ) DO NOTHING
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    frozen.expansion_id,
                    frozen.task_id,
                    frozen.original_report_id,
                    frozen.original_run_id,
                    frozen.original_snapshot_hash,
                    frozen.expanded_query_hash,
                    frozen.expanded_run_id,
                    frozen.expanded_snapshot_hash,
                    frozen.strategy.value,
                    frozen.outcome.value,
                    frozen.packet_id,
                    Jsonb(frozen.model_dump(mode="json")),
                    frozen.created_at,
                ),
            )
            row = connection.execute(
                """
                SELECT payload
                FROM atlas_research.report_repair_retrieval_expansions
                WHERE tenant_id = %s AND workspace_id = %s AND task_id = %s
                  AND expanded_query_hash = %s
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    frozen.task_id,
                    frozen.expanded_query_hash,
                ),
            ).fetchone()
            if row is None or dict(row[0]) != frozen.model_dump(mode="json"):
                raise ReportRepairConflictError(
                    "repair retrieval expansion stores different immutable content"
                )
            connection.commit()

    def list_repair_retrieval_expansions_for_task(
        self,
        *,
        context: ArtifactCommandContext,
        task_id: str,
    ) -> tuple[ReportRepairRetrievalExpansion, ...]:
        command = ArtifactCommandContext.model_validate(context)
        with self._database.connect(autocommit=True) as connection:
            rows = connection.execute(
                """
                SELECT expansion_id, original_report_id, original_run_id,
                       original_snapshot_hash, expanded_query_hash, expanded_run_id,
                       expanded_snapshot_hash, strategy, outcome, packet_id,
                       created_at, payload
                FROM atlas_research.report_repair_retrieval_expansions
                WHERE tenant_id = %s AND workspace_id = %s AND task_id = %s
                ORDER BY created_at ASC, expansion_id ASC
                LIMIT 5
                """,
                (command.tenant_id, command.workspace_id, task_id),
            ).fetchall()
        if len(rows) > 4:
            raise ReportRepairIntegrityError(
                "stored repair retrieval expansion exceeds four query variants"
            )
        expansions: list[ReportRepairRetrievalExpansion] = []
        for row in rows:
            try:
                expansion = ReportRepairRetrievalExpansion.model_validate_json(dumps(dict(row[11])))
            except ValueError as error:
                raise ReportRepairIntegrityError(
                    "stored repair retrieval expansion is invalid"
                ) from error
            if (
                expansion.task_id != task_id
                or expansion.expansion_id != row[0]
                or expansion.original_report_id != row[1]
                or expansion.original_run_id != row[2]
                or expansion.original_snapshot_hash != row[3]
                or expansion.expanded_query_hash != row[4]
                or expansion.expanded_run_id != row[5]
                or expansion.expanded_snapshot_hash != row[6]
                or expansion.strategy.value != row[7]
                or expansion.outcome.value != row[8]
                or expansion.packet_id != row[9]
                or expansion.created_at != row[10]
            ):
                raise ReportRepairIntegrityError(
                    "stored repair retrieval expansion metadata mismatch"
                )
            self._validate_repair_retrieval_expansion(
                context=command,
                expansion=expansion,
            )
            expansions.append(expansion)
        return tuple(expansions)

    def get_repair_assessment(
        self,
        *,
        context: ArtifactCommandContext,
        assessment_id: str,
    ) -> ReportRepairAssessment | None:
        command = ArtifactCommandContext.model_validate(context)
        row = self._database.fetch_one(
            """
            SELECT task_id, candidate_report_id, candidate_content_hash,
                   disposition, evaluated_at, payload
            FROM atlas_research.report_repair_assessments
            WHERE tenant_id = %s AND workspace_id = %s AND assessment_id = %s
            """,
            (command.tenant_id, command.workspace_id, assessment_id),
        )
        if row is None:
            return None
        try:
            assessment = ReportRepairAssessment.model_validate_json(dumps(dict(row[5])))
        except ValueError as error:
            raise ReportRepairIntegrityError("stored repair assessment is invalid") from error
        if (
            assessment.assessment_id != assessment_id
            or assessment.task_id != row[0]
            or assessment.candidate_report_id != row[1]
            or assessment.candidate_content_hash != row[2]
            or assessment.disposition.value != row[3]
            or assessment.evaluated_at != row[4]
        ):
            raise ReportRepairIntegrityError("stored repair assessment metadata mismatch")
        if self.get_repair_task(context=command, task_id=assessment.task_id) is None:
            raise ReportRepairIntegrityError("stored repair assessment task is missing")
        candidate_payload = self.get_report(
            context=command,
            report_id=assessment.candidate_report_id,
        )
        if candidate_payload is None:
            raise ReportRepairIntegrityError("stored repair candidate report is missing")
        try:
            candidate = ReportDraft.model_validate_json(dumps(candidate_payload))
        except ValueError as error:
            raise ReportRepairIntegrityError("stored repair candidate report is invalid") from error
        if report_numerical_content_hash(candidate) != assessment.candidate_content_hash:
            raise ReportRepairIntegrityError("stored repair candidate content mismatch")
        return assessment

    def save_repair_revalidation(
        self,
        *,
        context: ArtifactCommandContext,
        revalidation: ReportRepairRevalidation,
    ) -> None:
        command = ArtifactCommandContext.model_validate(context)
        frozen = ReportRepairRevalidation.model_validate_json(revalidation.model_dump_json())
        task = self.get_repair_task(context=command, task_id=frozen.task_id)
        assessment = self.get_repair_assessment(
            context=command,
            assessment_id=frozen.assessment_id,
        )
        if (
            task is None
            or assessment is None
            or (
                task.round_number != frozen.round_number
                or assessment.task_id != task.task_id
                or assessment.candidate_report_id != frozen.candidate_report_id
                or assessment.candidate_content_hash != frozen.candidate_content_hash
            )
        ):
            raise ReportRepairIntegrityError("repair revalidation dependencies do not match")
        self._validate_repair_revalidation_dependencies(
            context=command,
            revalidation=frozen,
        )
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO atlas_research.report_repair_revalidations (
                    tenant_id, workspace_id, revalidation_id, task_id,
                    assessment_id, candidate_report_id, candidate_content_hash,
                    round_number, numerical_validation_id, citation_validation_id,
                    lineage_validation_id, outcome, next_action, payload, evaluated_at
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                )
                ON CONFLICT (tenant_id, workspace_id, task_id, assessment_id)
                DO NOTHING
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    frozen.revalidation_id,
                    frozen.task_id,
                    frozen.assessment_id,
                    frozen.candidate_report_id,
                    frozen.candidate_content_hash,
                    frozen.round_number,
                    frozen.numerical_validation_id,
                    frozen.citation_validation_id,
                    frozen.lineage_validation_id,
                    frozen.outcome.value,
                    frozen.next_action.value,
                    Jsonb(frozen.model_dump(mode="json")),
                    frozen.evaluated_at,
                ),
            )
            row = connection.execute(
                """
                SELECT payload FROM atlas_research.report_repair_revalidations
                WHERE tenant_id = %s AND workspace_id = %s
                  AND task_id = %s AND assessment_id = %s
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    frozen.task_id,
                    frozen.assessment_id,
                ),
            ).fetchone()
            if row is None or dict(row[0]) != frozen.model_dump(mode="json"):
                raise ReportRepairConflictError(
                    "repair revalidation identity stores different immutable content"
                )
            connection.commit()

    def get_repair_revalidation(
        self,
        *,
        context: ArtifactCommandContext,
        revalidation_id: str,
    ) -> ReportRepairRevalidation | None:
        command = ArtifactCommandContext.model_validate(context)
        row = self._database.fetch_one(
            """
            SELECT task_id, assessment_id, candidate_report_id,
                   candidate_content_hash, round_number, numerical_validation_id,
                   citation_validation_id, lineage_validation_id, outcome,
                   next_action, evaluated_at, payload
            FROM atlas_research.report_repair_revalidations
            WHERE tenant_id = %s AND workspace_id = %s AND revalidation_id = %s
            """,
            (command.tenant_id, command.workspace_id, revalidation_id),
        )
        if row is None:
            return None
        try:
            revalidation = ReportRepairRevalidation.model_validate_json(dumps(dict(row[11])))
        except ValueError as error:
            raise ReportRepairIntegrityError("stored repair revalidation is invalid") from error
        if (
            revalidation.revalidation_id != revalidation_id
            or revalidation.task_id != row[0]
            or revalidation.assessment_id != row[1]
            or revalidation.candidate_report_id != row[2]
            or revalidation.candidate_content_hash != row[3]
            or revalidation.round_number != row[4]
            or revalidation.numerical_validation_id != row[5]
            or revalidation.citation_validation_id != row[6]
            or revalidation.lineage_validation_id != row[7]
            or revalidation.outcome.value != row[8]
            or revalidation.next_action.value != row[9]
            or revalidation.evaluated_at != row[10]
        ):
            raise ReportRepairIntegrityError("stored repair revalidation metadata mismatch")
        task = self.get_repair_task(context=command, task_id=revalidation.task_id)
        assessment = self.get_repair_assessment(
            context=command,
            assessment_id=revalidation.assessment_id,
        )
        if (
            task is None
            or assessment is None
            or (
                task.round_number != revalidation.round_number
                or assessment.task_id != task.task_id
                or assessment.candidate_report_id != revalidation.candidate_report_id
                or assessment.candidate_content_hash != revalidation.candidate_content_hash
            )
        ):
            raise ReportRepairIntegrityError("stored repair revalidation dependency mismatch")
        self._validate_repair_revalidation_dependencies(
            context=command,
            revalidation=revalidation,
        )
        return revalidation

    def list_repair_tasks_for_run(
        self,
        *,
        context: ArtifactCommandContext,
        run_id: str,
    ) -> tuple[ReportRepairTask, ...]:
        command = ArtifactCommandContext.model_validate(context)
        with self._database.connect(autocommit=True) as connection:
            rows = connection.execute(
                """
                SELECT task.task_id, report.run_id, task.round_number, task.created_at,
                       prior.task_id AS parent_task_id, expansion.expanded_run_id
                FROM atlas_research.report_repair_tasks AS task
                JOIN atlas_research.report_drafts AS report
                  ON report.tenant_id = task.tenant_id
                 AND report.workspace_id = task.workspace_id
                 AND report.report_id = task.original_report_id
                LEFT JOIN atlas_research.report_repair_revalidations AS prior
                  ON prior.tenant_id = task.tenant_id
                 AND prior.workspace_id = task.workspace_id
                 AND prior.revalidation_id = task.prior_revalidation_id
                LEFT JOIN atlas_research.report_repair_retrieval_expansions AS expansion
                  ON expansion.tenant_id = task.tenant_id
                 AND expansion.workspace_id = task.workspace_id
                 AND expansion.task_id = task.task_id
                WHERE task.tenant_id = %s AND task.workspace_id = %s
                LIMIT 129
                """,
                (command.tenant_id, command.workspace_id),
            ).fetchall()
        if len(rows) > 128:
            raise ReportRepairIntegrityError("repair task history exceeds projection bound")
        by_id = {str(row[0]): row for row in rows}
        related_ids = {
            str(row[0])
            for row in rows
            if str(row[1]) == run_id or (row[5] is not None and str(row[5]) == run_id)
        }
        changed = True
        while changed:
            changed = False
            for row in rows:
                task_id = str(row[0])
                parent_task_id = str(row[4]) if row[4] is not None else None
                if (
                    task_id in related_ids
                    and parent_task_id is not None
                    and parent_task_id in by_id
                    and parent_task_id not in related_ids
                ):
                    related_ids.add(parent_task_id)
                    changed = True
                elif parent_task_id in related_ids and task_id not in related_ids:
                    related_ids.add(task_id)
                    changed = True
        ordered_rows = sorted(
            (row for row in rows if str(row[0]) in related_ids),
            key=lambda row: (row[3], row[2], str(row[0])),
        )
        tasks: list[ReportRepairTask] = []
        for row in ordered_rows:
            task = self.get_repair_task(context=command, task_id=str(row[0]))
            if task is None:
                raise ReportRepairIntegrityError("repair task history is incomplete")
            tasks.append(task)
        return tuple(tasks)

    def get_repair_assessment_for_task(
        self,
        *,
        context: ArtifactCommandContext,
        task_id: str,
    ) -> ReportRepairAssessment | None:
        command = ArtifactCommandContext.model_validate(context)
        with self._database.connect(autocommit=True) as connection:
            rows = connection.execute(
                """
                SELECT assessment_id
                FROM atlas_research.report_repair_assessments
                WHERE tenant_id = %s AND workspace_id = %s AND task_id = %s
                ORDER BY evaluated_at ASC, assessment_id ASC
                LIMIT 2
                """,
                (command.tenant_id, command.workspace_id, task_id),
            ).fetchall()
        if len(rows) > 1:
            raise ReportRepairIntegrityError("repair task has multiple candidate assessments")
        if not rows:
            return None
        return self.get_repair_assessment(
            context=command,
            assessment_id=str(rows[0][0]),
        )

    def get_repair_revalidation_for_task(
        self,
        *,
        context: ArtifactCommandContext,
        task_id: str,
    ) -> ReportRepairRevalidation | None:
        command = ArtifactCommandContext.model_validate(context)
        with self._database.connect(autocommit=True) as connection:
            rows = connection.execute(
                """
                SELECT revalidation_id
                FROM atlas_research.report_repair_revalidations
                WHERE tenant_id = %s AND workspace_id = %s AND task_id = %s
                ORDER BY evaluated_at ASC, revalidation_id ASC
                LIMIT 2
                """,
                (command.tenant_id, command.workspace_id, task_id),
            ).fetchall()
        if len(rows) > 1:
            raise ReportRepairIntegrityError("repair task has multiple revalidations")
        if not rows:
            return None
        return self.get_repair_revalidation(
            context=command,
            revalidation_id=str(rows[0][0]),
        )

    def _validate_repair_round_chain(
        self,
        *,
        context: ArtifactCommandContext,
        task: ReportRepairTask,
    ) -> None:
        if task.prior_revalidation_id is None:
            return
        prior = self.get_repair_revalidation(
            context=context,
            revalidation_id=task.prior_revalidation_id,
        )
        if prior is None or (
            task.round_number != 2
            or prior.round_number != 1
            or prior.next_action is not ReportRepairNextAction.START_SECOND_REPAIR
            or prior.candidate_report_id != task.original_report_id
            or prior.candidate_content_hash != task.original_content_hash
            or prior.deterministic_failure_codes != task.deterministic_failure_codes
        ):
            raise ReportRepairIntegrityError("repair task round chain is invalid")

    def _validate_repair_retrieval_expansion(
        self,
        *,
        context: ArtifactCommandContext,
        expansion: ReportRepairRetrievalExpansion,
    ) -> None:
        task = self.get_repair_task(context=context, task_id=expansion.task_id)
        report_payload = self.get_report(context=context, report_id=expansion.original_report_id)
        original_snapshot = self.replay_snapshot(
            context=context,
            run_id=expansion.original_run_id,
        )
        expanded_snapshot = self.replay_snapshot(
            context=context,
            run_id=expansion.expanded_run_id,
        )
        if (
            task is None
            or report_payload is None
            or original_snapshot is None
            or expanded_snapshot is None
        ):
            raise ReportRepairIntegrityError("repair retrieval expansion dependency is not stored")
        try:
            report = ReportDraft.model_validate_json(dumps(report_payload))
        except ValueError as error:
            raise ReportRepairIntegrityError("repair retrieval report is invalid") from error
        expected_strategy = {
            ReportRepairFailureKind.MISSING_CITATION: (
                ReportRepairRetrievalStrategy.EXACT_CITATION_SEARCH
            ),
            ReportRepairFailureKind.MISSING_CONTRADICTION: (
                ReportRepairRetrievalStrategy.CONTRADICTION_PROBE
            ),
            ReportRepairFailureKind.STALE_EVIDENCE: (
                ReportRepairRetrievalStrategy.FRESHNESS_REFRESH
            ),
            ReportRepairFailureKind.ENTITY_MISMATCH: (
                ReportRepairRetrievalStrategy.ENTITY_RESOLUTION_PROBE
            ),
        }.get(task.failure_kind)
        original_query = original_snapshot.query
        expanded_query = expanded_snapshot.query
        if (
            task.original_report_id != report.report_id
            or report.run_id != expansion.original_run_id
            or expected_strategy is not expansion.strategy
            or original_snapshot.snapshot_hash != expansion.original_snapshot_hash
            or expanded_snapshot.snapshot_hash != expansion.expanded_snapshot_hash
            or research_query_hash(expanded_query) != expansion.expanded_query_hash
            or expanded_snapshot.result.outcome is not expansion.outcome
            or getattr(expanded_snapshot.result, "packet_id", None) != expansion.packet_id
        ):
            raise ReportRepairIntegrityError("repair retrieval expansion dependency mismatch")
        if (
            original_query.context.tenant_id != context.tenant_id
            or original_query.context.workspace_id != context.workspace_id
            or expanded_query.context.tenant_id != context.tenant_id
            or expanded_query.context.workspace_id != context.workspace_id
            or original_query.subject_ids != expanded_query.subject_ids
            or not set(original_query.document_version_ids).issubset(
                expanded_query.document_version_ids
            )
            or not set(original_query.chunk_set_ids).issubset(expanded_query.chunk_set_ids)
            or expanded_query.as_of < original_query.as_of
            or expanded_query.query_id == original_query.query_id
        ):
            raise ReportRepairIntegrityError("repair retrieval expansion scope is invalid")

    def _validate_repair_revalidation_dependencies(
        self,
        *,
        context: ArtifactCommandContext,
        revalidation: ReportRepairRevalidation,
    ) -> None:
        report_payload = self.get_report(
            context=context,
            report_id=revalidation.candidate_report_id,
        )
        if report_payload is None:
            raise ReportRepairIntegrityError("repair revalidation candidate is missing")
        try:
            report = ReportDraft.model_validate_json(dumps(report_payload))
        except ValueError as error:
            raise ReportRepairIntegrityError("repair revalidation candidate is invalid") from error
        if report_numerical_content_hash(report) != revalidation.candidate_content_hash:
            raise ReportRepairIntegrityError("repair revalidation candidate content mismatch")
        if revalidation.numerical_validation_id is not None:
            numerical = self.get_numerical_validation(
                context=context,
                report_id=revalidation.candidate_report_id,
            )
            if (
                numerical is None
                or numerical[0].validation_id != revalidation.numerical_validation_id
            ):
                raise ReportRepairIntegrityError("repair numerical revalidation is missing")
        if revalidation.citation_validation_id is not None:
            citation = self.get_citation_validation(
                context=context,
                report_id=revalidation.candidate_report_id,
            )
            if citation is None or citation.validation_id != revalidation.citation_validation_id:
                raise ReportRepairIntegrityError("repair citation revalidation is missing")
        if revalidation.lineage_validation_id is not None:
            lineage = self.get_lineage_validation(
                context=context,
                report_id=revalidation.candidate_report_id,
            )
            if lineage is None or lineage.validation_id != revalidation.lineage_validation_id:
                raise ReportRepairIntegrityError("repair lineage revalidation is missing")

    def _validate_repair_calculation_dependencies(
        self,
        *,
        context: ArtifactCommandContext,
        task: ReportRepairTask,
    ) -> None:
        if not task.authoritative_calculation_ids:
            return
        numerical = self.get_numerical_validation(
            context=context,
            report_id=task.original_report_id,
        )
        if numerical is None:
            raise ReportRepairIntegrityError(
                "repair authoritative numerical validation is not stored"
            )
        stored_ids = tuple(sorted(numerical[0].calculation_ids))
        if stored_ids != task.authoritative_calculation_ids:
            raise ReportRepairIntegrityError(
                "repair authoritative calculation dependencies do not match"
            )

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
