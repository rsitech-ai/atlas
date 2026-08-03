"""Bounded targeted repair that cannot bypass full deterministic revalidation."""

from __future__ import annotations

from datetime import datetime
from hashlib import sha256
from json import dumps

from rsi_atlas_contracts import (
    FrozenReportSection,
    ReportDraft,
    ReportNumberBinding,
    ReportNumberSource,
    ReportRepairAssessment,
    ReportRepairDisposition,
    ReportRepairFailureKind,
    ReportRepairNextAction,
    ReportRepairRetrievalExpansion,
    ReportRepairRetrievalStrategy,
    ReportRepairRevalidation,
    ReportRepairRevalidationOutcome,
    ReportRepairSectionEdit,
    ReportRepairTask,
    ReportSection,
    ResearchQuery,
    RetrievalExecutionSnapshot,
    RetrievalOutcome,
    report_draft_id,
    report_numerical_content_hash,
    report_repair_assessment_hash,
    report_repair_retrieval_expansion_hash,
    report_repair_revalidation_hash,
    report_repair_task_hash,
    research_query_hash,
)


class ReportRepairError(ValueError):
    """A proposed repair violates a frozen deterministic dependency."""


_RETRIEVAL_STRATEGY_BY_FAILURE = {
    ReportRepairFailureKind.MISSING_CITATION: ReportRepairRetrievalStrategy.EXACT_CITATION_SEARCH,
    ReportRepairFailureKind.MISSING_CONTRADICTION: (
        ReportRepairRetrievalStrategy.CONTRADICTION_PROBE
    ),
    ReportRepairFailureKind.STALE_EVIDENCE: ReportRepairRetrievalStrategy.FRESHNESS_REFRESH,
    ReportRepairFailureKind.ENTITY_MISMATCH: (
        ReportRepairRetrievalStrategy.ENTITY_RESOLUTION_PROBE
    ),
}


def create_report_repair_retrieval_expansion(
    *,
    task: ReportRepairTask,
    original_report: ReportDraft,
    original_snapshot: RetrievalExecutionSnapshot,
    expanded_snapshot: RetrievalExecutionSnapshot,
    created_at: datetime,
) -> ReportRepairRetrievalExpansion:
    """Bind an evidence-changing repair to one broader, frozen retrieval run."""

    frozen_task = ReportRepairTask.model_validate_json(task.model_dump_json())
    frozen_report = ReportDraft.model_validate_json(original_report.model_dump_json())
    original_query = ResearchQuery.model_validate(original_snapshot.query)
    expanded_query = ResearchQuery.model_validate(expanded_snapshot.query)
    strategy = _RETRIEVAL_STRATEGY_BY_FAILURE.get(frozen_task.failure_kind)
    if strategy is None:
        raise ReportRepairError("repair failure does not authorize retrieval expansion")
    if (
        frozen_task.original_report_id != frozen_report.report_id
        or original_snapshot.result.run_id != frozen_report.run_id
    ):
        raise ReportRepairError("repair retrieval expansion does not match original report")
    if (
        original_query.context.tenant_id != frozen_report.context.tenant_id
        or original_query.context.workspace_id != frozen_report.context.workspace_id
        or expanded_query.context.tenant_id != original_query.context.tenant_id
        or expanded_query.context.workspace_id != original_query.context.workspace_id
        or expanded_query.subject_ids != original_query.subject_ids
    ):
        raise ReportRepairError("repair retrieval expansion changes immutable research scope")
    if not set(original_query.document_version_ids).issubset(
        expanded_query.document_version_ids
    ) or not set(original_query.chunk_set_ids).issubset(expanded_query.chunk_set_ids):
        raise ReportRepairError("repair retrieval expansion must retain original evidence scope")
    if expanded_query.as_of < original_query.as_of:
        raise ReportRepairError("repair retrieval expansion cannot move the cutoff backward")
    if expanded_query.query_id == original_query.query_id:
        raise ReportRepairError("repair retrieval expansion requires a new query identity")
    if (
        expanded_query.text == original_query.text
        and expanded_query.document_version_ids == original_query.document_version_ids
        and expanded_query.chunk_set_ids == original_query.chunk_set_ids
        and expanded_query.as_of == original_query.as_of
        and expanded_query.query_family is original_query.query_family
    ):
        raise ReportRepairError("repair retrieval expansion does not expand retrieval")
    outcome = RetrievalOutcome(expanded_snapshot.result.outcome)
    packet_id = (
        getattr(expanded_snapshot.result, "packet_id", None)
        if outcome is RetrievalOutcome.PACKET
        else None
    )
    if outcome is RetrievalOutcome.PACKET and packet_id is None:
        raise ReportRepairError("packet repair retrieval expansion is missing packet identity")
    expansion_hash = report_repair_retrieval_expansion_hash(
        task_id=frozen_task.task_id,
        original_report_id=frozen_report.report_id,
        original_run_id=frozen_report.run_id,
        original_snapshot_hash=original_snapshot.snapshot_hash,
        expanded_query_hash=research_query_hash(expanded_query),
        expanded_run_id=expanded_snapshot.result.run_id,
        expanded_snapshot_hash=expanded_snapshot.snapshot_hash,
        strategy=strategy,
        outcome=outcome,
        packet_id=packet_id,
    )
    return ReportRepairRetrievalExpansion(
        expansion_id=f"report-repair-retrieval:{expansion_hash}",
        task_id=frozen_task.task_id,
        original_report_id=frozen_report.report_id,
        original_run_id=frozen_report.run_id,
        original_snapshot_hash=original_snapshot.snapshot_hash,
        expanded_query_hash=research_query_hash(expanded_query),
        expanded_run_id=expanded_snapshot.result.run_id,
        expanded_snapshot_hash=expanded_snapshot.snapshot_hash,
        strategy=strategy,
        outcome=outcome,
        packet_id=packet_id,
        created_at=created_at,
    )


