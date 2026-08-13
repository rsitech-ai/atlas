from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID

import pytest
from rsi_atlas_collectors import import_fixture
from rsi_atlas_contracts import (
    AlertLifecycle,
    ArtifactCommandContext,
    CitationRole,
    FindingCompletionStatus,
    MaterialityOutcome,
    ReportPublicationOutcome,
    ReviewAction,
    SpecialistType,
    SubjectObservationAuthority,
    build_subject_observation_binding,
)
from rsi_atlas_engine.subject_projection import (
    build_subject_alert_projection,
    build_subject_chain_projection,
    build_subject_claim_projection,
    build_subject_contradiction_projection,
    build_subject_development_projection,
    build_subject_governance_projection,
    build_subject_market_projection,
    build_subject_research_projection,
    build_subject_specialist_projection,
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


def _report_authority(
    *,
    subject_ids: tuple[str, ...] = (SUBJECT_ID,),
    contradictory_chunk_ids: tuple[str, ...] = ("chunk:" + ("c" * 64),),
    context: ArtifactCommandContext | None = None,
) -> SimpleNamespace:
    recorded_context = context or _context()
    report_id = "report:" + ("d" * 64)
    assertion_id = "assertion:" + ("a" * 64)
    support_chunk_id = "chunk:" + ("b" * 64)
    citations = [
        SimpleNamespace(
            citation_id="citation:" + ("e" * 64),
            assertion_id=assertion_id,
            chunk_id=support_chunk_id,
            role=CitationRole.DIRECT_SUPPORT,
        )
    ]
    if contradictory_chunk_ids:
        citations.append(
            SimpleNamespace(
                citation_id="citation:" + ("f" * 64),
                assertion_id=assertion_id,
                chunk_id=contradictory_chunk_ids[0],
                role=CitationRole.CONTRADICTION,
            )
        )
    return SimpleNamespace(
        checkpoint=SimpleNamespace(
            workflow_id=UUID("40000000-0000-4000-8000-000000000009"),
            step=WorkflowStep.COMPLETED,
            report_id=report_id,
            finding_task_id="task:" + ("7" * 64),
        ),
        query=SimpleNamespace(context=recorded_context, subject_ids=subject_ids),
        report=SimpleNamespace(
            context=recorded_context,
            report_id=report_id,
            version=3,
            outcome=ReportPublicationOutcome.AWAIT_ANALYST_REVIEW,
            recorded_at=NOW,
            assertions=(
                SimpleNamespace(
                    assertion_id=assertion_id,
                    finding_id="finding:" + ("8" * 64),
                    statement="Protocol fees increased after the upgrade.",
                    subject_ids=subject_ids,
                    supporting_chunk_ids=(support_chunk_id,),
                    contradictory_chunk_ids=contradictory_chunk_ids,
                    is_interpretation=False,
                    confidence=0.8,
                ),
            ),
            citations=tuple(citations),
        ),
        finding=SimpleNamespace(
            finding_id="finding:" + ("8" * 64),
            task_id="task:" + ("7" * 64),
            specialist_type=SpecialistType.TOKENOMICS,
            answer="Supply is capped, subject to the documented vesting schedule.",
            supporting_chunk_ids=(support_chunk_id,),
            contradictory_chunk_ids=contradictory_chunk_ids,
            assumptions=("Published schedule remains operative.",),
            uncertainties=("Two allocations need chain reconciliation.",),
            missing_evidence=("Current holder distribution.",),
            completion_status=FindingCompletionStatus.PARTIALLY_SUPPORTED,
            confidence=0.72,
            recorded_at=NOW,
        ),
        review=SimpleNamespace(
            context=recorded_context,
            report_id=report_id,
            action=ReviewAction.APPROVE_WITH_QUALIFICATION,
        ),
    )


def test_subject_specialist_projection_retains_analysis_evidence_and_review() -> None:
    authority = _report_authority()

    records = build_subject_specialist_projection(
        context=_context(),
        subject_id=SUBJECT_ID,
        reports=(authority,),
        specialist_type=SpecialistType.TOKENOMICS,
    )

    assert len(records) == 1
    assert records[0].model_dump(mode="json") == {
        "schema_version": "1.0.0",
        "context": _context().model_dump(mode="json"),
        "subject_id": SUBJECT_ID,
        "workflow_id": "40000000-0000-4000-8000-000000000009",
        "workflow_step": "completed",
        "finding_id": "finding:" + ("8" * 64),
        "specialist_type": "tokenomics",
        "answer": "Supply is capped, subject to the documented vesting schedule.",
        "completion_status": "partially_supported",
        "confidence": 0.72,
        "supporting_chunk_ids": ["chunk:" + ("b" * 64)],
        "contradictory_chunk_ids": ["chunk:" + ("c" * 64)],
        "assumptions": ["Published schedule remains operative."],
        "uncertainties": ["Two allocations need chain reconciliation."],
        "missing_evidence": ["Current holder distribution."],
        "report_id": "report:" + ("d" * 64),
        "report_version": 3,
        "report_outcome": "await_analyst_review",
        "review_action": "approve_with_qualification",
        "recorded_at": "2026-08-03T20:00:00Z",
    }


def test_subject_specialist_projection_filters_type_and_rejects_authority_drift() -> None:
    authority = _report_authority()
    assert (
        build_subject_specialist_projection(
            context=_context(),
            subject_id=SUBJECT_ID,
            reports=(authority,),
            specialist_type=SpecialistType.SECURITY,
        )
        == ()
    )

    authority.checkpoint.finding_task_id = "task:" + ("9" * 64)
    with pytest.raises(ValueError, match="finding task"):
        build_subject_specialist_projection(
            context=_context(),
            subject_id=SUBJECT_ID,
            reports=(authority,),
            specialist_type=SpecialistType.TOKENOMICS,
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


def test_subject_claim_and_contradiction_projections_retain_exact_evidence_and_review() -> None:
    authority = _report_authority()

    claims = build_subject_claim_projection(
        context=_context(),
        subject_id=SUBJECT_ID,
        reports=(
            _report_authority(subject_ids=(OTHER_SUBJECT_ID,)),
            authority,
        ),
    )
    contradictions = build_subject_contradiction_projection(
        context=_context(),
        subject_id=SUBJECT_ID,
        reports=(authority,),
    )

    assert len(claims) == 1
    assert claims[0].model_dump(mode="json") == {
        "schema_version": "1.0.0",
        "context": _context().model_dump(mode="json"),
        "subject_id": SUBJECT_ID,
        "workflow_id": "40000000-0000-4000-8000-000000000009",
        "workflow_step": "completed",
        "report_id": "report:" + ("d" * 64),
        "report_version": 3,
        "report_outcome": "await_analyst_review",
        "assertion_id": "assertion:" + ("a" * 64),
        "statement": "Protocol fees increased after the upgrade.",
        "is_interpretation": False,
        "confidence": 0.8,
        "supporting_chunk_ids": ["chunk:" + ("b" * 64)],
        "direct_support_citation_ids": ["citation:" + ("e" * 64)],
        "contradictory_chunk_ids": ["chunk:" + ("c" * 64)],
        "contradiction_citation_ids": ["citation:" + ("f" * 64)],
        "review_action": "approve_with_qualification",
        "recorded_at": "2026-08-03T20:00:00Z",
    }
    assert len(contradictions) == 1
    assert contradictions[0].assertion_id == claims[0].assertion_id
    assert contradictions[0].contradictory_chunk_ids == ("chunk:" + ("c" * 64),)
    assert contradictions[0].contradiction_citation_ids == ("citation:" + ("f" * 64),)


def test_subject_contradictions_require_exact_conflict_evidence() -> None:
    no_conflict = _report_authority(contradictory_chunk_ids=())
    assert (
        build_subject_contradiction_projection(
            context=_context(),
            subject_id=SUBJECT_ID,
            reports=(no_conflict,),
        )
        == ()
    )

    mismatched = _report_authority()
    mismatched.report.citations[1].chunk_id = "chunk:" + ("9" * 64)
    with pytest.raises(ValueError, match="contradiction citation"):
        build_subject_claim_projection(
            context=_context(),
            subject_id=SUBJECT_ID,
            reports=(mismatched,),
        )


def test_subject_claims_preserve_same_assertion_across_distinct_report_graphs() -> None:
    first = _report_authority()
    second = _report_authority()
    second.checkpoint.workflow_id = UUID("40000000-0000-4000-8000-000000000010")
    second.checkpoint.report_id = "report:" + ("9" * 64)
    second.report.report_id = second.checkpoint.report_id
    second.review.report_id = second.checkpoint.report_id

    claims = build_subject_claim_projection(
        context=_context(),
        subject_id=SUBJECT_ID,
        reports=(first, second),
    )

    assert len(claims) == 2
    assert claims[0].assertion_id == claims[1].assertion_id
    assert claims[0].workflow_id != claims[1].workflow_id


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


def test_subject_governance_and_development_projections_preserve_source_authority() -> None:
    governance_import = import_fixture(
        context=_context(),
        fixture_name="governance_proposal.json",
        now=NOW,
    )
    development_import = import_fixture(
        context=_context(),
        fixture_name="github_release.json",
        now=NOW,
    )
    assert governance_import.observation is not None
    assert development_import.observation is not None
    governance = governance_import.observation
    development = development_import.observation
    governance_binding = build_subject_observation_binding(
        context=_context(),
        subject_id=SUBJECT_ID,
        authority=SubjectObservationAuthority.GOVERNANCE,
        observation_id=governance.header.observation_id,
        observation_type=governance.header.observation_type,
        source_subject_id="protocol:uniswap",
        resolution_confidence=1.0,
        evidence_refs=(governance.header.observation_id,),
        recorded_at=NOW,
    )
    development_binding = build_subject_observation_binding(
        context=_context(),
        subject_id=SUBJECT_ID,
        authority=SubjectObservationAuthority.DEVELOPMENT,
        observation_id=development.header.observation_id,
        observation_type=development.header.observation_type,
        source_subject_id="repo:rsi/atlas",
        resolution_confidence=1.0,
        evidence_refs=(development.header.observation_id,),
        recorded_at=NOW,
    )

    governance_projection = build_subject_governance_projection(
        context=_context(),
        subject_id=SUBJECT_ID,
        bound_observations=((governance_binding, governance),),
    )
    development_projection = build_subject_development_projection(
        context=_context(),
        subject_id=SUBJECT_ID,
        bound_observations=((development_binding, development),),
    )

    assert governance_projection[0].proposal_id == "prop-42"
    assert governance_projection[0].status == "executed"
    assert governance_projection[0].participation_bps == 4_200
    assert development_projection[0].repository == "rsi/atlas"
    assert development_projection[0].event_type == "release"
    assert development_projection[0].ref == "v0.1.0"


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
