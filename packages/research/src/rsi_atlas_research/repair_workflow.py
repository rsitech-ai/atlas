"""Durable, server-authoritative targeted report repair orchestration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from json import dumps
from typing import Protocol

from rsi_atlas_contracts import (
    ArtifactCommandContext,
    CalculationManifest,
    CitationDependencyValidation,
    ReportDraft,
    ReportLineageValidation,
    ReportNumberBinding,
    ReportNumericalValidation,
    ReportRepairAssessment,
    ReportRepairFailureKind,
    ReportRepairNextAction,
    ReportRepairRetrievalExpansion,
    ReportRepairRevalidation,
    ReportRepairSectionEdit,
    ReportRepairTask,
    RetrievalOutcome,
    report_numerical_content_hash,
)

from rsi_atlas_research.citation_dependencies import (
    CitationDependencyValidatorError,
    CitationSourceResolverError,
)
from rsi_atlas_research.numerical_reports import (
    ReportNumericalValidatorError,
    bind_cited_source_numbers,
)
from rsi_atlas_research.report_lineage import ReportLineageValidatorError
from rsi_atlas_research.report_repair import (
    ReportRepairError,
    assess_report_repair_candidate,
    build_generated_report_repair_candidate,
    build_report_repair_candidate,
    create_report_repair_task,
    record_report_repair_revalidation,
)

_RETRIEVAL_REQUIRED = frozenset(
    {
        ReportRepairFailureKind.MISSING_CITATION,
        ReportRepairFailureKind.MISSING_CONTRADICTION,
        ReportRepairFailureKind.STALE_EVIDENCE,
        ReportRepairFailureKind.ENTITY_MISMATCH,
    }
)


class ReportRepairWorkflowError(ReportRepairError):
    """The durable repair workflow cannot accept the requested transition."""


class ReportRepairRetrievalRequired(ReportRepairWorkflowError):
    """A repair needs a new frozen retrieval run before a candidate can be assessed."""


class ReportRepairStore(Protocol):
    def get_report(
        self, *, context: ArtifactCommandContext, report_id: str
    ) -> dict[str, object] | None: ...

    def save_report(self, *, context: ArtifactCommandContext, report: ReportDraft) -> None: ...

    def get_numerical_validation(
        self, *, context: ArtifactCommandContext, report_id: str
    ) -> tuple[ReportNumericalValidation, tuple[CalculationManifest, ...]] | None: ...

    def list_repair_tasks_for_run(
        self, *, context: ArtifactCommandContext, run_id: str
    ) -> tuple[ReportRepairTask, ...]: ...

    def get_repair_task(
        self, *, context: ArtifactCommandContext, task_id: str
    ) -> ReportRepairTask | None: ...

    def save_repair_task(
        self, *, context: ArtifactCommandContext, task: ReportRepairTask
    ) -> None: ...

    def get_repair_assessment_for_task(
        self, *, context: ArtifactCommandContext, task_id: str
    ) -> ReportRepairAssessment | None: ...

    def save_repair_assessment(
        self, *, context: ArtifactCommandContext, assessment: ReportRepairAssessment
    ) -> None: ...

    def get_repair_revalidation_for_task(
        self, *, context: ArtifactCommandContext, task_id: str
    ) -> ReportRepairRevalidation | None: ...

    def save_repair_revalidation(
        self, *, context: ArtifactCommandContext, revalidation: ReportRepairRevalidation
    ) -> None: ...

    def list_repair_retrieval_expansions_for_task(
        self, *, context: ArtifactCommandContext, task_id: str
    ) -> tuple[ReportRepairRetrievalExpansion, ...]: ...

    def save_repair_retrieval_expansion(
        self, *, context: ArtifactCommandContext, expansion: ReportRepairRetrievalExpansion
    ) -> None: ...


class ReportRepairValidationPort(Protocol):
    def validate_report_numbers(
        self, *, report: ReportDraft, now: datetime
    ) -> ReportNumericalValidation: ...

    def validate_report_citations(
        self, *, report: ReportDraft, now: datetime
    ) -> CitationDependencyValidation: ...

    def validate_report_lineage(
        self,
        *,
        report: ReportDraft,
        numerical: ReportNumericalValidation,
        now: datetime,
    ) -> ReportLineageValidation: ...


@dataclass(frozen=True, slots=True)
class ReportRepairWorkflowResult:
    task: ReportRepairTask
    assessment: ReportRepairAssessment
    revalidation: ReportRepairRevalidation


class ReportRepairCoordinator:
    """Create bounded tasks and validate candidates without caller-forged pass state."""

    def __init__(
        self,
        *,
        store: ReportRepairStore,
        validators: ReportRepairValidationPort,
    ) -> None:
        self._store = store
        self._validators = validators

    def start(
        self,
        *,
        context: ArtifactCommandContext,
        report: ReportDraft,
        failure_kind: ReportRepairFailureKind,
        affected_section_ids: tuple[str, ...],
        deterministic_failure_codes: tuple[str, ...],
        now: datetime,
    ) -> ReportRepairTask:
        frozen_report = ReportDraft.model_validate_json(report.model_dump_json())
        self._require_context(context=context, report=frozen_report)
        tasks = self._store.list_repair_tasks_for_run(
            context=context,
            run_id=frozen_report.run_id,
        )
        prior: ReportRepairRevalidation | None = None
        original = frozen_report
        round_number = 1
        if tasks:
            latest = tasks[-1]
            assessment = self._store.get_repair_assessment_for_task(
                context=context,
                task_id=latest.task_id,
            )
            prior = self._store.get_repair_revalidation_for_task(
                context=context,
                task_id=latest.task_id,
            )
            if assessment is None:
                original = self._stored_report(
                    context=context,
                    report_id=latest.original_report_id,
                )
                if (
                    latest.failure_kind is failure_kind
                    and latest.affected_section_ids == affected_section_ids
                    and latest.deterministic_failure_codes == deterministic_failure_codes
                ):
                    return latest
                raise ReportRepairWorkflowError("a different repair task is already pending")
            elif (
                prior is None or prior.next_action is not ReportRepairNextAction.START_SECOND_REPAIR
            ):
                raise ReportRepairWorkflowError("repair history does not allow another round")
            else:
                original = self._stored_report(
                    context=context,
                    report_id=prior.candidate_report_id,
                )
                round_number = 2
                deterministic_failure_codes = prior.deterministic_failure_codes
        try:
            bindings = self._bindings(context=context, report=original)
        except ReportNumericalValidatorError:
            if failure_kind is not ReportRepairFailureKind.NUMERICAL_MISMATCH:
                raise
            bindings = ()
        proposed = create_report_repair_task(
            report=original,
            round_number=round_number,
            failure_kind=failure_kind,
            affected_section_ids=affected_section_ids,
            numerical_bindings=bindings,
            deterministic_failure_codes=deterministic_failure_codes,
            created_at=now,
            prior_revalidation=prior,
        )
        self._store.save_repair_task(context=context, task=proposed)
        return proposed

    def submit_candidate(
        self,
        *,
        context: ArtifactCommandContext,
        task_id: str,
        candidate: ReportDraft,
        now: datetime,
    ) -> ReportRepairWorkflowResult:
        task = self._store.get_repair_task(context=context, task_id=task_id)
        if task is None:
            raise ReportRepairWorkflowError("repair task is not stored")
        original = self._stored_report(
            context=context,
            report_id=task.original_report_id,
        )
        frozen_candidate = ReportDraft.model_validate_json(candidate.model_dump_json())
        self._require_context(context=context, report=frozen_candidate)
        authorized_candidate_run_id: str | None = None
        if task.failure_kind in _RETRIEVAL_REQUIRED:
            expansions = self._store.list_repair_retrieval_expansions_for_task(
                context=context,
                task_id=task.task_id,
            )
            if not expansions:
                raise ReportRepairRetrievalRequired(
                    "repair requires a new frozen retrieval run before candidate assessment"
                )
            expansion = next(
                (
                    item
                    for item in expansions
                    if item.expanded_run_id == frozen_candidate.run_id
                    and item.outcome is RetrievalOutcome.PACKET
                    and item.packet_id is not None
                ),
                None,
            )
            if (
                expansion is None
                or expansion.task_id != task.task_id
                or expansion.original_report_id != original.report_id
                or expansion.original_run_id != original.run_id
            ):
                raise ReportRepairRetrievalRequired(
                    "repair retrieval expansion does not authorize a candidate"
                )
            authorized_candidate_run_id = expansion.expanded_run_id
        existing_assessment = self._store.get_repair_assessment_for_task(
            context=context,
            task_id=task.task_id,
        )
        if existing_assessment is not None:
            if (
                existing_assessment.candidate_report_id != frozen_candidate.report_id
                or existing_assessment.candidate_content_hash
                != report_numerical_content_hash(frozen_candidate)
            ):
                raise ReportRepairWorkflowError("repair task already has a different candidate")
            existing_revalidation = self._store.get_repair_revalidation_for_task(
                context=context,
                task_id=task.task_id,
            )
            if existing_revalidation is not None:
                return ReportRepairWorkflowResult(
                    task=task,
                    assessment=existing_assessment,
                    revalidation=existing_revalidation,
                )
            assessment = existing_assessment
        else:
            assessment = assess_report_repair_candidate(
                task=task,
                original=original,
                candidate=frozen_candidate,
                original_numerical_bindings=self._bindings(
                    context=context,
                    report=original,
                ),
                candidate_numerical_bindings=bind_cited_source_numbers(frozen_candidate),
                authorized_candidate_run_id=authorized_candidate_run_id,
                evaluated_at=now,
            )
            self._store.save_report(context=context, report=frozen_candidate)
            self._store.save_repair_assessment(context=context, assessment=assessment)

        numerical: ReportNumericalValidation | None = None
        citation: CitationDependencyValidation | None = None
        lineage: ReportLineageValidation | None = None
        failure_codes: tuple[str, ...] = ()
        try:
            numerical = self._validators.validate_report_numbers(
                report=frozen_candidate,
                now=now,
            )
        except ReportNumericalValidatorError:
            failure_codes = ("numerical_validation_failed",)
        if numerical is not None:
            try:
                citation = self._validators.validate_report_citations(
                    report=frozen_candidate,
                    now=now,
                )
            except (CitationDependencyValidatorError, CitationSourceResolverError):
                failure_codes = ("citation_validation_failed",)
        if numerical is not None and citation is not None:
            try:
                lineage = self._validators.validate_report_lineage(
                    report=frozen_candidate,
                    numerical=numerical,
                    now=now,
                )
            except ReportLineageValidatorError:
                failure_codes = ("lineage_validation_failed",)
        revalidation = record_report_repair_revalidation(
            task=task,
            assessment=assessment,
            numerical_validation_id=(numerical.validation_id if numerical is not None else None),
            citation_validation_id=(citation.validation_id if citation is not None else None),
            lineage_validation_id=(lineage.validation_id if lineage is not None else None),
            deterministic_failure_codes=failure_codes,
            evaluated_at=now,
        )
        self._store.save_repair_revalidation(
            context=context,
            revalidation=revalidation,
        )
        return ReportRepairWorkflowResult(
            task=task,
            assessment=assessment,
            revalidation=revalidation,
        )

    def build_scoped_candidate(
        self,
        *,
        context: ArtifactCommandContext,
        task_id: str,
        edits: tuple[ReportRepairSectionEdit, ...],
        expanded_run_id: str | None,
        now: datetime,
    ) -> ReportDraft:
        """Derive a candidate from bounded edits without trusting client report scope."""

        task = self._store.get_repair_task(context=context, task_id=task_id)
        if task is None:
            raise ReportRepairWorkflowError("repair task is not stored")
        original = self._stored_report(context=context, report_id=task.original_report_id)
        candidate_run_id: str | None = None
        if task.failure_kind in _RETRIEVAL_REQUIRED:
            candidate_run_id = self._authorized_candidate_run(
                context=context,
                task=task,
                original=original,
                expanded_run_id=expanded_run_id,
            )
        elif expanded_run_id is not None:
            raise ReportRepairWorkflowError("repair does not accept expanded retrieval")
        return build_report_repair_candidate(
            task=task,
            original=original,
            edits=edits,
            candidate_run_id=candidate_run_id,
            recorded_at=now,
        )

    def build_generated_candidate(
        self,
        *,
        context: ArtifactCommandContext,
        task_id: str,
        generated: ReportDraft,
        expanded_run_id: str,
        now: datetime,
    ) -> ReportDraft:
        task = self._store.get_repair_task(context=context, task_id=task_id)
        if task is None:
            raise ReportRepairWorkflowError("repair task is not stored")
        if task.failure_kind not in _RETRIEVAL_REQUIRED:
            raise ReportRepairWorkflowError("repair does not accept evidence regeneration")
        original = self._stored_report(context=context, report_id=task.original_report_id)
        authorized_run_id = self._authorized_candidate_run(
            context=context,
            task=task,
            original=original,
            expanded_run_id=expanded_run_id,
        )
        if generated.run_id != authorized_run_id:
            raise ReportRepairRetrievalRequired(
                "generated report does not use the authorized frozen retrieval run"
            )
        return build_generated_report_repair_candidate(
            task=task,
            original=original,
            generated=generated,
            recorded_at=now,
        )

    def require_authorized_packet_run(
        self,
        *,
        context: ArtifactCommandContext,
        task_id: str,
        expanded_run_id: str,
    ) -> str:
        task = self._store.get_repair_task(context=context, task_id=task_id)
        if task is None:
            raise ReportRepairWorkflowError("repair task is not stored")
        if task.failure_kind not in _RETRIEVAL_REQUIRED:
            raise ReportRepairWorkflowError("repair does not accept expanded retrieval")
        original = self._stored_report(context=context, report_id=task.original_report_id)
        return self._authorized_candidate_run(
            context=context,
            task=task,
            original=original,
            expanded_run_id=expanded_run_id,
        )

    def _authorized_candidate_run(
        self,
        *,
        context: ArtifactCommandContext,
        task: ReportRepairTask,
        original: ReportDraft,
        expanded_run_id: str | None,
    ) -> str:
        expansions = self._store.list_repair_retrieval_expansions_for_task(
            context=context,
            task_id=task.task_id,
        )
        packets = tuple(
            item
            for item in expansions
            if item.outcome is RetrievalOutcome.PACKET
            and item.packet_id is not None
            and item.task_id == task.task_id
            and item.original_report_id == original.report_id
            and item.original_run_id == original.run_id
        )
        if expanded_run_id is None:
            if len(packets) != 1:
                raise ReportRepairRetrievalRequired(
                    "repair requires one explicitly authorized frozen retrieval run"
                )
            return packets[0].expanded_run_id
        selected = next(
            (item for item in packets if item.expanded_run_id == expanded_run_id),
            None,
        )
        if selected is None:
            raise ReportRepairRetrievalRequired(
                "repair retrieval expansion does not authorize candidate generation"
            )
        return selected.expanded_run_id

    def _stored_report(
        self,
        *,
        context: ArtifactCommandContext,
        report_id: str,
    ) -> ReportDraft:
        payload = self._store.get_report(context=context, report_id=report_id)
        if payload is None:
            raise ReportRepairWorkflowError("repair report is not stored")
        try:
            return ReportDraft.model_validate_json(dumps(payload))
        except ValueError as error:
            raise ReportRepairWorkflowError("stored repair report is invalid") from error

    def _bindings(
        self,
        *,
        context: ArtifactCommandContext,
        report: ReportDraft,
    ) -> tuple[ReportNumberBinding, ...]:
        stored = self._store.get_numerical_validation(
            context=context,
            report_id=report.report_id,
        )
        return stored[0].bindings if stored is not None else bind_cited_source_numbers(report)

    @staticmethod
    def _require_context(
        *,
        context: ArtifactCommandContext,
        report: ReportDraft,
    ) -> None:
        if (
            report.context.tenant_id != context.tenant_id
            or report.context.workspace_id != context.workspace_id
        ):
            raise ReportRepairWorkflowError("repair report context mismatch")


__all__ = [
    "ReportRepairCoordinator",
    "ReportRepairRetrievalRequired",
    "ReportRepairWorkflowError",
    "ReportRepairWorkflowResult",
]