def _section_hash(section: ReportSection) -> str:
    return sha256(
        dumps(
            section.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def _calculation_semantics(
    bindings: tuple[ReportNumberBinding, ...],
) -> tuple[tuple[str, str, str, str], ...]:
    return tuple(
        sorted(
            (
                item.source_id,
                item.value,
                item.unit,
                item.display_text,
            )
            for item in bindings
            if item.source is ReportNumberSource.CALCULATION
        )
    )


def _validate_binding_spans(
    *,
    report: ReportDraft,
    bindings: tuple[ReportNumberBinding, ...],
) -> None:
    sections = {item.section_id: item for item in report.sections}
    for binding in bindings:
        section = sections.get(binding.section_id)
        if section is None or (
            section.prose[binding.character_start : binding.character_end] != binding.display_text
        ):
            raise ReportRepairError("repair numerical binding does not match report text")


def create_report_repair_task(
    *,
    report: ReportDraft,
    round_number: int,
    failure_kind: ReportRepairFailureKind,
    affected_section_ids: tuple[str, ...],
    numerical_bindings: tuple[ReportNumberBinding, ...],
    deterministic_failure_codes: tuple[str, ...],
    created_at: datetime,
    prior_revalidation: ReportRepairRevalidation | None = None,
) -> ReportRepairTask:
    frozen_report = ReportDraft.model_validate_json(report.model_dump_json())
    _validate_binding_spans(report=frozen_report, bindings=numerical_bindings)
    section_by_id = {item.section_id: item for item in frozen_report.sections}
    if not affected_section_ids or any(item not in section_by_id for item in affected_section_ids):
        raise ReportRepairError("repair affected section is missing from report")
    frozen_sections = tuple(
        FrozenReportSection(section_id=item.section_id, section_hash=_section_hash(item))
        for item in frozen_report.sections
        if item.section_id not in set(affected_section_ids)
    )
    authoritative_calculation_ids = tuple(
        sorted(
            {
                item.source_id
                for item in numerical_bindings
                if item.source is ReportNumberSource.CALCULATION
            }
        )
    )
    content_hash = report_numerical_content_hash(frozen_report)
    frozen_prior = (
        ReportRepairRevalidation.model_validate_json(prior_revalidation.model_dump_json())
        if prior_revalidation is not None
        else None
    )
    if round_number == 1 and frozen_prior is not None:
        raise ReportRepairError("repair round one cannot have a prior revalidation")
    if round_number == 2 and (
        frozen_prior is None
        or frozen_prior.round_number != 1
        or frozen_prior.outcome is not ReportRepairRevalidationOutcome.FAILED
        or frozen_prior.next_action is not ReportRepairNextAction.START_SECOND_REPAIR
        or frozen_prior.candidate_report_id != frozen_report.report_id
        or frozen_prior.candidate_content_hash != content_hash
        or frozen_prior.deterministic_failure_codes != deterministic_failure_codes
    ):
        raise ReportRepairError("repair round two requires its failed round-one revalidation")
    prior_revalidation_id = frozen_prior.revalidation_id if frozen_prior is not None else None
    task_hash = report_repair_task_hash(
        original_report_id=frozen_report.report_id,
        original_content_hash=content_hash,
        round_number=round_number,
        failure_kind=failure_kind,
        affected_section_ids=affected_section_ids,
        frozen_sections=frozen_sections,
        authoritative_calculation_ids=authoritative_calculation_ids,
        deterministic_failure_codes=deterministic_failure_codes,
        prior_revalidation_id=prior_revalidation_id,
    )
    return ReportRepairTask(
        task_id=f"report-repair:{task_hash}",
        original_report_id=frozen_report.report_id,
        original_content_hash=content_hash,
        round_number=round_number,
        failure_kind=failure_kind,
        affected_section_ids=affected_section_ids,
        frozen_sections=frozen_sections,
        authoritative_calculation_ids=authoritative_calculation_ids,
        deterministic_failure_codes=deterministic_failure_codes,
        prior_revalidation_id=prior_revalidation_id,
        created_at=created_at,
    )


def build_report_repair_candidate(
    *,
    task: ReportRepairTask,
    original: ReportDraft,
    edits: tuple[ReportRepairSectionEdit, ...],
    candidate_run_id: str | None,
    recorded_at: datetime,
) -> ReportDraft:
    """Apply only task-authorized section text edits and derive immutable report scope."""

    frozen_task = ReportRepairTask.model_validate_json(task.model_dump_json())
    frozen_original = ReportDraft.model_validate_json(original.model_dump_json())
    frozen_edits = tuple(
        ReportRepairSectionEdit.model_validate_json(item.model_dump_json()) for item in edits
    )
    if (
        frozen_original.report_id != frozen_task.original_report_id
        or report_numerical_content_hash(frozen_original) != frozen_task.original_content_hash
    ):
        raise ReportRepairError("repair task does not match original report")
    if not frozen_edits or len({item.section_id for item in frozen_edits}) != len(frozen_edits):
        raise ReportRepairError("repair section edits must be non-empty and unique")
    if not {item.section_id for item in frozen_edits}.issubset(frozen_task.affected_section_ids):
        raise ReportRepairError("repair section edit is outside affected scope")
    edit_by_id = {item.section_id: item for item in frozen_edits}
    sections = tuple(
        section.model_copy(
            update={
                "title": edit_by_id[section.section_id].title,
                "prose": edit_by_id[section.section_id].prose,
            }
        )
        if section.section_id in edit_by_id
        else section
        for section in frozen_original.sections
    )
    run_id = candidate_run_id if candidate_run_id is not None else frozen_original.run_id
    version = frozen_original.version + 1
    candidate = ReportDraft(
        report_id=report_draft_id(
            run_id=run_id,
            title=frozen_original.title,
            version=version,
            assertions=frozen_original.assertions,
            citations=frozen_original.citations,
        ),
        run_id=run_id,
        context=frozen_original.context,
        title=frozen_original.title,
        sections=sections,
        assertions=frozen_original.assertions,
        citations=frozen_original.citations,
        outcome=frozen_original.outcome,
        version=version,
        recorded_at=recorded_at,
    )
    if candidate.sections == frozen_original.sections:
        raise ReportRepairError("repair section edits do not change the report")
    return candidate


def build_generated_report_repair_candidate(
    *,
    task: ReportRepairTask,
    original: ReportDraft,
    generated: ReportDraft,
    recorded_at: datetime,
) -> ReportDraft:
    """Merge generated affected sections with exact frozen original lineage."""

    frozen_task = ReportRepairTask.model_validate_json(task.model_dump_json())
    frozen_original = ReportDraft.model_validate_json(original.model_dump_json())
    frozen_generated = ReportDraft.model_validate_json(generated.model_dump_json())
    if (
        frozen_original.report_id != frozen_task.original_report_id
        or report_numerical_content_hash(frozen_original) != frozen_task.original_content_hash
    ):
        raise ReportRepairError("repair task does not match original report")
    if (
        frozen_generated.context.tenant_id != frozen_original.context.tenant_id
        or frozen_generated.context.workspace_id != frozen_original.context.workspace_id
        or frozen_generated.run_id == frozen_original.run_id
    ):
        raise ReportRepairError("generated report changes repair authority scope")
    generated_sections = {item.section_id: item for item in frozen_generated.sections}
    missing = set(frozen_task.affected_section_ids).difference(generated_sections)
    if missing:
        raise ReportRepairError("generated report lacks affected section")
    affected = set(frozen_task.affected_section_ids)
    sections = tuple(
        generated_sections[section.section_id] if section.section_id in affected else section
        for section in frozen_original.sections
    )
    original_assertion_ids = {
        assertion_id
        for section in frozen_original.sections
        if section.section_id not in affected
        for assertion_id in section.assertion_ids
    }
    generated_assertion_ids = {
        assertion_id
        for section in sections
        if section.section_id in affected
        for assertion_id in section.assertion_ids
    }
    selected_assertion_ids = original_assertion_ids | generated_assertion_ids
    assertions = tuple(
        item
        for item in (*frozen_original.assertions, *frozen_generated.assertions)
        if item.assertion_id in selected_assertion_ids
    )
    assertion_ids = {item.assertion_id for item in assertions}
    if assertion_ids != selected_assertion_ids or len(assertion_ids) != len(assertions):
        raise ReportRepairError("generated report assertion lineage is ambiguous")
    citations = tuple(
        item
        for item in (*frozen_original.citations, *frozen_generated.citations)
        if item.assertion_id in selected_assertion_ids
    )
    citation_ids = {item.citation_id for item in citations}
    if len(citation_ids) != len(citations):
        raise ReportRepairError("generated report citation lineage is ambiguous")
    version = frozen_original.version + 1
    candidate = ReportDraft(
        report_id=report_draft_id(
            run_id=frozen_generated.run_id,
            title=frozen_original.title,
            version=version,
            assertions=assertions,
            citations=citations,
        ),
        run_id=frozen_generated.run_id,
        context=frozen_original.context,
        title=frozen_original.title,
        sections=sections,
        assertions=assertions,
        citations=citations,
        outcome=frozen_original.outcome,
        version=version,
        recorded_at=recorded_at,
    )
    if all(
        _section_hash(candidate_section) == _section_hash(original_section)
        for candidate_section, original_section in zip(
            candidate.sections,
            frozen_original.sections,
            strict=True,
        )
    ):
        raise ReportRepairError("generated repair does not change an affected section")
    return candidate


def assess_report_repair_candidate(
    *,
    task: ReportRepairTask,
    original: ReportDraft,
    candidate: ReportDraft,
    original_numerical_bindings: tuple[ReportNumberBinding, ...],
    candidate_numerical_bindings: tuple[ReportNumberBinding, ...],
    authorized_candidate_run_id: str | None = None,
    evaluated_at: datetime,
) -> ReportRepairAssessment:
    frozen_task = ReportRepairTask.model_validate_json(task.model_dump_json())
    original = ReportDraft.model_validate_json(original.model_dump_json())
    candidate = ReportDraft.model_validate_json(candidate.model_dump_json())
    _validate_binding_spans(report=original, bindings=original_numerical_bindings)
    _validate_binding_spans(report=candidate, bindings=candidate_numerical_bindings)
    if (
        original.report_id != frozen_task.original_report_id
        or report_numerical_content_hash(original) != frozen_task.original_content_hash
    ):
        raise ReportRepairError("repair task does not match original report")
    expected_candidate_run_id = authorized_candidate_run_id or original.run_id
    if (
        candidate.context.tenant_id != original.context.tenant_id
        or candidate.context.workspace_id != original.context.workspace_id
        or candidate.run_id != expected_candidate_run_id
        or candidate.title != original.title
        or candidate.version != original.version + 1
    ):
        raise ReportRepairError("repair candidate changes immutable report scope")
    candidate_sections = {item.section_id: item for item in candidate.sections}
    original_sections = {item.section_id: item for item in original.sections}
    if set(candidate_sections) != set(original_sections):
        raise ReportRepairError("repair candidate changes report section structure")
    for frozen in frozen_task.frozen_sections:
        section = candidate_sections.get(frozen.section_id)
        if section is None or _section_hash(section) != frozen.section_hash:
            raise ReportRepairError("repair candidate changes a frozen section")
    if _calculation_semantics(original_numerical_bindings) != _calculation_semantics(
        candidate_numerical_bindings
    ):
        raise ReportRepairError("repair candidate changes an authoritative calculation")
    candidate_calculation_ids = tuple(
        sorted(
            {
                item.source_id
                for item in candidate_numerical_bindings
                if item.source is ReportNumberSource.CALCULATION
            }
        )
    )
    if candidate_calculation_ids != frozen_task.authoritative_calculation_ids:
        raise ReportRepairError("repair candidate changes authoritative calculation lineage")
    if not any(
        _section_hash(candidate_sections[section_id])
        != _section_hash(original_sections[section_id])
        for section_id in frozen_task.affected_section_ids
    ):
        raise ReportRepairError("repair candidate does not change an affected section")
    next_round_allowed = frozen_task.round_number < 2
    assessment_hash = report_repair_assessment_hash(
        task_id=frozen_task.task_id,
        candidate_report_id=candidate.report_id,
        candidate_content_hash=report_numerical_content_hash(candidate),
        disposition=ReportRepairDisposition.REQUIRES_FULL_REVALIDATION,
        next_round_allowed=next_round_allowed,
    )
    return ReportRepairAssessment(
        assessment_id=f"report-repair-assessment:{assessment_hash}",
        task_id=frozen_task.task_id,
        candidate_report_id=candidate.report_id,
        candidate_content_hash=report_numerical_content_hash(candidate),
        disposition=ReportRepairDisposition.REQUIRES_FULL_REVALIDATION,
        deterministic_failures_cleared=False,
        frozen_sections_preserved=True,
        authoritative_calculations_preserved=True,
        next_round_allowed=next_round_allowed,
        evaluated_at=evaluated_at,
    )


def record_report_repair_revalidation(
    *,
    task: ReportRepairTask,
    assessment: ReportRepairAssessment,
    numerical_validation_id: str | None,
    citation_validation_id: str | None,
    lineage_validation_id: str | None,
    deterministic_failure_codes: tuple[str, ...],
    evaluated_at: datetime,
) -> ReportRepairRevalidation:
    frozen_task = ReportRepairTask.model_validate_json(task.model_dump_json())
    frozen_assessment = ReportRepairAssessment.model_validate_json(assessment.model_dump_json())
    if frozen_assessment.task_id != frozen_task.task_id or frozen_assessment.next_round_allowed != (
        frozen_task.round_number < 2
    ):
        raise ReportRepairError("repair assessment does not match task")
    if deterministic_failure_codes:
        outcome = ReportRepairRevalidationOutcome.FAILED
        next_action = (
            ReportRepairNextAction.START_SECOND_REPAIR
            if frozen_task.round_number == 1
            else ReportRepairNextAction.REVIEW_REPEATED_FAILURE
        )
    else:
        if not all(
            (
                numerical_validation_id,
                citation_validation_id,
                lineage_validation_id,
            )
        ):
            raise ReportRepairError("passed repair requires all deterministic validation artifacts")
        outcome = ReportRepairRevalidationOutcome.PASSED
        next_action = ReportRepairNextAction.REVIEW_REPAIRED_REPORT
    revalidation_hash = report_repair_revalidation_hash(
        task_id=frozen_task.task_id,
        assessment_id=frozen_assessment.assessment_id,
        candidate_report_id=frozen_assessment.candidate_report_id,
        candidate_content_hash=frozen_assessment.candidate_content_hash,
        round_number=frozen_task.round_number,
        numerical_validation_id=numerical_validation_id,
        citation_validation_id=citation_validation_id,
        lineage_validation_id=lineage_validation_id,
        deterministic_failure_codes=deterministic_failure_codes,
        outcome=outcome,
        next_action=next_action,
    )
    return ReportRepairRevalidation(
        revalidation_id=f"report-repair-revalidation:{revalidation_hash}",
        task_id=frozen_task.task_id,
        assessment_id=frozen_assessment.assessment_id,
        candidate_report_id=frozen_assessment.candidate_report_id,
        candidate_content_hash=frozen_assessment.candidate_content_hash,
        round_number=frozen_task.round_number,
        numerical_validation_id=numerical_validation_id,
        citation_validation_id=citation_validation_id,
        lineage_validation_id=lineage_validation_id,
        deterministic_failure_codes=deterministic_failure_codes,
        outcome=outcome,
        next_action=next_action,
        evaluated_at=evaluated_at,
    )


__all__ = [
    "ReportRepairError",
    "assess_report_repair_candidate",
    "build_generated_report_repair_candidate",
    "build_report_repair_candidate",
    "create_report_repair_task",
    "record_report_repair_revalidation",
]
