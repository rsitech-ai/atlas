"""Minimal durable research workflow interrupt/resume (no LangGraph)."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from enum import StrEnum
from hashlib import sha256
from json import dumps
from typing import Literal, Protocol, Self
from uuid import UUID, uuid4

from pydantic import Field, model_validator
from rsi_atlas_contracts import (
    CitationDependencyValidation,
    CitationRole,
    EvidencePacket,
    ReportDraft,
    ReportLineageValidation,
    ReportNumericalValidation,
    ReportRepairFailureKind,
    ResearchQuery,
    RetrievalAbstention,
    ReviewAction,
    ReviewDecision,
    SpecialistFinding,
)
from rsi_atlas_contracts.document_parsing import DocumentContractModel

from rsi_atlas_research.citation_dependencies import (
    CitationDependencyValidatorError,
    CitationSourceResolverError,
)
from rsi_atlas_research.numerical_reports import ReportNumericalValidatorError
from rsi_atlas_research.report_lineage import ReportLineageValidatorError
from rsi_atlas_research.service import ResearchOrchestrator

_NUMBER_TOKEN = re.compile(r"(?<![A-Za-z0-9_])[-+]?[0-9][0-9,.]*%?(?![A-Za-z0-9_])")


class WorkflowStep(StrEnum):
    PLANNED = "planned"
    RETRIEVED = "retrieved"
    SPECIALIST_DONE = "specialist_done"
    DRAFTED = "drafted"
    NUMERICALLY_VALIDATED = "numerically_validated"
    CITATIONS_VALIDATED = "citations_validated"
    LINEAGE_VALIDATED = "lineage_validated"
    AWAITING_HUMAN = "awaiting_human"
    REPAIR_REVIEW_REQUIRED = "repair_review_required"
    COMPLETED = "completed"
    ABORTED = "aborted"


_LINEAR: tuple[WorkflowStep, ...] = (
    WorkflowStep.PLANNED,
    WorkflowStep.RETRIEVED,
    WorkflowStep.SPECIALIST_DONE,
    WorkflowStep.DRAFTED,
    WorkflowStep.NUMERICALLY_VALIDATED,
    WorkflowStep.CITATIONS_VALIDATED,
    WorkflowStep.LINEAGE_VALIDATED,
    WorkflowStep.AWAITING_HUMAN,
    WorkflowStep.COMPLETED,
)


class WorkflowCheckpoint(DocumentContractModel):
    schema_version: Literal["rsi-atlas.research-workflow.v1"] = "rsi-atlas.research-workflow.v1"
    workflow_id: UUID
    query_id: UUID
    step: WorkflowStep
    run_id: str | None = None
    packet_id: str | None = None
    finding_task_id: str | None = None
    report_id: str | None = None
    numerical_validation_id: str | None = Field(
        default=None,
        pattern=r"^report-numerical-validation:[0-9a-f]{64}$",
    )
    lineage_validation_id: str | None = Field(
        default=None,
        pattern=r"^report-lineage-validation:[0-9a-f]{64}$",
    )
    citation_validation_id: str | None = Field(
        default=None,
        pattern=r"^citation-dependency-validation:[0-9a-f]{64}$",
    )
    repair_task_id: str | None = Field(
        default=None,
        pattern=r"^report-repair:[0-9a-f]{64}$",
    )
    repair_revalidation_id: str | None = Field(
        default=None,
        pattern=r"^report-repair-revalidation:[0-9a-f]{64}$",
    )
    detail: str = Field(default="", max_length=512)
    updated_at: datetime

    @model_validator(mode="after")
    def repair_review_binding_is_complete(self) -> Self:
        repair_bound = self.repair_task_id is not None and self.repair_revalidation_id is not None
        if (self.repair_task_id is None) != (self.repair_revalidation_id is None):
            raise ValueError("repair review binding is incomplete")
        if self.step is WorkflowStep.REPAIR_REVIEW_REQUIRED and (
            not repair_bound or self.report_id is None
        ):
            raise ValueError("repair review binding is incomplete")
        if repair_bound and self.step not in {
            WorkflowStep.REPAIR_REVIEW_REQUIRED,
            WorkflowStep.ABORTED,
        }:
            raise ValueError("repair review binding is invalid for workflow step")
        if repair_bound and any(
            (
                self.numerical_validation_id,
                self.citation_validation_id,
                self.lineage_validation_id,
            )
        ):
            raise ValueError("repair review cannot retain validator bindings")
        return self


class WorkflowAttempt(DocumentContractModel):
    """Checkpoint plus optional payloads needed to resume after process restart."""

    schema_version: Literal["rsi-atlas.research-workflow-attempt.v1"] = (
        "rsi-atlas.research-workflow-attempt.v1"
    )
    checkpoint: WorkflowCheckpoint
    title: str = Field(default="", max_length=256)
    query: ResearchQuery | None = None
    packet: EvidencePacket | None = None
    finding: SpecialistFinding | None = None
    report: ReportDraft | None = None
    numerical_validation: ReportNumericalValidation | None = None
    citation_validation: CitationDependencyValidation | None = None
    lineage_validation: ReportLineageValidation | None = None


def workflow_id_for_query(*, query_id: UUID, seed: str = "research_linear_v1") -> UUID:
    digest = sha256(f"{seed}:{query_id}".encode()).hexdigest()
    return UUID(digest[:32])


class WorkflowStore(Protocol):
    def save(self, attempt: WorkflowAttempt) -> None: ...

    def get(self, workflow_id: UUID) -> WorkflowAttempt | None: ...

    def list(self, *, limit: int = 50, subject_id: str | None = None) -> list[WorkflowAttempt]: ...


class InMemoryWorkflowStore:
    """Process-local attempt store for development / tests."""

    def __init__(self) -> None:
        self._rows: dict[UUID, WorkflowAttempt] = {}

    def save(self, attempt: WorkflowAttempt) -> None:
        existing = self._rows.get(attempt.checkpoint.workflow_id)
        if existing is not None:
            # Preserve previously saved payloads when a later save omits them.
            clear_validation_state = attempt.checkpoint.repair_task_id is not None
            attempt = attempt.model_copy(
                update={
                    "query": attempt.query or existing.query,
                    "packet": attempt.packet or existing.packet,
                    "finding": attempt.finding or existing.finding,
                    "report": attempt.report or existing.report,
                    "numerical_validation": (
                        attempt.numerical_validation
                        if clear_validation_state
                        else attempt.numerical_validation or existing.numerical_validation
                    ),
                    "lineage_validation": (
                        attempt.lineage_validation
                        if clear_validation_state
                        else attempt.lineage_validation or existing.lineage_validation
                    ),
                    "citation_validation": (
                        attempt.citation_validation
                        if clear_validation_state
                        else attempt.citation_validation or existing.citation_validation
                    ),
                    "title": attempt.title or existing.title,
                }
            )
        self._rows[attempt.checkpoint.workflow_id] = attempt

    def get(self, workflow_id: UUID) -> WorkflowAttempt | None:
        return self._rows.get(workflow_id)

    def list(self, *, limit: int = 50, subject_id: str | None = None) -> list[WorkflowAttempt]:
        rows = sorted(
            (
                item
                for item in self._rows.values()
                if subject_id is None
                or (item.query is not None and subject_id in item.query.subject_ids)
            ),
            key=lambda item: item.checkpoint.updated_at,
            reverse=True,
        )
        return rows[: max(1, min(limit, 201))]


class PostgresWorkflowStore:
    """Postgres-backed attempt store (durable interrupt/resume)."""

    def __init__(self, *, repository: object, context: object) -> None:
        # repository: WorkflowRepository; context: ArtifactCommandContext
        # Typed loosely so research stays free of a hard storage package edge.
        self._repository = repository
        self._context = context

    def save(self, attempt: WorkflowAttempt) -> None:
        checkpoint = attempt.checkpoint
        self._repository.save_attempt(  # type: ignore[attr-defined]
            context=self._context,
            workflow_id=checkpoint.workflow_id,
            query_id=checkpoint.query_id,
            step=checkpoint.step.value,
            updated_at=checkpoint.updated_at,
            checkpoint=checkpoint.model_dump(mode="json"),
            title=attempt.title,
            detail=checkpoint.detail,
            run_id=checkpoint.run_id,
            packet_id=checkpoint.packet_id,
            finding_task_id=checkpoint.finding_task_id,
            report_id=checkpoint.report_id,
            repair_task_id=checkpoint.repair_task_id,
            repair_revalidation_id=checkpoint.repair_revalidation_id,
            query_payload=attempt.query.model_dump(mode="json") if attempt.query else None,
            packet_payload=attempt.packet.model_dump(mode="json") if attempt.packet else None,
            finding_payload=attempt.finding.model_dump(mode="json") if attempt.finding else None,
            report_payload=attempt.report.model_dump(mode="json") if attempt.report else None,
            numerical_validation_id=checkpoint.numerical_validation_id,
            numerical_validation_payload=(
                attempt.numerical_validation.model_dump(mode="json")
                if attempt.numerical_validation
                else None
            ),
            lineage_validation_id=checkpoint.lineage_validation_id,
            lineage_validation_payload=(
                attempt.lineage_validation.model_dump(mode="json")
                if attempt.lineage_validation
                else None
            ),
            citation_validation_id=checkpoint.citation_validation_id,
            citation_validation_payload=(
                attempt.citation_validation.model_dump(mode="json")
                if attempt.citation_validation
                else None
            ),
        )

    def get(self, workflow_id: UUID) -> WorkflowAttempt | None:
        row = self._repository.get_attempt(  # type: ignore[attr-defined]
            context=self._context, workflow_id=workflow_id
        )
        if row is None:
            return None
        return _attempt_from_row(row)

    def list(self, *, limit: int = 50, subject_id: str | None = None) -> list[WorkflowAttempt]:
        rows = self._repository.list_attempts(  # type: ignore[attr-defined]
            context=self._context,
            limit=limit,
            subject_id=subject_id,
        )
        return [
            WorkflowAttempt(
                checkpoint=WorkflowCheckpoint.model_validate_json(dumps(row["checkpoint"])),
                title=str(row.get("title") or ""),
                query=(
                    ResearchQuery.model_validate_json(dumps(row["query_payload"]))
                    if row.get("query_payload") is not None
                    else None
                ),
            )
            for row in rows
        ]


def _attempt_from_row(row: dict[str, object]) -> WorkflowAttempt:
    checkpoint = WorkflowCheckpoint.model_validate_json(dumps(row["checkpoint"]))
    if checkpoint.numerical_validation_id != row.get("numerical_validation_id"):
        raise ValueError("workflow numerical validation metadata mismatch")
    if checkpoint.lineage_validation_id != row.get("lineage_validation_id"):
        raise ValueError("workflow lineage validation metadata mismatch")
    if checkpoint.citation_validation_id != row.get("citation_validation_id"):
        raise ValueError("workflow citation validation metadata mismatch")
    if checkpoint.repair_task_id != row.get("repair_task_id"):
        raise ValueError("workflow repair task metadata mismatch")
    if checkpoint.repair_revalidation_id != row.get("repair_revalidation_id"):
        raise ValueError("workflow repair revalidation metadata mismatch")
    query = (
        ResearchQuery.model_validate_json(dumps(row["query_payload"]))
        if row.get("query_payload") is not None
        else None
    )
    packet = (
        EvidencePacket.model_validate_json(dumps(row["packet_payload"]))
        if row.get("packet_payload") is not None
        else None
    )
    finding = (
        SpecialistFinding.model_validate_json(dumps(row["finding_payload"]))
        if row.get("finding_payload") is not None
        else None
    )
    report = (
        ReportDraft.model_validate_json(dumps(row["report_payload"]))
        if row.get("report_payload") is not None
        else None
    )
    numerical_validation = (
        ReportNumericalValidation.model_validate_json(dumps(row["numerical_validation_payload"]))
        if row.get("numerical_validation_payload") is not None
        else None
    )
    if (checkpoint.numerical_validation_id is None) != (numerical_validation is None):
        raise ValueError("workflow numerical validation payload is incomplete")
    if numerical_validation is not None and (
        numerical_validation.validation_id != checkpoint.numerical_validation_id
        or numerical_validation.report_id != checkpoint.report_id
    ):
        raise ValueError("workflow numerical validation payload mismatch")
    lineage_validation = (
        ReportLineageValidation.model_validate_json(dumps(row["lineage_validation_payload"]))
        if row.get("lineage_validation_payload") is not None
        else None
    )
    if (checkpoint.lineage_validation_id is None) != (lineage_validation is None):
        raise ValueError("workflow lineage validation payload is incomplete")
    if lineage_validation is not None and (
        lineage_validation.validation_id != checkpoint.lineage_validation_id
        or lineage_validation.report_id != checkpoint.report_id
        or lineage_validation.numerical_validation_id != checkpoint.numerical_validation_id
    ):
        raise ValueError("workflow lineage validation payload mismatch")
    citation_validation = (
        CitationDependencyValidation.model_validate_json(dumps(row["citation_validation_payload"]))
        if row.get("citation_validation_payload") is not None
        else None
    )
    if (checkpoint.citation_validation_id is None) != (citation_validation is None):
        raise ValueError("workflow citation validation payload is incomplete")
    if citation_validation is not None and (
        citation_validation.validation_id != checkpoint.citation_validation_id
        or citation_validation.report_id != checkpoint.report_id
    ):
        raise ValueError("workflow citation validation payload mismatch")
    return WorkflowAttempt(
        checkpoint=checkpoint,
        title=str(row.get("title") or ""),
        query=query,
        packet=packet,
        finding=finding,
        report=report,
        numerical_validation=numerical_validation,
        citation_validation=citation_validation,
        lineage_validation=lineage_validation,
    )


class WorkflowInterrupted(RuntimeError):
    """Raised when a human interrupt pauses the linear DAG."""

    def __init__(self, checkpoint: WorkflowCheckpoint) -> None:
        super().__init__(f"workflow interrupted at {checkpoint.step.value}")
        self.checkpoint = checkpoint


class ReportValidationFailure(RuntimeError):
    """Typed repair authority derived from a deterministic validator stage."""

    def __init__(
        self,
        *,
        failure_kind: ReportRepairFailureKind,
        affected_section_ids: tuple[str, ...],
        deterministic_failure_codes: tuple[str, ...],
    ) -> None:
        if not affected_section_ids or len(set(affected_section_ids)) != len(affected_section_ids):
            raise ValueError("validation failure requires unique affected sections")
        if not deterministic_failure_codes:
            raise ValueError("validation failure requires deterministic codes")
        super().__init__(deterministic_failure_codes[0])
        self.failure_kind = failure_kind
        self.affected_section_ids = affected_section_ids
        self.deterministic_failure_codes = deterministic_failure_codes


class ResearchWorkflow:
    """Linear retrieve → specialist → draft → await human; resume from last step."""

    def __init__(
        self,
        *,
        orchestrator: ResearchOrchestrator,
        store: WorkflowStore | None = None,
        interrupt_after: WorkflowStep | None = WorkflowStep.DRAFTED,
    ) -> None:
        self._orchestrator = orchestrator
        self._store: WorkflowStore = store or InMemoryWorkflowStore()
        self._interrupt_after = interrupt_after

    def start(
        self,
        *,
        query: ResearchQuery,
        title: str,
        now: datetime | None = None,
    ) -> WorkflowCheckpoint:
        recorded = now or datetime.now(UTC)
        wf_id = workflow_id_for_query(query_id=query.query_id)
        checkpoint = WorkflowCheckpoint(
            workflow_id=wf_id,
            query_id=query.query_id,
            step=WorkflowStep.PLANNED,
            updated_at=recorded,
        )
        self._persist(checkpoint, query=query, title=title)
        return self.resume(query=query, title=title, now=recorded)

    def resume(
        self,
        *,
        query: ResearchQuery,
        title: str,
        workflow_id: UUID | None = None,
        now: datetime | None = None,
        human_decision: ReviewDecision | None = None,
    ) -> WorkflowCheckpoint:
        recorded = now or datetime.now(UTC)
        wf_id = workflow_id or workflow_id_for_query(query_id=query.query_id)
        attempt = self._store.get(wf_id)
        if attempt is None:
            checkpoint = WorkflowCheckpoint(
                workflow_id=wf_id,
                query_id=query.query_id,
                step=WorkflowStep.PLANNED,
                updated_at=recorded,
            )
            attempt = WorkflowAttempt(checkpoint=checkpoint, query=query, title=title)
        else:
            checkpoint = attempt.checkpoint
            title = title or attempt.title
            if attempt.query is None:
                attempt = attempt.model_copy(update={"query": query, "title": title})

        if checkpoint.step is WorkflowStep.COMPLETED:
            self._require_numerical_validation(wf_id, checkpoint)
            self._require_citation_validation(wf_id, checkpoint)
            self._require_lineage_validation(wf_id, checkpoint)
            return checkpoint
        if checkpoint.step is WorkflowStep.ABORTED:
            raise RuntimeError("workflow aborted")

        if checkpoint.step is WorkflowStep.PLANNED:
            result = self._orchestrator.retrieve(query=query, now=recorded)
            if isinstance(result, RetrievalAbstention):
                checkpoint = checkpoint.model_copy(
                    update={
                        "step": WorkflowStep.ABORTED,
                        "run_id": result.run_id,
                        "detail": result.reason,
                        "updated_at": recorded,
                    }
                )
                self._persist(checkpoint, query=query, title=title)
                return checkpoint
            checkpoint = checkpoint.model_copy(
                update={
                    "step": WorkflowStep.RETRIEVED,
                    "run_id": result.run_id,
                    "packet_id": result.packet_id,
                    "updated_at": recorded,
                }
            )
            self._persist(checkpoint, query=query, title=title, packet=result)
            if self._should_interrupt(WorkflowStep.RETRIEVED):
                raise WorkflowInterrupted(checkpoint)

        if checkpoint.step is WorkflowStep.RETRIEVED:
            packet = self._require_packet(wf_id, checkpoint)
            finding = self._orchestrator.run_document_specialist(
                query=query, packet=packet, now=recorded
            )
            checkpoint = checkpoint.model_copy(
                update={
                    "step": WorkflowStep.SPECIALIST_DONE,
                    "finding_task_id": finding.task_id,
                    "updated_at": recorded,
                }
            )
            self._persist(checkpoint, query=query, title=title, packet=packet, finding=finding)
            if self._should_interrupt(WorkflowStep.SPECIALIST_DONE):
                raise WorkflowInterrupted(checkpoint)

        if checkpoint.step is WorkflowStep.SPECIALIST_DONE:
            packet = self._require_packet(wf_id, checkpoint)
            finding = self._require_finding(wf_id, checkpoint)
            report = self._orchestrator.draft_report(
                query=query, packet=packet, finding=finding, title=title, now=recorded
            )
            checkpoint = checkpoint.model_copy(
                update={
                    "step": WorkflowStep.DRAFTED,
                    "report_id": report.report_id,
                    "updated_at": recorded,
                }
            )
            self._persist(
                checkpoint,
                query=query,
                title=title,
                packet=packet,
                finding=finding,
                report=report,
            )

        if checkpoint.step is WorkflowStep.DRAFTED:
            report = self._require_report(wf_id, checkpoint)
            try:
                validation = self._orchestrator.validate_report_numbers(
                    report=report,
                    now=recorded,
                )
            except ReportNumericalValidatorError as error:
                raise _numerical_validation_failure(report) from error
            checkpoint = checkpoint.model_copy(
                update={
                    "step": WorkflowStep.NUMERICALLY_VALIDATED,
                    "numerical_validation_id": validation.validation_id,
                    "updated_at": recorded,
                }
            )
            self._persist(
                checkpoint,
                query=query,
                title=title,
                report=report,
                numerical_validation=validation,
            )
        if checkpoint.step is WorkflowStep.NUMERICALLY_VALIDATED:
            report = self._require_report(wf_id, checkpoint)
            numerical = self._require_numerical_validation(wf_id, checkpoint)
            try:
                citation_validation = self._orchestrator.validate_report_citations(
                    report=report,
                    now=recorded,
                )
            except (CitationDependencyValidatorError, CitationSourceResolverError) as error:
                raise _citation_validation_failure(report) from error
            checkpoint = checkpoint.model_copy(
                update={
                    "step": WorkflowStep.CITATIONS_VALIDATED,
                    "citation_validation_id": citation_validation.validation_id,
                    "updated_at": recorded,
                }
            )
            self._persist(
                checkpoint,
                query=query,
                title=title,
                report=report,
                numerical_validation=numerical,
                citation_validation=citation_validation,
            )
        if checkpoint.step is WorkflowStep.CITATIONS_VALIDATED:
            report = self._require_report(wf_id, checkpoint)
            numerical = self._require_numerical_validation(wf_id, checkpoint)
            citation_validation = self._require_citation_validation(wf_id, checkpoint)
            try:
                lineage = self._orchestrator.validate_report_lineage(
                    report=report,
                    numerical=numerical,
                    now=recorded,
                )
            except ReportLineageValidatorError as error:
                raise _lineage_validation_failure(report) from error
            checkpoint = checkpoint.model_copy(
                update={
                    "step": WorkflowStep.LINEAGE_VALIDATED,
                    "lineage_validation_id": lineage.validation_id,
                    "updated_at": recorded,
                }
            )
            self._persist(
                checkpoint,
                query=query,
                title=title,
                report=report,
                numerical_validation=numerical,
                citation_validation=citation_validation,
                lineage_validation=lineage,
            )
            if self._should_interrupt(WorkflowStep.LINEAGE_VALIDATED):
                checkpoint = checkpoint.model_copy(
                    update={"step": WorkflowStep.AWAITING_HUMAN, "updated_at": recorded}
                )
                self._persist(
                    checkpoint,
                    query=query,
                    title=title,
                    report=report,
                    numerical_validation=numerical,
                    citation_validation=citation_validation,
                    lineage_validation=lineage,
                )
                raise WorkflowInterrupted(checkpoint)

        if checkpoint.step is WorkflowStep.REPAIR_REVIEW_REQUIRED:
            if human_decision is None:
                raise WorkflowInterrupted(checkpoint)
            if human_decision.report_id != checkpoint.report_id:
                raise RuntimeError("review decision report_id mismatch")
            if human_decision.action not in {
                ReviewAction.REJECT,
                ReviewAction.MARK_UNRESOLVED,
            }:
                raise RuntimeError("failed repair requires a non-publishing review action")
            report = self._require_report(wf_id, checkpoint)
            self._orchestrator.review_report(
                query=query,
                report=report,
                action=human_decision.action,
                rationale=human_decision.rationale,
                decision_id=human_decision.decision_id,
                now=recorded,
            )
            checkpoint = checkpoint.model_copy(
                update={"step": WorkflowStep.ABORTED, "updated_at": recorded}
            )
            self._persist(
                checkpoint,
                query=query,
                title=title,
                report=report,
            )
            return checkpoint

        if checkpoint.step is WorkflowStep.AWAITING_HUMAN:
            if human_decision is None:
                raise WorkflowInterrupted(checkpoint)
            if human_decision.report_id != checkpoint.report_id:
                raise RuntimeError("review decision report_id mismatch")
            report = self._require_report(wf_id, checkpoint)
            validation = self._require_numerical_validation(wf_id, checkpoint)
            citation_validation = self._require_citation_validation(wf_id, checkpoint)
            lineage = self._require_lineage_validation(wf_id, checkpoint)
            self._orchestrator.review_report(
                query=query,
                report=report,
                action=human_decision.action,
                rationale=human_decision.rationale,
                decision_id=human_decision.decision_id,
                now=recorded,
            )
            checkpoint = checkpoint.model_copy(
                update={"step": WorkflowStep.COMPLETED, "updated_at": recorded}
            )
            self._persist(
                checkpoint,
                query=query,
                title=title,
                report=report,
                numerical_validation=validation,
                citation_validation=citation_validation,
                lineage_validation=lineage,
            )
            return checkpoint

        if checkpoint.step is WorkflowStep.LINEAGE_VALIDATED:
            validation = self._require_numerical_validation(wf_id, checkpoint)
            citation_validation = self._require_citation_validation(wf_id, checkpoint)
            lineage = self._require_lineage_validation(wf_id, checkpoint)
            checkpoint = checkpoint.model_copy(
                update={"step": WorkflowStep.AWAITING_HUMAN, "updated_at": recorded}
            )
            self._persist(
                checkpoint,
                query=query,
                title=title,
                numerical_validation=validation,
                citation_validation=citation_validation,
                lineage_validation=lineage,
            )
            raise WorkflowInterrupted(checkpoint)

        return checkpoint

    def get(self, workflow_id: UUID) -> WorkflowAttempt | None:
        return self._store.get(workflow_id)

    def list(self, *, limit: int = 50, subject_id: str | None = None) -> list[WorkflowAttempt]:
        return self._store.list(limit=limit, subject_id=subject_id)

    def _persist(
        self,
        checkpoint: WorkflowCheckpoint,
        *,
        query: ResearchQuery | None = None,
        title: str = "",
        packet: EvidencePacket | None = None,
        finding: SpecialistFinding | None = None,
        report: ReportDraft | None = None,
        numerical_validation: ReportNumericalValidation | None = None,
        citation_validation: CitationDependencyValidation | None = None,
        lineage_validation: ReportLineageValidation | None = None,
    ) -> None:
        self._store.save(
            WorkflowAttempt(
                checkpoint=checkpoint,
                title=title,
                query=query,
                packet=packet,
                finding=finding,
                report=report,
                numerical_validation=numerical_validation,
                citation_validation=citation_validation,
                lineage_validation=lineage_validation,
            )
        )

    def _should_interrupt(self, step: WorkflowStep) -> bool:
        if self._interrupt_after is None:
            return False
        try:
            return _LINEAR.index(step) >= _LINEAR.index(self._interrupt_after)
        except ValueError:
            return False

    def _require_packet(self, workflow_id: UUID, checkpoint: WorkflowCheckpoint) -> EvidencePacket:
        attempt = self._store.get(workflow_id)
        if (
            checkpoint.packet_id is None
            or attempt is None
            or attempt.packet is None
            or attempt.packet.packet_id != checkpoint.packet_id
        ):
            raise RuntimeError("missing packet for resume; re-run retrieve step")
        return attempt.packet

    def _require_finding(
        self, workflow_id: UUID, checkpoint: WorkflowCheckpoint
    ) -> SpecialistFinding:
        attempt = self._store.get(workflow_id)
        if (
            checkpoint.finding_task_id is None
            or attempt is None
            or attempt.finding is None
            or attempt.finding.task_id != checkpoint.finding_task_id
        ):
            raise RuntimeError("missing finding for resume")
        return attempt.finding

    def _require_report(self, workflow_id: UUID, checkpoint: WorkflowCheckpoint) -> ReportDraft:
        attempt = self._store.get(workflow_id)
        if (
            checkpoint.report_id is None
            or attempt is None
            or attempt.report is None
            or attempt.report.report_id != checkpoint.report_id
        ):
            raise RuntimeError("missing report for resume")
        return attempt.report

    def _require_numerical_validation(
        self, workflow_id: UUID, checkpoint: WorkflowCheckpoint
    ) -> ReportNumericalValidation:
        attempt = self._store.get(workflow_id)
        if (
            checkpoint.numerical_validation_id is None
            or attempt is None
            or attempt.numerical_validation is None
            or attempt.numerical_validation.validation_id != checkpoint.numerical_validation_id
            or attempt.numerical_validation.report_id != checkpoint.report_id
        ):
            raise RuntimeError("missing numerical validation for resume")
        return attempt.numerical_validation

    def _require_lineage_validation(
        self, workflow_id: UUID, checkpoint: WorkflowCheckpoint
    ) -> ReportLineageValidation:
        attempt = self._store.get(workflow_id)
        if (
            checkpoint.lineage_validation_id is None
            or attempt is None
            or attempt.lineage_validation is None
            or attempt.lineage_validation.validation_id != checkpoint.lineage_validation_id
            or attempt.lineage_validation.report_id != checkpoint.report_id
            or attempt.lineage_validation.numerical_validation_id
            != checkpoint.numerical_validation_id
        ):
            raise RuntimeError("missing report lineage validation for resume")
        return attempt.lineage_validation

    def _require_citation_validation(
        self, workflow_id: UUID, checkpoint: WorkflowCheckpoint
    ) -> CitationDependencyValidation:
        attempt = self._store.get(workflow_id)
        if (
            checkpoint.citation_validation_id is None
            or attempt is None
            or attempt.citation_validation is None
            or attempt.citation_validation.validation_id != checkpoint.citation_validation_id
            or attempt.citation_validation.report_id != checkpoint.report_id
        ):
            raise RuntimeError("missing citation dependency validation for resume")
        return attempt.citation_validation


def _assertion_sections(report: ReportDraft) -> tuple[str, ...]:
    return tuple(section.section_id for section in report.sections if section.assertion_ids)


def _numerical_validation_failure(report: ReportDraft) -> ReportValidationFailure:
    affected = tuple(
        section.section_id for section in report.sections if _NUMBER_TOKEN.search(section.prose)
    )
    return ReportValidationFailure(
        failure_kind=ReportRepairFailureKind.NUMERICAL_MISMATCH,
        affected_section_ids=affected or _assertion_sections(report),
        deterministic_failure_codes=("numerical_validation_failed",),
    )


def _citation_validation_failure(report: ReportDraft) -> ReportValidationFailure:
    directly_supported = {
        item.assertion_id for item in report.citations if item.role is CitationRole.DIRECT_SUPPORT
    }
    missing = tuple(
        section.section_id
        for section in report.sections
        if any(item not in directly_supported for item in section.assertion_ids)
    )
    cited_assertions = {item.assertion_id for item in report.citations}
    implicated = tuple(
        section.section_id
        for section in report.sections
        if any(item in cited_assertions for item in section.assertion_ids)
    )
    return ReportValidationFailure(
        failure_kind=ReportRepairFailureKind.MISSING_CITATION,
        affected_section_ids=missing or implicated or _assertion_sections(report),
        deterministic_failure_codes=("citation_validation_failed",),
    )


def _lineage_validation_failure(report: ReportDraft) -> ReportValidationFailure:
    assertion_by_id = {item.assertion_id: item for item in report.assertions}
    directly_supported = {
        item.assertion_id for item in report.citations if item.role is CitationRole.DIRECT_SUPPORT
    }
    missing_citations = tuple(
        section.section_id
        for section in report.sections
        if any(item not in directly_supported for item in section.assertion_ids)
    )
    unsupported = tuple(
        section.section_id
        for section in report.sections
        if " ".join(
            assertion_by_id[item].statement
            for item in section.assertion_ids
            if item in assertion_by_id
        ).strip()
        != section.prose.strip()
    )
    return ReportValidationFailure(
        failure_kind=(
            ReportRepairFailureKind.MISSING_CITATION
            if missing_citations
            else ReportRepairFailureKind.UNSUPPORTED_CLAIM
        ),
        affected_section_ids=(missing_citations or unsupported or _assertion_sections(report)),
        deterministic_failure_codes=("lineage_validation_failed",),
    )


def checkpoint_fingerprint(checkpoint: WorkflowCheckpoint) -> str:
    return sha256(
        dumps(checkpoint.model_dump(mode="json"), sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def new_workflow_id() -> UUID:
    return uuid4()


__all__ = [
    "InMemoryWorkflowStore",
    "PostgresWorkflowStore",
    "ReportValidationFailure",
    "ResearchWorkflow",
    "WorkflowAttempt",
    "WorkflowCheckpoint",
    "WorkflowInterrupted",
    "WorkflowStep",
    "WorkflowStore",
    "checkpoint_fingerprint",
    "new_workflow_id",
    "workflow_id_for_query",
]
