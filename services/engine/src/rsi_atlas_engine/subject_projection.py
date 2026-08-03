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
    BitcoinBlockObservation,
    EvmBlockObservation,
    MarketTick,
    MaterialityOutcome,
    Observation,
    ObservationPayloadKind,
    ObservationQuality,
    ProviderQualityState,
    SolanaSlotObservation,
    SourceFamily,
    SubjectObservationAuthority,
    SubjectObservationBinding,
)
from rsi_atlas_research import WorkflowStep

_SUBJECT_PATTERN = r"^subject:[0-9a-f]{32}$"
_SOURCE_SUBJECT_PATTERN = r"^[a-z0-9][a-z0-9:_./-]{0,127}$"
_REPORT_PATTERN = r"^report:[0-9a-f]{64}$"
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
    "SubjectMarketProjection",
    "SubjectResearchProjection",
    "build_subject_alert_projection",
    "build_subject_chain_projection",
    "build_subject_market_projection",
    "build_subject_research_projection",
]
