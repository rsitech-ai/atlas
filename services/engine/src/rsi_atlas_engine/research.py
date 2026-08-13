"""Wire research orchestrator + durable workflow from the local runtime."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from json import dumps
from threading import Lock
from typing import Any
from uuid import UUID

from rsi_atlas_contracts import (
    ArtifactCommandContext,
    EvidencePacket,
    ReportDraft,
    ReportRepairNextAction,
    ReportRepairRetrievalExpansion,
    ReportRepairSectionEdit,
    ResearchQuery,
    RetrievalAbstention,
    RetrievalReplayComparison,
    ReviewAction,
    ReviewDecision,
    SafeModeCapability,
    SpecialistFinding,
    research_query_hash,
)
from rsi_atlas_ingestion.embedding import OfflineArtifactUnavailable
from rsi_atlas_ingestion.embedding.resolve import Embedder, resolve_embedder
from rsi_atlas_recovery import SafeModeBlocked, SafeModeController
from rsi_atlas_research import (
    AUTOMATED_DEVELOPMENT_QUALIFICATION_HASH,
    CitationDependencyValidator,
    DeterministicCalculator,
    PostgresWorkflowStore,
    ReportLineageValidator,
    ReportNumericalValidator,
    ReportRepairCoordinator,
    ReportRepairRetrievalRequired,
    ReportRepairWorkflowResult,
    ResearchOrchestrator,
    ResearchWorkflow,
    StoredCitationSourceResolver,
    WorkflowAttempt,
    WorkflowCheckpoint,
    WorkflowInterrupted,
    WorkflowStep,
    create_report_repair_retrieval_expansion,
)
from rsi_atlas_research.workflow import ReportValidationFailure, workflow_id_for_query
from rsi_atlas_retrieval import (
    DenseQueryUnavailable,
    HybridRetrievalService,
    compare_retrieval_snapshot_without_rerank,
    recompute_retrieval_snapshot,
)
from rsi_atlas_storage import (
    DatabaseSettings,
    DocumentProcessingRepository,
    MigrationRunner,
    PostgresDatabase,
    RetrievalResearchRepository,
    WorkflowRepository,
)
from rsi_atlas_storage.retrieval_research_repository import (
    ReviewDecisionConflictError,
)

from rsi_atlas_engine.research_projection import (
    ResearchContextProjection,
    ResearchProjectionService,
    ResearchWorkflowDetail,
)
from rsi_atlas_engine.runtime import RuntimePaths
from rsi_atlas_engine.safe_mode import apply_or_verify_migrations, runtime_safe_mode

_DATABASE_CONNECT_TIMEOUT_SECONDS = 1
_DATABASE_STATEMENT_TIMEOUT_MS = 10_000
_DATABASE_LOCK_TIMEOUT_MS = 5_000
_DATABASE_TRANSACTION_TIMEOUT_MS = 15_000


class _LazySafeModeEmbedder:
    def __init__(
        self,
        *,
        safe_mode: SafeModeController,
        resolver: Callable[[], Embedder],
    ) -> None:
        self._safe_mode = safe_mode
        self._resolver = resolver
        self._lock = Lock()
        self._embedder: Embedder | None = None

    def embed_text(self, text: str) -> tuple[float, ...]:
        try:
            self._safe_mode.require(SafeModeCapability.MODELS)
            embedder = self._embedder
            if embedder is None:
                with self._lock:
                    self._safe_mode.require(SafeModeCapability.MODELS)
                    if self._embedder is None:
                        self._embedder = self._resolver()
                    embedder = self._embedder
            return embedder.embed_text(text)
        except (OfflineArtifactUnavailable, SafeModeBlocked) as error:
            raise DenseQueryUnavailable("dense_query_embedding_unavailable") from error


@dataclass(frozen=True, slots=True)
class ResearchServices:
    orchestrator: ResearchOrchestrator
    database: PostgresDatabase
    workflow_repository: WorkflowRepository
    research_repository: RetrievalResearchRepository
    safe_mode: SafeModeController
    processing_repository: DocumentProcessingRepository | None = None

    @classmethod
    def from_environment(
        cls,
        *,
        environ: Mapping[str, str] | None = None,
        database_conninfo: str | None = None,
        safe_mode: SafeModeController | None = None,
    ) -> ResearchServices:
        values = os.environ if environ is None else environ
        paths = RuntimePaths.from_environment(environ=values)
        socket_directory = paths.data_root / "postgres" / "socket"
        conninfo = database_conninfo or (
            f"host='{socket_directory}' port=5432 user='atlas' dbname='atlas'"
        )
        settings = DatabaseSettings.from_conninfo(
            conninfo,
            connect_timeout_seconds=_DATABASE_CONNECT_TIMEOUT_SECONDS,
            statement_timeout_ms=_DATABASE_STATEMENT_TIMEOUT_MS,
            lock_timeout_ms=_DATABASE_LOCK_TIMEOUT_MS,
            transaction_timeout_ms=_DATABASE_TRANSACTION_TIMEOUT_MS,
        )
        database = PostgresDatabase(settings)
        controller = safe_mode or runtime_safe_mode(environ=values)
        apply_or_verify_migrations(
            MigrationRunner(database, paths.migration_root),
            controller,
        )
        processing = DocumentProcessingRepository(database)
        embedder = _LazySafeModeEmbedder(
            safe_mode=controller,
            resolver=resolve_embedder,
        )

        retrieval = HybridRetrievalService(
            processing=processing,
            embed_text=embedder.embed_text,
        )
        research_repository = RetrievalResearchRepository(database)
        orchestrator = ResearchOrchestrator(
            retrieval=retrieval,
            store=research_repository,  # type: ignore[arg-type]
            numerical_validator=ReportNumericalValidator(
                calculator=DeterministicCalculator(
                    qualification_hash=AUTOMATED_DEVELOPMENT_QUALIFICATION_HASH
                )
            ),
            citation_validator=CitationDependencyValidator(),
            citation_source_resolver=StoredCitationSourceResolver(processing=processing),
            lineage_validator=ReportLineageValidator(),
        )
        return cls(
            orchestrator=orchestrator,
            database=database,
            workflow_repository=WorkflowRepository(database),
            research_repository=research_repository,
            safe_mode=controller,
            processing_repository=processing,
        )

    def workflow_for(self, context: ArtifactCommandContext) -> ResearchWorkflow:
        store = PostgresWorkflowStore(
            repository=self.workflow_repository,
            context=context,
        )
        return ResearchWorkflow(orchestrator=self.orchestrator, store=store)

    def repair_coordinator(self) -> ReportRepairCoordinator:
        return ReportRepairCoordinator(
            store=self.research_repository,
            validators=self.orchestrator,
        )


@dataclass(frozen=True, slots=True)
class SubjectReportAuthority:
    checkpoint: WorkflowCheckpoint
    query: ResearchQuery
    finding: SpecialistFinding
    report: ReportDraft
    review: ReviewDecision | None


class ResearchFacade:
    """ResearchPort + workflow start/resume over durable Postgres attempts."""

    def __init__(self, services: ResearchServices) -> None:
        self._services = services
        self._projection = (
            ResearchProjectionService(
                services.processing_repository,
                workflow_repository=services.workflow_repository,
                research_repository=services.research_repository,
                repair_repository=services.research_repository,
            )
            if services.processing_repository is not None
            else None
        )

    def research_context(
        self,
        *,
        context: ArtifactCommandContext,
    ) -> ResearchContextProjection:
        if self._projection is None:
            raise RuntimeError("research projection is unavailable")
        return self._projection.list_context(context=context)

    def retrieve(self, *, query: ResearchQuery) -> EvidencePacket | RetrievalAbstention:
        persist = not self._services.safe_mode.is_disabled(SafeModeCapability.MODELS)
        return self._services.orchestrator.retrieve(query=query, persist=persist)

    def replay_exact(
        self,
        *,
        context: ArtifactCommandContext,
        run_id: str,
    ) -> EvidencePacket | RetrievalAbstention | None:
        return self._services.research_repository.replay_exact(
            context=context,
            run_id=run_id,
        )

    def replay_recomputed(
        self,
        *,
        context: ArtifactCommandContext,
        run_id: str,
    ) -> EvidencePacket | RetrievalAbstention | None:
        snapshot = self._services.research_repository.replay_snapshot(
            context=context,
            run_id=run_id,
        )
        if snapshot is None:
            return None
        return recompute_retrieval_snapshot(snapshot)

    def replay_comparative(
        self,
        *,
        context: ArtifactCommandContext,
        run_id: str,
    ) -> RetrievalReplayComparison | None:
        snapshot = self._services.research_repository.replay_snapshot(
            context=context,
            run_id=run_id,
        )
        if snapshot is None:
            return None
        return compare_retrieval_snapshot_without_rerank(snapshot)

    def run_document_specialist(
        self,
        *,
        query: ResearchQuery,
        packet: EvidencePacket,
        subquestion: str | None = None,
    ) -> SpecialistFinding:
        self._services.safe_mode.require(SafeModeCapability.MODELS)
        return self._services.orchestrator.run_document_specialist(
            query=query,
            packet=packet,
            subquestion=subquestion,
        )

    def draft_report(
        self,
        *,
        query: ResearchQuery,
        packet: EvidencePacket,
        finding: SpecialistFinding,
        title: str,
    ) -> ReportDraft:
        self._services.safe_mode.require(SafeModeCapability.MODELS)
        return self._services.orchestrator.draft_report(
            query=query,
            packet=packet,
            finding=finding,
            title=title,
        )

    def review_report(
        self,
        *,
        query: ResearchQuery,
        report: ReportDraft,
        action: ReviewAction,
        rationale: str,
    ) -> ReviewDecision:
        return self._services.orchestrator.review_report(
            query=query,
            report=report,
            action=action,
            rationale=rationale,
        )

    def start_workflow(
        self, *, query: ResearchQuery, title: str, now: datetime | None = None
    ) -> dict[str, Any]:
        self._services.safe_mode.require(SafeModeCapability.WORKFLOW_RESUMPTION)
        if self._projection is None:
            raise RuntimeError("research projection is unavailable")
        if len(query.document_version_ids) != 1 or len(query.chunk_set_ids) != 1:
            raise ValueError("workflow start requires one evidence pair")
        self._projection.assert_eligible(
            context=query.context,
            document_version_id=query.document_version_ids[0],
            chunk_set_id=query.chunk_set_ids[0],
        )
        workflow = self._services.workflow_for(query.context)
        try:
            checkpoint = workflow.start(query=query, title=title, now=now)
            return _workflow_response(checkpoint=checkpoint, interrupted=False)
        except WorkflowInterrupted as error:
            return _workflow_response(checkpoint=error.checkpoint, interrupted=True)
        except ReportValidationFailure as error:
            return self._start_automatic_repair(
                context=query.context,
                workflow=workflow,
                workflow_id=workflow_id_for_query(query_id=query.query_id),
                failure=error,
                now=now,
            )

    def resume_workflow(
        self,
        *,
        context: ArtifactCommandContext,
        workflow_id: UUID,
        action: ReviewAction | None = None,
        rationale: str | None = None,
        decision_id: UUID | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        self._services.safe_mode.require(SafeModeCapability.WORKFLOW_RESUMPTION)
        workflow = self._services.workflow_for(context)
        attempt = workflow.get(workflow_id)
        if attempt is None:
            raise LookupError("workflow_not_found")
        if attempt.checkpoint.workflow_id != workflow_id:
            raise RuntimeError("workflow identity mismatch")
        query = attempt.query
        title = attempt.title.strip()
        if query is None or not title:
            raise RuntimeError("workflow persisted inputs are incomplete")
        if (
            query.context.tenant_id != context.tenant_id
            or query.context.workspace_id != context.workspace_id
        ):
            raise PermissionError("workflow context mismatch")

        human_decision = None
        if action is None:
            if rationale is not None or decision_id is not None:
                raise ValueError("review intent is incomplete")
            if attempt.report is not None:
                human_decision = self._services.research_repository.get_review(
                    context=context,
                    report_id=attempt.report.report_id,
                )
        else:
            trimmed_rationale = (rationale or "").strip()
            if not trimmed_rationale or decision_id is None:
                raise ValueError("review intent is incomplete")
            is_repair_review = attempt.checkpoint.step is WorkflowStep.REPAIR_REVIEW_REQUIRED or (
                attempt.checkpoint.step is WorkflowStep.ABORTED
                and attempt.checkpoint.repair_task_id is not None
                and attempt.checkpoint.repair_revalidation_id is not None
            )
            if is_repair_review:
                if action not in {
                    ReviewAction.REJECT,
                    ReviewAction.MARK_UNRESOLVED,
                }:
                    raise ValueError("approval is unavailable for a failed repair candidate")
            elif action not in {ReviewAction.APPROVE, ReviewAction.REJECT}:
                raise ValueError("review action is unavailable")
            report = attempt.report
            if report is None or attempt.checkpoint.report_id != report.report_id:
                raise RuntimeError("workflow is not awaiting this report decision")
            if action is ReviewAction.APPROVE and self._approval_is_blocked_by_repair(
                context=context,
                attempt=attempt,
            ):
                raise ValueError("report approval is blocked by unresolved repair history")
            human_decision = ReviewDecision(
                decision_id=decision_id,
                report_id=report.report_id,
                context=context,
                action=action,
                rationale=trimmed_rationale,
                recorded_at=now or datetime.now(UTC),
            )
            if attempt.checkpoint.step in {WorkflowStep.COMPLETED, WorkflowStep.ABORTED}:
                existing = self._services.research_repository.get_review(
                    context=context,
                    report_id=report.report_id,
                )
                if existing is not None and _same_review_intent(
                    existing=existing,
                    proposed=human_decision,
                ):
                    return _workflow_response(
                        checkpoint=attempt.checkpoint,
                        interrupted=False,
                    )
                raise ReviewDecisionConflictError(
                    "decided workflow has a different immutable review decision"
                )
            if attempt.checkpoint.step not in {
                WorkflowStep.AWAITING_HUMAN,
                WorkflowStep.REPAIR_REVIEW_REQUIRED,
            }:
                raise RuntimeError("workflow is not awaiting this report decision")
            if action is ReviewAction.APPROVE:
                detail = self.workflow_detail(
                    context=context,
                    workflow_id=workflow_id,
                )
                if detail is None:
                    raise LookupError("workflow_not_found")
                if detail.issues:
                    raise ValueError("report citations do not resolve")
        try:
            checkpoint = workflow.resume(
                query=query,
                title=title,
                workflow_id=workflow_id,
                human_decision=human_decision,
                now=now,
            )
            return _workflow_response(checkpoint=checkpoint, interrupted=False)
        except WorkflowInterrupted as error:
            return _workflow_response(checkpoint=error.checkpoint, interrupted=True)
        except ReportValidationFailure as error:
            return self._start_automatic_repair(
                context=context,
                workflow=workflow,
                workflow_id=workflow_id,
                failure=error,
                now=now,
            )

    def _start_automatic_repair(
        self,
        *,
        context: ArtifactCommandContext,
        workflow: ResearchWorkflow,
        workflow_id: UUID,
        failure: ReportValidationFailure,
        now: datetime | None,
    ) -> dict[str, Any]:
        attempt = workflow.get(workflow_id)
        if attempt is None or attempt.report is None:
            raise RuntimeError("validation failure has no durable report")
        self._services.repair_coordinator().start(
            context=context,
            report=attempt.report,
            failure_kind=failure.failure_kind,
            affected_section_ids=failure.affected_section_ids,
            deterministic_failure_codes=failure.deterministic_failure_codes,
            now=now or datetime.now(UTC),
        )
        return _workflow_response(checkpoint=attempt.checkpoint, interrupted=True)

    def _approval_is_blocked_by_repair(
        self,
        *,
        context: ArtifactCommandContext,
        attempt: WorkflowAttempt,
    ) -> bool:
        report = attempt.report
        if report is None:
            return False
        tasks = self._services.research_repository.list_repair_tasks_for_run(
            context=context,
            run_id=report.run_id,
        )
        if not tasks:
            return False
        latest = tasks[-1]
        revalidation = self._services.research_repository.get_repair_revalidation_for_task(
            context=context,
            task_id=latest.task_id,
        )
        return (
            revalidation is None
            or revalidation.next_action is not ReportRepairNextAction.REVIEW_REPAIRED_REPORT
            or revalidation.candidate_report_id != report.report_id
        )

    def submit_workflow_repair_candidate(
        self,
        *,
        context: ArtifactCommandContext,
        workflow_id: UUID,
        task_id: str,
        candidate: ReportDraft,
        now: datetime | None = None,
    ) -> ReportRepairWorkflowResult:
        self._services.safe_mode.require(SafeModeCapability.WORKFLOW_RESUMPTION)
        workflow = self._services.workflow_for(context)
        attempt = workflow.get(workflow_id)
        if attempt is None:
            raise LookupError("workflow_not_found")
        task = self._services.research_repository.get_repair_task(
            context=context,
            task_id=task_id,
        )
        original_payload = (
            self._services.research_repository.get_report(
                context=context,
                report_id=task.original_report_id,
            )
            if task is not None
            else None
        )
        if task is None or original_payload is None:
            raise LookupError("repair_task_not_found")
        original = ReportDraft.model_validate_json(dumps(original_payload))
        if attempt.checkpoint.run_id != original.run_id:
            related = self._services.research_repository.list_repair_tasks_for_run(
                context=context,
                run_id=attempt.checkpoint.run_id or "",
            )
            if task.task_id not in {item.task_id for item in related}:
                raise PermissionError("repair task does not belong to workflow")
        effective_now = now or datetime.now(UTC)
        coordinator = self._services.repair_coordinator()
        result = coordinator.submit_candidate(
            context=context,
            task_id=task_id,
            candidate=candidate,
            now=effective_now,
        )
        if (
            result.task.task_id != task_id
            or result.revalidation.task_id != task_id
            or result.revalidation.candidate_report_id != candidate.report_id
        ):
            raise RuntimeError("repair candidate binding mismatch")
        if result.revalidation.next_action is ReportRepairNextAction.START_SECOND_REPAIR:
            coordinator.start(
                context=context,
                report=candidate,
                failure_kind=result.task.failure_kind,
                affected_section_ids=result.task.affected_section_ids,
                deterministic_failure_codes=result.revalidation.deterministic_failure_codes,
                now=effective_now,
            )
        elif result.revalidation.next_action is ReportRepairNextAction.REVIEW_REPAIRED_REPORT:
            self._bind_repaired_report_for_review(
                context=context,
                attempt=attempt,
                candidate=candidate,
                task_id=result.task.task_id,
                now=effective_now,
            )
        elif result.revalidation.next_action is ReportRepairNextAction.REVIEW_REPEATED_FAILURE:
            self._bind_failed_repair_for_review(
                context=context,
                attempt=attempt,
                candidate=candidate,
                task_id=result.task.task_id,
                revalidation_id=result.revalidation.revalidation_id,
                now=effective_now,
            )
        return result

    def submit_workflow_repair_edits(
        self,
        *,
        context: ArtifactCommandContext,
        workflow_id: UUID,
        task_id: str,
        edits: tuple[ReportRepairSectionEdit, ...],
        expanded_run_id: str | None,
        now: datetime | None = None,
    ) -> ReportRepairWorkflowResult:
        effective_now = now or datetime.now(UTC)
        candidate = self._services.repair_coordinator().build_scoped_candidate(
            context=context,
            task_id=task_id,
            edits=edits,
            expanded_run_id=expanded_run_id,
            now=effective_now,
        )
        return self.submit_workflow_repair_candidate(
            context=context,
            workflow_id=workflow_id,
            task_id=task_id,
            candidate=candidate,
            now=effective_now,
        )

    def regenerate_workflow_repair_candidate(
        self,
        *,
        context: ArtifactCommandContext,
        workflow_id: UUID,
        task_id: str,
        expanded_run_id: str,
        now: datetime | None = None,
    ) -> ReportRepairWorkflowResult:
        self._services.safe_mode.require(SafeModeCapability.WORKFLOW_RESUMPTION)
        self._services.safe_mode.require(SafeModeCapability.MODELS)
        workflow = self._services.workflow_for(context)
        attempt = workflow.get(workflow_id)
        if attempt is None:
            raise LookupError("workflow_not_found")
        task = self._services.research_repository.get_repair_task(
            context=context,
            task_id=task_id,
        )
        if task is None:
            raise LookupError("repair_task_not_found")
        original_payload = self._services.research_repository.get_report(
            context=context,
            report_id=task.original_report_id,
        )
        if original_payload is None:
            raise LookupError("repair_report_not_found")
        original = ReportDraft.model_validate_json(dumps(original_payload))
        if attempt.checkpoint.run_id != original.run_id:
            related = self._services.research_repository.list_repair_tasks_for_run(
                context=context,
                run_id=attempt.checkpoint.run_id or "",
            )
            if task.task_id not in {item.task_id for item in related}:
                raise PermissionError("repair task does not belong to workflow")
        coordinator = self._services.repair_coordinator()
        coordinator.require_authorized_packet_run(
            context=context,
            task_id=task_id,
            expanded_run_id=expanded_run_id,
        )
        snapshot = self._services.research_repository.replay_snapshot(
            context=context,
            run_id=expanded_run_id,
        )
        if snapshot is None or not isinstance(snapshot.result, EvidencePacket):
            raise ReportRepairRetrievalRequired(
                "repair regeneration requires a frozen evidence packet"
            )
        effective_now = now or datetime.now(UTC)
        finding = self._services.orchestrator.run_document_specialist(
            query=snapshot.query,
            packet=snapshot.result,
            now=effective_now,
        )
        generated = self._services.orchestrator.draft_report(
            query=snapshot.query,
            packet=snapshot.result,
            finding=finding,
            title=original.title,
            now=effective_now,
            persist=False,
        )
        candidate = coordinator.build_generated_candidate(
            context=context,
            task_id=task_id,
            generated=generated,
            expanded_run_id=expanded_run_id,
            now=effective_now,
        )
        return self.submit_workflow_repair_candidate(
            context=context,
            workflow_id=workflow_id,
            task_id=task_id,
            candidate=candidate,
            now=effective_now,
        )

    def expand_workflow_repair_retrieval(
        self,
        *,
        context: ArtifactCommandContext,
        workflow_id: UUID,
        task_id: str,
        query: ResearchQuery,
        now: datetime | None = None,
    ) -> ReportRepairRetrievalExpansion:
        self._services.safe_mode.require(SafeModeCapability.WORKFLOW_RESUMPTION)
        workflow = self._services.workflow_for(context)
        attempt = workflow.get(workflow_id)
        if attempt is None:
            raise LookupError("workflow_not_found")
        task = self._services.research_repository.get_repair_task(
            context=context,
            task_id=task_id,
        )
        if task is None:
            raise LookupError("repair_task_not_found")
        original_payload = self._services.research_repository.get_report(
            context=context,
            report_id=task.original_report_id,
        )
        if original_payload is None:
            raise LookupError("repair_report_not_found")
        original = ReportDraft.model_validate_json(dumps(original_payload))
        if attempt.checkpoint.run_id != original.run_id:
            related = self._services.research_repository.list_repair_tasks_for_run(
                context=context,
                run_id=attempt.checkpoint.run_id or "",
            )
            if task.task_id not in {item.task_id for item in related}:
                raise PermissionError("repair task does not belong to workflow")
        if (
            query.context.tenant_id != context.tenant_id
            or query.context.workspace_id != context.workspace_id
        ):
            raise PermissionError("repair retrieval context mismatch")
        if (
            len(query.document_version_ids) != len(query.chunk_set_ids)
            or not 1 <= len(query.document_version_ids) <= 4
        ):
            raise ValueError("repair retrieval requires one to four evidence pairs")
        expansions = self._services.research_repository.list_repair_retrieval_expansions_for_task(
            context=context,
            task_id=task_id,
        )
        query_hash = research_query_hash(query)
        existing = next(
            (item for item in expansions if item.expanded_query_hash == query_hash),
            None,
        )
        if existing is not None:
            return existing
        if len(expansions) >= 4:
            raise ValueError("repair task already used four retrieval query variants")
        if self._projection is None:
            raise RuntimeError("research projection is unavailable")
        for document_version_id, chunk_set_id in zip(
            query.document_version_ids,
            query.chunk_set_ids,
            strict=True,
        ):
            self._projection.assert_eligible(
                context=context,
                document_version_id=document_version_id,
                chunk_set_id=chunk_set_id,
            )
        original_snapshot = self._services.research_repository.replay_snapshot(
            context=context,
            run_id=original.run_id,
        )
        if original_snapshot is None:
            raise RuntimeError("repair original retrieval snapshot is unavailable")
        result = self._services.orchestrator.retrieve(query=query, persist=True)
        expanded_snapshot = self._services.research_repository.replay_snapshot(
            context=context,
            run_id=result.run_id,
        )
        if expanded_snapshot is None:
            raise RuntimeError("repair expanded retrieval snapshot was not persisted")
        expansion = create_report_repair_retrieval_expansion(
            task=task,
            original_report=original,
            original_snapshot=original_snapshot,
            expanded_snapshot=expanded_snapshot,
            created_at=now or datetime.now(UTC),
        )
        self._services.research_repository.save_repair_retrieval_expansion(
            context=context,
            expansion=expansion,
        )
        return expansion

    def _bind_failed_repair_for_review(
        self,
        *,
        context: ArtifactCommandContext,
        attempt: WorkflowAttempt,
        candidate: ReportDraft,
        task_id: str,
        revalidation_id: str,
        now: datetime,
    ) -> None:
        checkpoint = attempt.checkpoint.model_copy(
            update={
                "step": WorkflowStep.REPAIR_REVIEW_REQUIRED,
                "report_id": candidate.report_id,
                "numerical_validation_id": None,
                "citation_validation_id": None,
                "lineage_validation_id": None,
                "repair_task_id": task_id,
                "repair_revalidation_id": revalidation_id,
                "detail": "Second bounded repair failed; analyst disposition required",
                "updated_at": now,
            }
        )
        repair_query, repair_packet = self._repair_evidence_for_candidate(
            context=context,
            task_id=task_id,
            candidate=candidate,
        )
        if repair_query is not None and repair_packet is not None:
            checkpoint = checkpoint.model_copy(
                update={
                    "query_id": repair_query.query_id,
                    "run_id": repair_packet.run_id,
                    "packet_id": repair_packet.packet_id,
                }
            )
        PostgresWorkflowStore(
            repository=self._services.workflow_repository,
            context=context,
        ).save(
            attempt.model_copy(
                update={
                    "checkpoint": checkpoint,
                    "query": repair_query or attempt.query,
                    "packet": repair_packet or attempt.packet,
                    "report": candidate,
                    "numerical_validation": None,
                    "citation_validation": None,
                    "lineage_validation": None,
                }
            )
        )

    def _bind_repaired_report_for_review(
        self,
        *,
        context: ArtifactCommandContext,
        attempt: WorkflowAttempt,
        candidate: ReportDraft,
        task_id: str,
        now: datetime,
    ) -> None:
        numerical = self._services.research_repository.get_numerical_validation(
            context=context,
            report_id=candidate.report_id,
        )
        citation = self._services.research_repository.get_citation_validation(
            context=context,
            report_id=candidate.report_id,
        )
        lineage = self._services.research_repository.get_lineage_validation(
            context=context,
            report_id=candidate.report_id,
        )
        if numerical is None or citation is None or lineage is None:
            raise RuntimeError("repaired report validation replay is incomplete")
        checkpoint = attempt.checkpoint.model_copy(
            update={
                "step": WorkflowStep.AWAITING_HUMAN,
                "report_id": candidate.report_id,
                "numerical_validation_id": numerical[0].validation_id,
                "citation_validation_id": citation.validation_id,
                "lineage_validation_id": lineage.validation_id,
                "detail": "Repaired report requires analyst review",
                "updated_at": now,
            }
        )
        repair_query, repair_packet = self._repair_evidence_for_candidate(
            context=context,
            task_id=task_id,
            candidate=candidate,
        )
        if repair_query is not None and repair_packet is not None:
            checkpoint = checkpoint.model_copy(
                update={
                    "query_id": repair_query.query_id,
                    "run_id": repair_packet.run_id,
                    "packet_id": repair_packet.packet_id,
                }
            )
        PostgresWorkflowStore(
            repository=self._services.workflow_repository,
            context=context,
        ).save(
            attempt.model_copy(
                update={
                    "checkpoint": checkpoint,
                    "query": repair_query or attempt.query,
                    "packet": repair_packet or attempt.packet,
                    "report": candidate,
                    "numerical_validation": numerical[0],
                    "citation_validation": citation,
                    "lineage_validation": lineage,
                }
            )
        )

    def _repair_evidence_for_candidate(
        self,
        *,
        context: ArtifactCommandContext,
        task_id: str,
        candidate: ReportDraft,
    ) -> tuple[ResearchQuery | None, EvidencePacket | None]:
        expansions = self._services.research_repository.list_repair_retrieval_expansions_for_task(
            context=context,
            task_id=task_id,
        )
        expansion = next(
            (item for item in expansions if item.expanded_run_id == candidate.run_id),
            None,
        )
        if expansion is None:
            return None, None
        if expansion.expanded_run_id != candidate.run_id or expansion.packet_id is None:
            raise RuntimeError("repair candidate retrieval binding mismatch")
        snapshot = self._services.research_repository.replay_snapshot(
            context=context,
            run_id=expansion.expanded_run_id,
        )
        if (
            snapshot is None
            or not isinstance(snapshot.result, EvidencePacket)
            or snapshot.result.packet_id != expansion.packet_id
        ):
            raise RuntimeError("repair candidate retrieval replay is unavailable")
        return snapshot.query, snapshot.result

    def get_workflow(
        self, *, context: ArtifactCommandContext, workflow_id: UUID
    ) -> WorkflowAttempt | None:
        return self._services.workflow_for(context).get(workflow_id)

    def workflow_detail(
        self,
        *,
        context: ArtifactCommandContext,
        workflow_id: UUID,
    ) -> ResearchWorkflowDetail | None:
        if self._projection is None:
            raise RuntimeError("research projection is unavailable")
        return self._projection.workflow_detail(
            context=context,
            workflow_id=workflow_id,
        )

    def list_workflows(
        self,
        *,
        context: ArtifactCommandContext,
        limit: int = 50,
        subject_id: str | None = None,
    ) -> list[WorkflowAttempt]:
        return self._services.workflow_for(context).list(limit=limit, subject_id=subject_id)

    def list_subject_report_authority(
        self,
        *,
        context: ArtifactCommandContext,
        subject_id: str,
        limit: int = 200,
    ) -> list[SubjectReportAuthority]:
        command = ArtifactCommandContext.model_validate(context)
        rows = self._services.workflow_repository.list_subject_report_authority(
            context=command,
            subject_id=subject_id,
            limit=limit,
        )
        records: list[SubjectReportAuthority] = []
        for row in rows:
            checkpoint = WorkflowCheckpoint.model_validate_json(dumps(row["checkpoint"]))
            query = ResearchQuery.model_validate_json(dumps(row["query_payload"]))
            finding = SpecialistFinding.model_validate_json(dumps(row["finding_payload"]))
            report = ReportDraft.model_validate_json(dumps(row["report_payload"]))
            review = (
                ReviewDecision.model_validate_json(dumps(row["review_payload"]))
                if row.get("review_payload") is not None
                else None
            )
            if row["workflow_id"] != checkpoint.workflow_id:
                raise ValueError("subject report workflow identity is inconsistent")
            if subject_id not in query.subject_ids:
                raise ValueError("subject report query scope is inconsistent")
            if checkpoint.report_id != report.report_id:
                raise ValueError("subject report checkpoint is inconsistent")
            if checkpoint.finding_task_id != finding.task_id:
                raise ValueError("subject report finding checkpoint is inconsistent")
            if any(assertion.finding_id != finding.finding_id for assertion in report.assertions):
                raise ValueError("subject report finding authority is inconsistent")
            if (
                query.context.tenant_id != command.tenant_id
                or query.context.workspace_id != command.workspace_id
                or report.context.tenant_id != command.tenant_id
                or report.context.workspace_id != command.workspace_id
            ):
                raise ValueError("subject report workspace context is inconsistent")
            if review is not None and (
                review.context.tenant_id != command.tenant_id
                or review.context.workspace_id != command.workspace_id
                or review.report_id != report.report_id
            ):
                raise ValueError("subject report review authority is inconsistent")
            records.append(
                SubjectReportAuthority(
                    checkpoint=checkpoint,
                    query=query,
                    finding=finding,
                    report=report,
                    review=review,
                )
            )
        return records


def _workflow_response(*, checkpoint: WorkflowCheckpoint, interrupted: bool) -> dict[str, Any]:
    return {
        "checkpoint": checkpoint.model_dump(mode="json"),
        "interrupted": interrupted,
        "recorded_at": (checkpoint.updated_at or datetime.now(UTC)).isoformat(),
    }


def _same_review_intent(
    *,
    existing: ReviewDecision,
    proposed: ReviewDecision,
) -> bool:
    return (
        existing.decision_id == proposed.decision_id
        and existing.report_id == proposed.report_id
        and existing.context.tenant_id == proposed.context.tenant_id
        and existing.context.workspace_id == proposed.context.workspace_id
        and existing.action is proposed.action
        and existing.rationale == proposed.rationale
    )


__all__ = ["ResearchFacade", "ResearchServices", "SubjectReportAuthority"]
