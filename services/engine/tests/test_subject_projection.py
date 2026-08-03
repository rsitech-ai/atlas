from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID

import pytest
from rsi_atlas_collectors import import_fixture
from rsi_atlas_contracts import (
    AlertLifecycle,
    ArtifactCommandContext,
    MaterialityOutcome,
    SubjectObservationAuthority,
    build_subject_observation_binding,
)
from rsi_atlas_engine.subject_projection import (
    build_subject_alert_projection,
    build_subject_chain_projection,
    build_subject_market_projection,
    build_subject_research_projection,
)
from rsi_atlas_research import WorkflowStep

TENANT_ID = UUID("10000000-0000-4000-8000-000000000001")
WORKSPACE_ID = UUID("10000000-0000-4000-8000-000000000002")
ACTOR_ID = UUID("10000000-0000-4000-8000-000000000003")
TRACE_ID = UUID("10000000-0000-4000-8000-000000000004")
SUBJECT_ID = "subject:20000000000040008000000000000001"
OTHER_SUBJECT_ID = "subject:20000000000040008000000000000002"
NOW = datetime(2026, 8, 3, 20, 0, tzinfo=UTC)


def _context(
    *,
    workspace_id: UUID = WORKSPACE_ID,
    actor_id: UUID = ACTOR_ID,
) -> ArtifactCommandContext:
    return ArtifactCommandContext(
        tenant_id=TENANT_ID,
        workspace_id=workspace_id,
        actor_id=actor_id,
        trace_id=TRACE_ID,
    )


def _workflow(
    *,
    subject_ids: tuple[str, ...],
    workflow_id: UUID,
    context: ArtifactCommandContext | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        checkpoint=SimpleNamespace(
            workflow_id=workflow_id,
            query_id=UUID("30000000-0000-4000-8000-000000000001"),
            step=WorkflowStep.AWAITING_HUMAN,
            report_id="report:" + ("a" * 64),
            updated_at=NOW,
        ),
        title="Protocol risk review",
        query=SimpleNamespace(
            context=context or _context(),
            subject_ids=subject_ids,
            document_version_ids=("canonical:" + ("b" * 64),),
        ),
    )


def _alert(
    *,
    subject_id: str,
    alert_id: str,
    context: ArtifactCommandContext | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        context=context or _context(),
        subject_id=subject_id,
        alert_id=alert_id,
        rule_id="rule:price_threshold",
        severity=MaterialityOutcome.HIGH,
        status=AlertLifecycle.VALIDATED,
        detected_at=NOW,
        event_time=NOW,
        change_summary="Price crossed the configured threshold.",
        affected_report_ids=("report:" + ("c" * 64),),
    )


def _alert_binding(
    *,
    alert_id: str,
    subject_id: str = SUBJECT_ID,
    source_subject_id: str = "instrument:btc-usd",
    context: ArtifactCommandContext | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        context=context or _context(),
        subject_id=subject_id,
        alert_id=alert_id,
        source_subject_id=source_subject_id,
    )


def test_subject_research_projection_filters_exact_canonical_scope() -> None:
    matching_id = UUID("40000000-0000-4000-8000-000000000001")
    recorded_context = _context(actor_id=UUID("10000000-0000-4000-8000-000000000099"))
    projection = build_subject_research_projection(
        context=_context(),
        subject_id=SUBJECT_ID,
        workflows=(
            _workflow(subject_ids=(OTHER_SUBJECT_ID,), workflow_id=UUID(int=2)),
            _workflow(
                subject_ids=(SUBJECT_ID,),
                workflow_id=matching_id,
                context=recorded_context,
            ),
            SimpleNamespace(query=None),
        ),
    )

    assert len(projection) == 1
    assert projection[0].model_dump(mode="json") == {
        "schema_version": "1.0.0",
        "context": _context().model_dump(mode="json"),
        "subject_id": SUBJECT_ID,
        "workflow_id": str(matching_id),
        "query_id": "30000000-0000-4000-8000-000000000001",
        "title": "Protocol risk review",
        "step": "awaiting_human",
        "report_id": "report:" + ("a" * 64),
        "updated_at": "2026-08-03T20:00:00Z",
        "document_version_ids": ["canonical:" + ("b" * 64)],
    }


