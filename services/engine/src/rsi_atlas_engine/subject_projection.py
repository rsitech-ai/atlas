"""Strict workspace-scoped read projections for canonical subject dossiers."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from rsi_atlas_contracts import (
    AlertLifecycle,
    ArtifactCommandContext,
    BitcoinBlockObservation,
    CitationRole,
    EvmBlockObservation,
    FindingCompletionStatus,
    GitHubRecord,
    GovernanceRecord,
    MarketTick,
    MaterialityOutcome,
    Observation,
    ObservationPayloadKind,
    ObservationQuality,
    ProviderQualityState,
    ReportPublicationOutcome,
    ReviewAction,
    SolanaSlotObservation,
    SourceFamily,
    SpecialistType,
    SubjectObservationAuthority,
    SubjectObservationBinding,
)
from rsi_atlas_research import WorkflowStep

_SUBJECT_PATTERN = r"^subject:[0-9a-f]{32}$"
_SOURCE_SUBJECT_PATTERN = r"^[a-z0-9][a-z0-9:_./-]{0,127}$"
_REPORT_PATTERN = r"^report:[0-9a-f]{64}$"
_ASSERTION_PATTERN = r"^assertion:[0-9a-f]{64}$"
_CHUNK_PATTERN = r"^chunk:[0-9a-f]{64}$"
_CITATION_PATTERN = r"^citation:[0-9a-f]{64}$"
_FINDING_PATTERN = r"^finding:[0-9a-f]{64}$"
_ALERT_PATTERN = r"^alert:[0-9a-f]{64}$"
_RULE_PATTERN = r"^rule:[a-z0-9][a-z0-9._-]{0,63}$"
_CANONICAL_PATTERN = r"^canonical:[0-9a-f]{64}$"
_OBSERVATION_PATTERN = r"^observation:[0-9a-f]{64}$"
_EXACT_NUMBER_PATTERN = r"^-?[0-9]+(?:\.[0-9]+)?$"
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
    finding_task_id: str | None
    updated_at: datetime


class ResearchWorkflowEvidence(Protocol):
    checkpoint: _WorkflowCheckpointEvidence
    title: str
    query: _ResearchQueryEvidence | None


class _SubjectAssertionEvidence(Protocol):
    assertion_id: str
    finding_id: str
    statement: str
    subject_ids: tuple[str, ...]
    supporting_chunk_ids: tuple[str, ...]
    contradictory_chunk_ids: tuple[str, ...]
    is_interpretation: bool
    confidence: float


class _SubjectCitationEvidence(Protocol):
    citation_id: str
    assertion_id: str
    chunk_id: str
    role: CitationRole


class _SubjectReportEvidence(Protocol):
    context: ArtifactCommandContext
    report_id: str
    version: int
    outcome: ReportPublicationOutcome
    recorded_at: datetime
    assertions: tuple[_SubjectAssertionEvidence, ...]
    citations: tuple[_SubjectCitationEvidence, ...]


class _SubjectReviewEvidence(Protocol):
    context: ArtifactCommandContext
    report_id: str
    action: ReviewAction


class _SubjectFindingEvidence(Protocol):
    finding_id: str
    task_id: str
    specialist_type: SpecialistType
    answer: str
    supporting_chunk_ids: tuple[str, ...]
    contradictory_chunk_ids: tuple[str, ...]
    assumptions: tuple[str, ...]
    uncertainties: tuple[str, ...]
    missing_evidence: tuple[str, ...]
    completion_status: FindingCompletionStatus
    confidence: float
    recorded_at: datetime


class SubjectReportAuthorityEvidence(Protocol):
    checkpoint: _WorkflowCheckpointEvidence
    query: _ResearchQueryEvidence
    finding: _SubjectFindingEvidence
    report: _SubjectReportEvidence
    review: _SubjectReviewEvidence | None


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


class SubjectSpecialistProjection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = Field(default="1.0.0", pattern=r"^1\.0\.0$")
    context: ArtifactCommandContext
    subject_id: str = Field(pattern=_SUBJECT_PATTERN)
    workflow_id: UUID
    workflow_step: WorkflowStep
    finding_id: str = Field(pattern=_FINDING_PATTERN)
    specialist_type: SpecialistType
    answer: str = Field(min_length=1, max_length=4_000)
    completion_status: FindingCompletionStatus
    confidence: float = Field(ge=0.0, le=1.0)
    supporting_chunk_ids: tuple[str, ...] = Field(max_length=32)
    contradictory_chunk_ids: tuple[str, ...] = Field(max_length=32)
    assumptions: tuple[str, ...]
    uncertainties: tuple[str, ...]
    missing_evidence: tuple[str, ...]
    report_id: str = Field(pattern=_REPORT_PATTERN)
    report_version: int = Field(ge=1, le=10_000)
    report_outcome: ReportPublicationOutcome
    review_action: ReviewAction | None = None
    recorded_at: datetime


class SubjectClaimProjection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = Field(default="1.0.0", pattern=r"^1\.0\.0$")
    context: ArtifactCommandContext
    subject_id: str = Field(pattern=_SUBJECT_PATTERN)
    workflow_id: UUID
    workflow_step: WorkflowStep
    report_id: str = Field(pattern=_REPORT_PATTERN)
    report_version: int = Field(ge=1, le=10_000)
    report_outcome: ReportPublicationOutcome
    assertion_id: str = Field(pattern=_ASSERTION_PATTERN)
    statement: str = Field(min_length=1, max_length=2_000)
    is_interpretation: bool
    confidence: float = Field(ge=0.0, le=1.0)
    supporting_chunk_ids: tuple[str, ...] = Field(min_length=1, max_length=32)
    direct_support_citation_ids: tuple[str, ...] = Field(min_length=1, max_length=256)
    contradictory_chunk_ids: tuple[str, ...] = Field(max_length=32)
    contradiction_citation_ids: tuple[str, ...] = Field(max_length=256)
    review_action: ReviewAction | None = None
    recorded_at: datetime


class SubjectContradictionProjection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = Field(default="1.0.0", pattern=r"^1\.0\.0$")
    context: ArtifactCommandContext
    subject_id: str = Field(pattern=_SUBJECT_PATTERN)
    workflow_id: UUID
    workflow_step: WorkflowStep
    report_id: str = Field(pattern=_REPORT_PATTERN)
    report_version: int = Field(ge=1, le=10_000)
    report_outcome: ReportPublicationOutcome
    assertion_id: str = Field(pattern=_ASSERTION_PATTERN)
    statement: str = Field(min_length=1, max_length=2_000)
    is_interpretation: bool
    confidence: float = Field(ge=0.0, le=1.0)
    supporting_chunk_ids: tuple[str, ...] = Field(min_length=1, max_length=32)
    contradictory_chunk_ids: tuple[str, ...] = Field(min_length=1, max_length=32)
    contradiction_citation_ids: tuple[str, ...] = Field(max_length=256)
    review_action: ReviewAction | None = None
    recorded_at: datetime


class SubjectMarketProjection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = Field(default="1.0.0", pattern=r"^1\.0\.0$")
    context: ArtifactCommandContext
    subject_id: str = Field(pattern=_SUBJECT_PATTERN)
    source_subject_id: str = Field(pattern=_SOURCE_SUBJECT_PATTERN)
    observation_id: str = Field(pattern=_OBSERVATION_PATTERN)
    observation_type: ObservationPayloadKind
    source_family: SourceFamily
    quality: ObservationQuality
    provider_quality: ProviderQualityState
    event_time: datetime
    available_time: datetime
    venue: str = Field(min_length=1, max_length=64)
    venue_symbol: str = Field(min_length=1, max_length=64)
    base: str = Field(min_length=1, max_length=32)
    quote: str = Field(min_length=1, max_length=32)
    instrument_type: str = Field(min_length=1, max_length=32)
    sequence: int = Field(ge=0)
    bid: str = Field(pattern=_EXACT_NUMBER_PATTERN)
    ask: str = Field(pattern=_EXACT_NUMBER_PATTERN)
    last: str = Field(pattern=_EXACT_NUMBER_PATTERN)


class SubjectChainProjection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = Field(default="1.0.0", pattern=r"^1\.0\.0$")
    context: ArtifactCommandContext
    subject_id: str = Field(pattern=_SUBJECT_PATTERN)
    source_subject_id: str = Field(pattern=_SOURCE_SUBJECT_PATTERN)
    observation_id: str = Field(pattern=_OBSERVATION_PATTERN)
    observation_type: ObservationPayloadKind
    source_family: SourceFamily
    quality: ObservationQuality
    provider_quality: ProviderQualityState
    event_time: datetime
    available_time: datetime
    finality: str | None = Field(default=None, min_length=1, max_length=32)
    network: str = Field(min_length=1, max_length=64)
    height: int = Field(ge=0)
    block_reference: str = Field(min_length=1, max_length=128)
    transaction_count: int = Field(ge=0)
    measurement_name: str = Field(pattern=r"^(fee_rate_sat_vb|gas_used|fee_lamports)$")
    measurement_value: str = Field(pattern=_EXACT_NUMBER_PATTERN)


class SubjectGovernanceProjection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = Field(default="1.0.0", pattern=r"^1\.0\.0$")
    context: ArtifactCommandContext
    subject_id: str = Field(pattern=_SUBJECT_PATTERN)
    source_subject_id: str = Field(pattern=_SOURCE_SUBJECT_PATTERN)
    observation_id: str = Field(pattern=_OBSERVATION_PATTERN)
    observation_type: ObservationPayloadKind
    source_family: SourceFamily
    quality: ObservationQuality
    provider_quality: ProviderQualityState
    event_time: datetime
    available_time: datetime
    proposal_id: str = Field(min_length=1, max_length=128)
    on_chain_execution_id: str | None = Field(default=None, max_length=128)
    off_chain_discussion_id: str | None = Field(default=None, max_length=128)
    status: str = Field(pattern=r"^(draft|active|passed|failed|executed|cancelled|vetoed)$")
    quorum_reached: bool
    participation_bps: int = Field(ge=0, le=10_000)


class SubjectDevelopmentProjection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = Field(default="1.0.0", pattern=r"^1\.0\.0$")
    context: ArtifactCommandContext
    subject_id: str = Field(pattern=_SUBJECT_PATTERN)
    source_subject_id: str = Field(pattern=_SOURCE_SUBJECT_PATTERN)
    observation_id: str = Field(pattern=_OBSERVATION_PATTERN)
    observation_type: ObservationPayloadKind
    source_family: SourceFamily
    quality: ObservationQuality
    provider_quality: ProviderQualityState
    event_time: datetime
    available_time: datetime
    repository: str = Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
    event_type: str = Field(pattern=r"^(commit|tag|release|pull_request|issue|advisory|workflow)$")
    cursor: str = Field(min_length=1, max_length=256)
    rate_limit_remaining: int = Field(ge=0, le=100_000)
    rate_limit_reset_at: datetime
    ref: str = Field(min_length=1, max_length=256)
    is_bot: bool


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


@dataclass(frozen=True, slots=True)
class _SubjectAssertionAuthority:
    workflow_id: UUID
    workflow_step: WorkflowStep
    report_id: str
    report_version: int
    report_outcome: ReportPublicationOutcome
    assertion: _SubjectAssertionEvidence
    direct_support_citation_ids: tuple[str, ...]
    contradiction_citation_ids: tuple[str, ...]
    review_action: ReviewAction | None
    recorded_at: datetime


def build_subject_specialist_projection(
    *,
    context: ArtifactCommandContext,
    subject_id: str,
    reports: Iterable[SubjectReportAuthorityEvidence],
    specialist_type: SpecialistType,
) -> tuple[SubjectSpecialistProjection, ...]:
    """Project one specialist plane from its exact durable finding/report graph."""

    if specialist_type not in {
        SpecialistType.TOKENOMICS,
        SpecialistType.SECURITY,
        SpecialistType.TREASURY,
    }:
        raise ValueError("specialist type is not a dossier analysis authority")
    command = ArtifactCommandContext.model_validate(context)
    records: list[SubjectSpecialistProjection] = []
    seen: set[tuple[UUID, str]] = set()
    for authority in reports:
        query = authority.query
        if subject_id not in query.subject_ids:
            continue
        finding = authority.finding
        if finding.specialist_type is not specialist_type:
            continue
        checkpoint = authority.checkpoint
        report = authority.report
        if (
            query.context.tenant_id != command.tenant_id
            or query.context.workspace_id != command.workspace_id
            or report.context.tenant_id != command.tenant_id
            or report.context.workspace_id != command.workspace_id
        ):
            raise ValueError("subject specialist analysis has mismatched workspace context")
        if checkpoint.finding_task_id != finding.task_id:
            raise ValueError("subject specialist finding task does not match workflow checkpoint")
        if checkpoint.report_id != report.report_id:
            raise ValueError("subject specialist report does not match workflow checkpoint")
        if any(assertion.finding_id != finding.finding_id for assertion in report.assertions):
            raise ValueError("subject specialist report does not match finding authority")
        review = authority.review
        if review is not None and (
            review.context.tenant_id != command.tenant_id
            or review.context.workspace_id != command.workspace_id
            or review.report_id != report.report_id
        ):
            raise ValueError("subject specialist review does not match report authority")
        identity = (checkpoint.workflow_id, finding.finding_id)
        if identity in seen:
            raise ValueError("subject specialist analysis identity is duplicated")
        seen.add(identity)
        records.append(
            SubjectSpecialistProjection(
                context=command,
                subject_id=subject_id,
                workflow_id=checkpoint.workflow_id,
                workflow_step=checkpoint.step,
                finding_id=finding.finding_id,
                specialist_type=finding.specialist_type,
                answer=finding.answer,
                completion_status=finding.completion_status,
                confidence=finding.confidence,
                supporting_chunk_ids=finding.supporting_chunk_ids,
                contradictory_chunk_ids=finding.contradictory_chunk_ids,
                assumptions=finding.assumptions,
                uncertainties=finding.uncertainties,
                missing_evidence=finding.missing_evidence,
                report_id=report.report_id,
                report_version=report.version,
                report_outcome=report.outcome,
                review_action=review.action if review is not None else None,
                recorded_at=finding.recorded_at,
            )
        )
        if len(records) == _MAX_RECORDS:
            break
    return tuple(records)


def build_subject_claim_projection(
    *,
    context: ArtifactCommandContext,
    subject_id: str,
    reports: Iterable[SubjectReportAuthorityEvidence],
) -> tuple[SubjectClaimProjection, ...]:
    """Project atomic report assertions with exact evidence and review authority."""

    command = ArtifactCommandContext.model_validate(context)
    records: list[SubjectClaimProjection] = []
    seen: set[tuple[UUID, str, str]] = set()
    for authority in _subject_assertion_authority(
        context=command,
        subject_id=subject_id,
        reports=reports,
    ):
        assertion = authority.assertion
        identity = (authority.workflow_id, authority.report_id, assertion.assertion_id)
        if identity in seen:
            raise ValueError("subject claim identity is duplicated")
        seen.add(identity)
        records.append(
            SubjectClaimProjection(
                context=command,
                subject_id=subject_id,
                workflow_id=authority.workflow_id,
                workflow_step=authority.workflow_step,
                report_id=authority.report_id,
                report_version=authority.report_version,
                report_outcome=authority.report_outcome,
                assertion_id=assertion.assertion_id,
                statement=assertion.statement,
                is_interpretation=assertion.is_interpretation,
                confidence=assertion.confidence,
                supporting_chunk_ids=assertion.supporting_chunk_ids,
                direct_support_citation_ids=authority.direct_support_citation_ids,
                contradictory_chunk_ids=assertion.contradictory_chunk_ids,
                contradiction_citation_ids=authority.contradiction_citation_ids,
                review_action=authority.review_action,
                recorded_at=authority.recorded_at,
            )
        )
        if len(records) == _MAX_RECORDS:
            break
    return tuple(records)


def build_subject_contradiction_projection(
    *,
    context: ArtifactCommandContext,
    subject_id: str,
    reports: Iterable[SubjectReportAuthorityEvidence],
) -> tuple[SubjectContradictionProjection, ...]:
    """Project only assertions carrying explicit contradictory evidence."""

    command = ArtifactCommandContext.model_validate(context)
    records: list[SubjectContradictionProjection] = []
    seen: set[tuple[UUID, str, str]] = set()
    for authority in _subject_assertion_authority(
        context=command,
        subject_id=subject_id,
        reports=reports,
    ):
        assertion = authority.assertion
        if not assertion.contradictory_chunk_ids:
            continue
        identity = (authority.workflow_id, authority.report_id, assertion.assertion_id)
        if identity in seen:
            raise ValueError("subject contradiction identity is duplicated")
        seen.add(identity)
        records.append(
            SubjectContradictionProjection(
                context=command,
                subject_id=subject_id,
                workflow_id=authority.workflow_id,
                workflow_step=authority.workflow_step,
                report_id=authority.report_id,
                report_version=authority.report_version,
                report_outcome=authority.report_outcome,
                assertion_id=assertion.assertion_id,
                statement=assertion.statement,
                is_interpretation=assertion.is_interpretation,
                confidence=assertion.confidence,
                supporting_chunk_ids=assertion.supporting_chunk_ids,
                contradictory_chunk_ids=assertion.contradictory_chunk_ids,
                contradiction_citation_ids=authority.contradiction_citation_ids,
                review_action=authority.review_action,
                recorded_at=authority.recorded_at,
            )
        )
        if len(records) == _MAX_RECORDS:
            break
    return tuple(records)


def _subject_assertion_authority(
    *,
    context: ArtifactCommandContext,
    subject_id: str,
    reports: Iterable[SubjectReportAuthorityEvidence],
) -> Iterator[_SubjectAssertionAuthority]:
    for authority in reports:
        query = authority.query
        if subject_id not in query.subject_ids:
            continue
        report = authority.report
        checkpoint = authority.checkpoint
        if (
            query.context.tenant_id != context.tenant_id
            or query.context.workspace_id != context.workspace_id
            or report.context.tenant_id != context.tenant_id
            or report.context.workspace_id != context.workspace_id
        ):
            raise ValueError("subject report has mismatched workspace context")
        if checkpoint.report_id != report.report_id:
            raise ValueError("subject report does not match workflow checkpoint")
        review = authority.review
        if review is not None and (
            review.context.tenant_id != context.tenant_id
            or review.context.workspace_id != context.workspace_id
            or review.report_id != report.report_id
        ):
            raise ValueError("subject report review does not match report authority")
        assertion_ids = tuple(assertion.assertion_id for assertion in report.assertions)
        if len(set(assertion_ids)) != len(assertion_ids):
            raise ValueError("subject report assertion identity is duplicated")
        if any(citation.assertion_id not in assertion_ids for citation in report.citations):
            raise ValueError("subject report citation references an unknown assertion")
        for assertion in report.assertions:
            if subject_id not in assertion.subject_ids:
                continue
            direct_support = tuple(
                citation
                for citation in report.citations
                if citation.assertion_id == assertion.assertion_id
                and citation.role is CitationRole.DIRECT_SUPPORT
            )
            if not direct_support or any(
                citation.chunk_id not in assertion.supporting_chunk_ids
                for citation in direct_support
            ):
                raise ValueError("subject claim direct support does not match assertion evidence")
            contradiction = tuple(
                citation
                for citation in report.citations
                if citation.assertion_id == assertion.assertion_id
                and citation.role is CitationRole.CONTRADICTION
            )
            if any(
                citation.chunk_id not in assertion.contradictory_chunk_ids
                for citation in contradiction
            ):
                raise ValueError("subject contradiction citation does not match conflict evidence")
            yield _SubjectAssertionAuthority(
                workflow_id=checkpoint.workflow_id,
                workflow_step=checkpoint.step,
                report_id=report.report_id,
                report_version=report.version,
                report_outcome=report.outcome,
                assertion=assertion,
                direct_support_citation_ids=tuple(
                    citation.citation_id for citation in direct_support
                ),
                contradiction_citation_ids=tuple(
                    citation.citation_id for citation in contradiction
                ),
                review_action=review.action if review is not None else None,
                recorded_at=report.recorded_at,
            )


def build_subject_market_projection(
    *,
    context: ArtifactCommandContext,
    subject_id: str,
    bound_observations: Iterable[tuple[SubjectObservationBinding, Observation]],
) -> tuple[SubjectMarketProjection, ...]:
    """Project exact market values without collapsing source and canonical identity."""

    command = ArtifactCommandContext.model_validate(context)
    records: list[SubjectMarketProjection] = []
    seen: set[str] = set()
    for binding, observation in bound_observations:
        _validate_observation_binding(
            context=command,
            subject_id=subject_id,
            authority=SubjectObservationAuthority.MARKET,
            binding=binding,
            observation=observation,
        )
        if observation.header.observation_id in seen:
            raise ValueError("market observation identity is duplicated")
        seen.add(observation.header.observation_id)
        payload = observation.payload
        if not isinstance(payload, MarketTick):
            raise ValueError("market observation payload is inconsistent")
        header = observation.header
        records.append(
            SubjectMarketProjection(
                context=command,
                subject_id=subject_id,
                source_subject_id=binding.source_subject_id,
                observation_id=header.observation_id,
                observation_type=header.observation_type,
                source_family=header.source_family,
                quality=header.quality,
                provider_quality=header.provider_quality,
                event_time=header.event_time,
                available_time=header.available_time,
                venue=payload.instrument.venue,
                venue_symbol=payload.instrument.venue_symbol,
                base=payload.instrument.base,
                quote=payload.instrument.quote,
                instrument_type=payload.instrument.instrument_type,
                sequence=payload.sequence,
                bid=payload.bid,
                ask=payload.ask,
                last=payload.last,
            )
        )
        if len(records) == _MAX_RECORDS:
            break
    return tuple(records)


def build_subject_chain_projection(
    *,
    context: ArtifactCommandContext,
    subject_id: str,
    bound_observations: Iterable[tuple[SubjectObservationBinding, Observation]],
) -> tuple[SubjectChainProjection, ...]:
    """Project chain pins and measurements while retaining current quality/finality."""

    command = ArtifactCommandContext.model_validate(context)
    records: list[SubjectChainProjection] = []
    seen: set[str] = set()
    for binding, observation in bound_observations:
        _validate_observation_binding(
            context=command,
            subject_id=subject_id,
            authority=SubjectObservationAuthority.CHAIN,
            binding=binding,
            observation=observation,
        )
        if observation.header.observation_id in seen:
            raise ValueError("chain observation identity is duplicated")
        seen.add(observation.header.observation_id)
        payload = observation.payload
        if isinstance(payload, BitcoinBlockObservation):
            network = payload.pin.network
            height = payload.pin.block_height
            block_reference = payload.pin.block_hash
            transaction_count = payload.tx_count
            measurement_name = "fee_rate_sat_vb"
            measurement_value = payload.fee_rate_sat_vb
        elif isinstance(payload, EvmBlockObservation):
            network = f"evm:{payload.pin.chain_id}"
            height = payload.pin.block_number
            block_reference = payload.pin.block_hash
            transaction_count = payload.tx_count
            measurement_name = "gas_used"
            measurement_value = str(payload.gas_used)
        elif isinstance(payload, SolanaSlotObservation):
            network = payload.pin.cluster
            height = payload.pin.slot
            block_reference = payload.pin.blockhash
            transaction_count = payload.tx_count
            measurement_name = "fee_lamports"
            measurement_value = str(payload.fee_lamports)
        else:
            raise ValueError("chain observation payload is inconsistent")
        header = observation.header
        records.append(
            SubjectChainProjection(
                context=command,
                subject_id=subject_id,
                source_subject_id=binding.source_subject_id,
                observation_id=header.observation_id,
                observation_type=header.observation_type,
                source_family=header.source_family,
                quality=header.quality,
                provider_quality=header.provider_quality,
                event_time=header.event_time,
                available_time=header.available_time,
                finality=header.finality.value if header.finality is not None else None,
                network=network,
                height=height,
                block_reference=block_reference,
                transaction_count=transaction_count,
                measurement_name=measurement_name,
                measurement_value=measurement_value,
            )
        )
        if len(records) == _MAX_RECORDS:
            break
    return tuple(records)


def build_subject_governance_projection(
    *,
    context: ArtifactCommandContext,
    subject_id: str,
    bound_observations: Iterable[tuple[SubjectObservationBinding, Observation]],
) -> tuple[SubjectGovernanceProjection, ...]:
    """Project explicit governance records with on/off-chain identity retained."""

    command = ArtifactCommandContext.model_validate(context)
    records: list[SubjectGovernanceProjection] = []
    seen: set[str] = set()
    for binding, observation in bound_observations:
        _validate_observation_binding(
            context=command,
            subject_id=subject_id,
            authority=SubjectObservationAuthority.GOVERNANCE,
            binding=binding,
            observation=observation,
        )
        if observation.header.observation_id in seen:
            raise ValueError("governance observation identity is duplicated")
        seen.add(observation.header.observation_id)
        payload = observation.payload
        if not isinstance(payload, GovernanceRecord):
            raise ValueError("governance observation payload is inconsistent")
        header = observation.header
        records.append(
            SubjectGovernanceProjection(
                context=command,
                subject_id=subject_id,
                source_subject_id=binding.source_subject_id,
                observation_id=header.observation_id,
                observation_type=header.observation_type,
                source_family=header.source_family,
                quality=header.quality,
                provider_quality=header.provider_quality,
                event_time=header.event_time,
                available_time=header.available_time,
                proposal_id=payload.proposal_id,
                on_chain_execution_id=payload.on_chain_execution_id,
                off_chain_discussion_id=payload.off_chain_discussion_id,
                status=payload.status,
                quorum_reached=payload.quorum_reached,
                participation_bps=payload.participation_bps,
            )
        )
        if len(records) == _MAX_RECORDS:
            break
    return tuple(records)


def build_subject_development_projection(
    *,
    context: ArtifactCommandContext,
    subject_id: str,
    bound_observations: Iterable[tuple[SubjectObservationBinding, Observation]],
) -> tuple[SubjectDevelopmentProjection, ...]:
    """Project development events without treating raw activity as quality."""

    command = ArtifactCommandContext.model_validate(context)
    records: list[SubjectDevelopmentProjection] = []
    seen: set[str] = set()
    for binding, observation in bound_observations:
        _validate_observation_binding(
            context=command,
            subject_id=subject_id,
            authority=SubjectObservationAuthority.DEVELOPMENT,
            binding=binding,
            observation=observation,
        )
        if observation.header.observation_id in seen:
            raise ValueError("development observation identity is duplicated")
        seen.add(observation.header.observation_id)
        payload = observation.payload
        if not isinstance(payload, GitHubRecord):
            raise ValueError("development observation payload is inconsistent")
        header = observation.header
        records.append(
            SubjectDevelopmentProjection(
                context=command,
                subject_id=subject_id,
                source_subject_id=binding.source_subject_id,
                observation_id=header.observation_id,
                observation_type=header.observation_type,
                source_family=header.source_family,
                quality=header.quality,
                provider_quality=header.provider_quality,
                event_time=header.event_time,
                available_time=header.available_time,
                repository=payload.repository,
                event_type=payload.event_type,
                cursor=payload.cursor,
                rate_limit_remaining=payload.rate_limit_remaining,
                rate_limit_reset_at=payload.rate_limit_reset_at,
                ref=payload.ref,
                is_bot=payload.is_bot,
            )
        )
        if len(records) == _MAX_RECORDS:
            break
    return tuple(records)


def _validate_observation_binding(
    *,
    context: ArtifactCommandContext,
    subject_id: str,
    authority: SubjectObservationAuthority,
    binding: SubjectObservationBinding,
    observation: Observation,
) -> None:
    if binding.subject_id != subject_id or binding.authority is not authority:
        raise ValueError("observation binding has mismatched canonical subject authority")
    if (
        binding.context.tenant_id != context.tenant_id
        or binding.context.workspace_id != context.workspace_id
        or observation.context.tenant_id != context.tenant_id
        or observation.context.workspace_id != context.workspace_id
    ):
        raise ValueError("observation has mismatched workspace context")
    header = observation.header
    if (
        binding.observation_id != header.observation_id
        or binding.observation_type is not header.observation_type
        or binding.source_subject_id not in header.subject_ids
    ):
        raise ValueError("observation binding does not match source authority")


__all__ = [
    "SubjectAlertProjection",
    "SubjectChainProjection",
    "SubjectClaimProjection",
    "SubjectContradictionProjection",
    "SubjectDevelopmentProjection",
    "SubjectGovernanceProjection",
    "SubjectMarketProjection",
    "SubjectReportAuthorityEvidence",
    "SubjectResearchProjection",
    "SubjectSpecialistProjection",
    "build_subject_alert_projection",
    "build_subject_chain_projection",
    "build_subject_claim_projection",
    "build_subject_contradiction_projection",
    "build_subject_development_projection",
    "build_subject_governance_projection",
    "build_subject_market_projection",
    "build_subject_research_projection",
    "build_subject_specialist_projection",
]