def test_subject_alert_projection_filters_exact_canonical_scope() -> None:
    matching_id = "alert:" + ("d" * 64)
    recorded_context = _context(actor_id=UUID("10000000-0000-4000-8000-000000000099"))
    projection = build_subject_alert_projection(
        context=_context(),
        subject_id=SUBJECT_ID,
        bound_alerts=(
            (
                _alert_binding(alert_id=matching_id, context=recorded_context),
                _alert(
                    subject_id="instrument:btc-usd",
                    alert_id=matching_id,
                    context=recorded_context,
                ),
            ),
        ),
    )

    assert len(projection) == 1
    assert projection[0].model_dump(mode="json") == {
        "schema_version": "1.0.0",
        "context": _context().model_dump(mode="json"),
        "subject_id": SUBJECT_ID,
        "source_subject_id": "instrument:btc-usd",
        "alert_id": matching_id,
        "rule_id": "rule:price_threshold",
        "severity": "high",
        "status": "validated",
        "detected_at": "2026-08-03T20:00:00Z",
        "event_time": "2026-08-03T20:00:00Z",
        "change_summary": "Price crossed the configured threshold.",
        "affected_report_ids": ["report:" + ("c" * 64)],
    }


def test_subject_market_projection_preserves_exact_decimal_market_values() -> None:
    imported = import_fixture(context=_context(), fixture_name="market_tick.json", now=NOW)
    assert imported.observation is not None
    observation = imported.observation
    binding = build_subject_observation_binding(
        context=_context(),
        subject_id=SUBJECT_ID,
        authority=SubjectObservationAuthority.MARKET,
        observation_id=observation.header.observation_id,
        observation_type=observation.header.observation_type,
        source_subject_id="instrument:btc-usd",
        resolution_confidence=1.0,
        evidence_refs=(observation.header.observation_id,),
        recorded_at=NOW,
    )

    projection = build_subject_market_projection(
        context=_context(),
        subject_id=SUBJECT_ID,
        bound_observations=((binding, observation),),
    )

    assert len(projection) == 1
    record = projection[0]
    assert record.subject_id == SUBJECT_ID
    assert record.source_subject_id == "instrument:btc-usd"
    assert (record.venue, record.venue_symbol, record.instrument_type) == (
        "fixture",
        "BTC-USD",
        "spot",
    )
    assert (record.bid, record.ask, record.last, record.quote) == (
        "64000.00",
        "64001.00",
        "64000.50",
        "USD",
    )


@pytest.mark.parametrize(
    ("fixture_name", "network", "height", "measurement_name", "measurement_value"),
    [
        ("bitcoin_block.json", "regtest", 100, "fee_rate_sat_vb", "12.5"),
        ("evm_block.json", "evm:1", 20_000_000, "gas_used", "15000000"),
        ("solana_slot.json", "localnet", 1_234_567, "fee_lamports", "5000"),
    ],
)
def test_subject_chain_projection_preserves_pin_and_measurement(
    fixture_name: str,
    network: str,
    height: int,
    measurement_name: str,
    measurement_value: str,
) -> None:
    imported = import_fixture(context=_context(), fixture_name=fixture_name, now=NOW)
    assert imported.observation is not None
    observation = imported.observation
    binding = build_subject_observation_binding(
        context=_context(),
        subject_id=SUBJECT_ID,
        authority=SubjectObservationAuthority.CHAIN,
        observation_id=observation.header.observation_id,
        observation_type=observation.header.observation_type,
        source_subject_id=observation.header.subject_ids[0],
        resolution_confidence=1.0,
        evidence_refs=(observation.header.observation_id,),
        recorded_at=NOW,
    )

    projection = build_subject_chain_projection(
        context=_context(),
        subject_id=SUBJECT_ID,
        bound_observations=((binding, observation),),
    )

    assert len(projection) == 1
    record = projection[0]
    assert (record.network, record.height, record.transaction_count) == (
        network,
        height,
        observation.payload.tx_count,
    )
    assert (record.measurement_name, record.measurement_value) == (
        measurement_name,
        measurement_value,
    )
    assert record.block_reference


@pytest.mark.parametrize(
    "builder",
    [build_subject_research_projection, build_subject_alert_projection],
)
def test_subject_projection_rejects_cross_workspace_records(builder: object) -> None:
    other_context = _context(workspace_id=UUID("10000000-0000-4000-8000-000000000099"))
    if builder is build_subject_research_projection:
        records = (
            _workflow(subject_ids=(SUBJECT_ID,), workflow_id=UUID(int=1), context=other_context),
        )
        keyword = "workflows"
    else:
        alert_id = "alert:" + ("f" * 64)
        records = (
            (
                _alert_binding(alert_id=alert_id, context=other_context),
                _alert(
                    subject_id="instrument:btc-usd",
                    alert_id=alert_id,
                    context=other_context,
                ),
            ),
        )
        keyword = "bound_alerts"

    with pytest.raises(ValueError, match="workspace context"):
        builder(context=_context(), subject_id=SUBJECT_ID, **{keyword: records})  # type: ignore[operator]
