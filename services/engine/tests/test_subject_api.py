from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from rsi_atlas_collectors import import_fixture
from rsi_atlas_contracts import (
    AlertLifecycle,
    ArtifactCommandContext,
    CitationRole,
    FindingCompletionStatus,
    MaterialityOutcome,
    QueryFamily,
    ReportPublicationOutcome,
    ResearchQuery,
    ResolutionDecision,
    ReviewAction,
    SpecialistType,
    SubjectAlertBinding,
    SubjectDocumentBinding,
    SubjectDocumentRole,
    SubjectObservationAuthority,
    SubjectObservationBinding,
    SubjectRecord,
    SubjectRelationship,
    SubjectRelationshipType,
    SubjectType,
    build_subject_alert_binding,
    build_subject_document_binding,
    build_subject_observation_binding,
    build_subject_record,
    build_subject_relationship,
)
from rsi_atlas_engine.api import create_app
from rsi_atlas_research import WorkflowStep
from rsi_atlas_storage import SubjectConflictError, SubjectRelationshipEndpointError

TENANT_ID = UUID("10000000-0000-4000-8000-000000000001")
WORKSPACE_ID = UUID("10000000-0000-4000-8000-000000000002")
ACTOR_ID = UUID("10000000-0000-4000-8000-000000000003")
TRACE_ID = UUID("10000000-0000-4000-8000-000000000004")
SUBJECT_UUID = UUID("20000000-0000-4000-8000-000000000001")
TARGET_UUID = UUID("20000000-0000-4000-8000-000000000002")
NOW = datetime(2026, 8, 3, 18, 0, tzinfo=UTC)


def _headers() -> dict[str, str]:
    return {
        "x-rsi-tenant-id": str(TENANT_ID),
        "x-rsi-actor-id": str(ACTOR_ID),
        "x-rsi-trace-id": str(TRACE_ID),
    }


def _context() -> ArtifactCommandContext:
    return ArtifactCommandContext(
        tenant_id=TENANT_ID,
        workspace_id=WORKSPACE_ID,
        actor_id=ACTOR_ID,
        trace_id=TRACE_ID,
    )


def _subject(subject_uuid: UUID = SUBJECT_UUID, name: str = "Uniswap") -> SubjectRecord:
    return build_subject_record(
        context=_context(),
        subject_uuid=subject_uuid,
        subject_type=SubjectType.PROTOCOL,
        canonical_name=name,
        aliases=("UNI Protocol",) if subject_uuid == SUBJECT_UUID else (),
        external_identifiers=(),
        chain_identifiers=(),
        valid_from=NOW,
        resolution_decision=ResolutionDecision.ANALYST_CONFIRMED,
        resolution_confidence=1.0,
        resolution_evidence_refs=("sha256:" + ("a" * 64),),
        recorded_at=NOW,
    )


class SubjectStub:
    def __init__(self) -> None:
        self.subjects: list[SubjectRecord] = []
        self.relationships: list[SubjectRelationship] = []
        self.documents: list[SubjectDocumentBinding] = []
        self.alerts: dict[str, object] = {}
        self.alert_bindings: list[tuple[SubjectAlertBinding, object]] = []
        self.observations: dict[str, object] = {}
        self.observation_bindings: list[tuple[SubjectObservationBinding, object]] = []

    def save_subject(self, *, subject: SubjectRecord) -> SubjectRecord:
        assert subject.context == _context()
        self.subjects = [item for item in self.subjects if item.subject_id != subject.subject_id]
        self.subjects.append(subject)
        return subject

    def get_subject(
        self, *, context: ArtifactCommandContext, subject_id: str
    ) -> SubjectRecord | None:
        assert context == _context()
        return next((item for item in self.subjects if item.subject_id == subject_id), None)

    def list_subjects(self, *, context: ArtifactCommandContext, limit: int) -> list[SubjectRecord]:
        assert context == _context()
        assert limit == 200
        return self.subjects

    def save_relationship(self, *, relationship: SubjectRelationship) -> SubjectRelationship:
        assert relationship.context == _context()
        self.relationships.append(relationship)
        return relationship

    def list_relationships(
        self,
        *,
        context: ArtifactCommandContext,
        subject_id: str | None,
        limit: int,
    ) -> list[SubjectRelationship]:
        assert context == _context()
        assert limit == 200
        return [
            item
            for item in self.relationships
            if subject_id is None
            or item.source_subject_id == subject_id
            or item.target_subject_id == subject_id
        ]

    def register_active_document(
        self,
        *,
        context: ArtifactCommandContext,
        subject_id: str,
        document_version_id: str,
        chunk_set_id: str,
        role: SubjectDocumentRole,
        resolution_confidence: float,
        evidence_refs: tuple[str, ...],
        recorded_at: datetime,
    ) -> SubjectDocumentBinding:
        assert context == _context()
        binding = build_subject_document_binding(
            context=context,
            subject_id=subject_id,
            document_version_id=document_version_id,
            chunk_set_id=chunk_set_id,
            index_version_id=UUID("30000000-0000-4000-8000-000000000001"),
            publication_id="publication:" + ("c" * 64),
            title="Uniswap evidence.pdf",
            source_filename="Uniswap evidence.pdf",
            chunk_count=8,
            activated_at=NOW,
            role=role,
            resolution_confidence=resolution_confidence,
            evidence_refs=evidence_refs,
            recorded_at=recorded_at,
        )
        self.documents.append(binding)
        return binding

    def list_active_documents(
        self,
        *,
        context: ArtifactCommandContext,
        subject_id: str,
        limit: int,
    ) -> list[SubjectDocumentBinding]:
        assert context == _context()
        assert limit == 200
        return [item for item in self.documents if item.subject_id == subject_id]

    def register_alert(
        self,
        *,
        context: ArtifactCommandContext,
        subject_id: str,
        alert_id: str,
        resolution_confidence: float,
        evidence_refs: tuple[str, ...],
        recorded_at: datetime,
    ) -> SubjectAlertBinding:
        alert = self.alerts[alert_id]
        binding = build_subject_alert_binding(
            context=context,
            subject_id=subject_id,
            alert_id=alert_id,
            source_subject_id=alert.subject_id,  # type: ignore[attr-defined]
            resolution_confidence=resolution_confidence,
            evidence_refs=evidence_refs,
            recorded_at=recorded_at,
        )
        self.alert_bindings.append((binding, alert))
        return binding

    def list_bound_alerts(
        self,
        *,
        context: ArtifactCommandContext,
        subject_id: str,
        limit: int,
    ) -> list[tuple[SubjectAlertBinding, object]]:
        assert context == _context()
        assert limit == 200
        return [item for item in self.alert_bindings if item[0].subject_id == subject_id]

    def register_observation(
        self,
        *,
        context: ArtifactCommandContext,
        subject_id: str,
        authority: SubjectObservationAuthority,
        observation_id: str,
        source_subject_id: str,
        resolution_confidence: float,
        evidence_refs: tuple[str, ...],
        recorded_at: datetime,
    ) -> SubjectObservationBinding:
        observation = self.observations[observation_id]
        binding = build_subject_observation_binding(
            context=context,
            subject_id=subject_id,
            authority=authority,
            observation_id=observation_id,
            observation_type=observation.header.observation_type,  # type: ignore[attr-defined]
            source_subject_id=source_subject_id,
            resolution_confidence=resolution_confidence,
            evidence_refs=evidence_refs,
            recorded_at=recorded_at,
        )
        if source_subject_id not in observation.header.subject_ids:  # type: ignore[attr-defined]
            raise ValueError("source subject is absent from observation")
        self.observation_bindings.append((binding, observation))
        return binding

    def list_bound_observations(
        self,
        *,
        context: ArtifactCommandContext,
        subject_id: str,
        authority: SubjectObservationAuthority,
        limit: int,
    ) -> list[tuple[SubjectObservationBinding, object]]:
        assert context == _context()
        assert limit == 200
        return [
            item
            for item in self.observation_bindings
            if item[0].subject_id == subject_id and item[0].authority is authority
        ]


def _registration_payload() -> dict[str, object]:
    return {
        "subject_uuid": str(SUBJECT_UUID),
        "subject_type": "protocol",
        "canonical_name": "Uniswap",
        "aliases": ["UNI Protocol"],
        "external_identifiers": [],
        "chain_identifiers": [],
        "valid_from": NOW.isoformat().replace("+00:00", "Z"),
        "valid_to": None,
        "resolution_decision": "analyst_confirmed",
        "resolution_confidence": 1.0,
        "resolution_evidence_refs": ["sha256:" + ("a" * 64)],
        "recorded_at": NOW.isoformat().replace("+00:00", "Z"),
    }


def test_subject_registration_get_and_list_bind_workspace_context() -> None:
    service = SubjectStub()
    client = TestClient(create_app(subject_service=service, require_ipc_auth=False))

    created = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects",
        headers=_headers(),
        json=_registration_payload(),
    )

    assert created.status_code == 201
    assert created.json()["subject_id"] == "subject:" + SUBJECT_UUID.hex
    assert created.json()["context"] == {
        "tenant_id": str(TENANT_ID),
        "workspace_id": str(WORKSPACE_ID),
        "actor_id": str(ACTOR_ID),
        "trace_id": str(TRACE_ID),
    }

    fetched = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{created.json()['subject_id']}",
        headers=_headers(),
    )
    listed = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects",
        headers=_headers(),
    )
    assert fetched.status_code == 200
    assert fetched.json() == created.json()
    assert listed.status_code == 200
    assert listed.json() == [created.json()]


def test_subject_relationship_is_built_server_side_and_listed_by_subject() -> None:
    service = SubjectStub()
    source = _subject()
    target = _subject(TARGET_UUID, "Ethereum")
    service.subjects = [source, target]
    client = TestClient(create_app(subject_service=service, require_ipc_auth=False))

    response = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/subject-relationships",
        headers=_headers(),
        json={
            "source_subject_id": source.subject_id,
            "target_subject_id": target.subject_id,
            "relationship_type": "operates_on",
            "valid_from": NOW.isoformat().replace("+00:00", "Z"),
            "valid_to": None,
            "resolution_confidence": 0.9,
            "evidence_refs": ["observation:" + ("c" * 64)],
            "recorded_at": NOW.isoformat().replace("+00:00", "Z"),
        },
    )

    assert response.status_code == 201
    expected = build_subject_relationship(
        context=_context(),
        source_subject_id=source.subject_id,
        target_subject_id=target.subject_id,
        relationship_type=SubjectRelationshipType.OPERATES_ON,
        valid_from=NOW,
        resolution_confidence=0.9,
        evidence_refs=("observation:" + ("c" * 64),),
        recorded_at=NOW,
    )
    assert response.json()["relationship_id"] == expected.relationship_id

    listed = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{source.subject_id}/relationships",
        headers=_headers(),
    )
    assert listed.status_code == 200
    assert listed.json() == [response.json()]


def test_subject_document_registration_binds_exact_active_evidence() -> None:
    service = SubjectStub()
    subject = _subject()
    service.subjects = [subject]
    client = TestClient(create_app(subject_service=service, require_ipc_auth=False))
    payload = {
        "document_version_id": "canonical:" + ("a" * 64),
        "chunk_set_id": "chunkset:" + ("b" * 64),
        "role": "primary",
        "resolution_confidence": 1.0,
        "evidence_refs": ["sha256:" + ("d" * 64)],
        "recorded_at": NOW.isoformat().replace("+00:00", "Z"),
    }

    created = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/documents",
        headers=_headers(),
        json=payload,
    )
    listed = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/documents",
        headers=_headers(),
    )

    assert created.status_code == 201
    assert created.json()["binding_id"].startswith("subjectdoc:")
    assert created.json()["title"] == "Uniswap evidence.pdf"
    assert listed.status_code == 200
    assert listed.json() == [created.json()]

    coercion = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/documents",
        headers=_headers(),
        json={**payload, "resolution_confidence": "1.0"},
    )
    assert coercion.status_code == 422


def test_subject_dossier_lists_only_exact_research_and_alert_authority() -> None:
    service = SubjectStub()
    subject = _subject()
    service.subjects = [subject]
    workflow_id = UUID("40000000-0000-4000-8000-000000000001")
    query = ResearchQuery(
        context=_context(),
        query_id=UUID("40000000-0000-4000-8000-000000000002"),
        text="Review protocol risk",
        subject_ids=(subject.subject_id,),
        document_version_ids=("canonical:" + ("a" * 64),),
        chunk_set_ids=("chunkset:" + ("b" * 64),),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    report_id = "report:" + ("c" * 64)
    assertion_id = "assertion:" + ("1" * 64)
    support_chunk_id = "chunk:" + ("2" * 64)
    contradictory_chunk_id = "chunk:" + ("3" * 64)
    report_authority = SimpleNamespace(
        checkpoint=SimpleNamespace(
            workflow_id=workflow_id,
            step=WorkflowStep.AWAITING_HUMAN,
            report_id=report_id,
            finding_task_id="task:" + ("7" * 64),
        ),
        query=query,
        report=SimpleNamespace(
            context=_context(),
            report_id=report_id,
            version=1,
            outcome=ReportPublicationOutcome.AWAIT_ANALYST_REVIEW,
            recorded_at=NOW,
            assertions=(
                SimpleNamespace(
                    assertion_id=assertion_id,
                    finding_id="finding:" + ("8" * 64),
                    statement="Protocol fees increased after the upgrade.",
                    subject_ids=(subject.subject_id,),
                    supporting_chunk_ids=(support_chunk_id,),
                    contradictory_chunk_ids=(contradictory_chunk_id,),
                    is_interpretation=False,
                    confidence=0.8,
                ),
            ),
            citations=(
                SimpleNamespace(
                    citation_id="citation:" + ("4" * 64),
                    assertion_id=assertion_id,
                    chunk_id=support_chunk_id,
                    role=CitationRole.DIRECT_SUPPORT,
                ),
                SimpleNamespace(
                    citation_id="citation:" + ("5" * 64),
                    assertion_id=assertion_id,
                    chunk_id=contradictory_chunk_id,
                    role=CitationRole.CONTRADICTION,
                ),
            ),
        ),
        finding=SimpleNamespace(
            finding_id="finding:" + ("8" * 64),
            task_id="task:" + ("7" * 64),
            specialist_type=SpecialistType.TOKENOMICS,
            answer="Supply is capped, subject to the documented vesting schedule.",
            supporting_chunk_ids=(support_chunk_id,),
            contradictory_chunk_ids=(contradictory_chunk_id,),
            assumptions=(),
            uncertainties=("Holder concentration needs current chain evidence.",),
            missing_evidence=("Current holder distribution.",),
            completion_status=FindingCompletionStatus.PARTIALLY_SUPPORTED,
            confidence=0.72,
            recorded_at=NOW,
        ),
        review=SimpleNamespace(
            context=_context(),
            report_id=report_id,
            action=ReviewAction.APPROVE_WITH_QUALIFICATION,
        ),
    )

    class ResearchStub:
        def list_workflows(
            self,
            *,
            context: ArtifactCommandContext,
            limit: int,
            subject_id: str | None = None,
        ) -> list[object]:
            assert context == _context()
            assert limit == 200
            assert subject_id == subject.subject_id
            return [
                SimpleNamespace(
                    checkpoint=SimpleNamespace(
                        workflow_id=workflow_id,
                        query_id=query.query_id,
                        step=WorkflowStep.AWAITING_HUMAN,
                        report_id="report:" + ("c" * 64),
                        updated_at=NOW,
                    ),
                    title="Protocol risk review",
                    query=query,
                ),
                SimpleNamespace(query=query.model_copy(update={"subject_ids": ()})),
            ]

        def list_subject_report_authority(
            self,
            *,
            context: ArtifactCommandContext,
            subject_id: str,
            limit: int,
        ) -> list[object]:
            assert context == _context()
            assert subject_id == subject.subject_id
            assert limit == 200
            return [report_authority]

    alert_id = "alert:" + ("d" * 64)

    service.alerts[alert_id] = SimpleNamespace(
        context=_context(),
        subject_id="instrument:btc-usd",
        alert_id=alert_id,
        rule_id="rule:price_threshold",
        severity=MaterialityOutcome.HIGH,
        status=AlertLifecycle.VALIDATED,
        detected_at=NOW,
        event_time=NOW,
        change_summary="Price crossed the configured threshold.",
        affected_report_ids=("report:" + ("e" * 64),),
    )

    client = TestClient(
        create_app(
            subject_service=service,
            research_service=ResearchStub(),  # type: ignore[arg-type]
            require_ipc_auth=False,
        )
    )
    registered_alert = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/alerts",
        headers=_headers(),
        json={
            "alert_id": alert_id,
            "resolution_confidence": 1.0,
            "evidence_refs": ["observation:" + ("f" * 64)],
            "recorded_at": NOW.isoformat().replace("+00:00", "Z"),
        },
    )
    research = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/research",
        headers=_headers(),
    )
    alerts = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/alerts",
        headers=_headers(),
    )
    claims = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/claims",
        headers=_headers(),
    )
    contradictions = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/contradictions",
        headers=_headers(),
    )
    tokenomics = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/tokenomics",
        headers=_headers(),
    )
    security = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/security",
        headers=_headers(),
    )
    treasury = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/treasury",
        headers=_headers(),
    )

    assert research.status_code == 200
    assert research.json()[0]["workflow_id"] == str(workflow_id)
    assert research.json()[0]["subject_id"] == subject.subject_id
    assert research.json()[0]["step"] == "awaiting_human"
    assert alerts.status_code == 200
    assert registered_alert.status_code == 201
    assert registered_alert.json()["source_subject_id"] == "instrument:btc-usd"
    assert alerts.json()[0]["alert_id"] == alert_id
    assert alerts.json()[0]["subject_id"] == subject.subject_id
    assert alerts.json()[0]["source_subject_id"] == "instrument:btc-usd"
    assert alerts.json()[0]["status"] == "validated"
    assert claims.status_code == 200
    assert claims.json()[0]["assertion_id"] == assertion_id
    assert claims.json()[0]["review_action"] == "approve_with_qualification"
    assert claims.json()[0]["direct_support_citation_ids"] == ["citation:" + ("4" * 64)]
    assert contradictions.status_code == 200
    assert contradictions.json()[0]["assertion_id"] == assertion_id
    assert contradictions.json()[0]["contradictory_chunk_ids"] == [contradictory_chunk_id]
    assert tokenomics.status_code == 200
    assert tokenomics.json()[0]["specialist_type"] == "tokenomics"
    assert tokenomics.json()[0]["missing_evidence"] == ["Current holder distribution."]
    assert tokenomics.json()[0]["review_action"] == "approve_with_qualification"
    assert security.status_code == 200
    assert security.json() == []
    assert treasury.status_code == 200
    assert treasury.json() == []


def test_subject_dossier_registers_and_lists_exact_market_observation() -> None:
    service = SubjectStub()
    subject = _subject()
    service.subjects = [subject]
    imported = import_fixture(context=_context(), fixture_name="market_tick.json", now=NOW)
    assert imported.observation is not None
    observation = imported.observation
    service.observations[observation.header.observation_id] = observation
    client = TestClient(create_app(subject_service=service, require_ipc_auth=False))
    payload = {
        "authority": "market",
        "observation_id": observation.header.observation_id,
        "source_subject_id": "instrument:btc-usd",
        "resolution_confidence": 1.0,
        "evidence_refs": [observation.header.observation_id],
        "recorded_at": NOW.isoformat().replace("+00:00", "Z"),
    }

    created = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/observations",
        headers=_headers(),
        json=payload,
    )
    market = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/market",
        headers=_headers(),
    )
    chain = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/chain",
        headers=_headers(),
    )

    assert created.status_code == 201
    assert created.json()["authority"] == "market"
    assert created.json()["source_subject_id"] == "instrument:btc-usd"
    assert market.status_code == 200
    assert market.json()[0]["subject_id"] == subject.subject_id
    assert market.json()[0]["venue_symbol"] == "BTC-USD"
    assert market.json()[0]["last"] == "64000.50"
    assert chain.status_code == 200
    assert chain.json() == []

    imported_chain = import_fixture(context=_context(), fixture_name="bitcoin_block.json", now=NOW)
    assert imported_chain.observation is not None
    chain_observation = imported_chain.observation
    service.observations[chain_observation.header.observation_id] = chain_observation
    created_chain = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/observations",
        headers=_headers(),
        json={
            "authority": "chain",
            "observation_id": chain_observation.header.observation_id,
            "source_subject_id": "asset:btc",
            "resolution_confidence": 1.0,
            "evidence_refs": [chain_observation.header.observation_id],
            "recorded_at": NOW.isoformat().replace("+00:00", "Z"),
        },
    )
    listed_chain = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/chain",
        headers=_headers(),
    )
    assert created_chain.status_code == 201
    assert listed_chain.status_code == 200
    assert listed_chain.json()[0]["network"] == "regtest"
    assert listed_chain.json()[0]["height"] == 100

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
    governance_observation = governance_import.observation
    development_observation = development_import.observation
    service.observations[governance_observation.header.observation_id] = governance_observation
    service.observations[development_observation.header.observation_id] = development_observation
    created_governance = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/observations",
        headers=_headers(),
        json={
            "authority": "governance",
            "observation_id": governance_observation.header.observation_id,
            "source_subject_id": "protocol:uniswap",
            "resolution_confidence": 1.0,
            "evidence_refs": [governance_observation.header.observation_id],
            "recorded_at": NOW.isoformat().replace("+00:00", "Z"),
        },
    )
    created_development = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/observations",
        headers=_headers(),
        json={
            "authority": "development",
            "observation_id": development_observation.header.observation_id,
            "source_subject_id": "repo:rsi/atlas",
            "resolution_confidence": 1.0,
            "evidence_refs": [development_observation.header.observation_id],
            "recorded_at": NOW.isoformat().replace("+00:00", "Z"),
        },
    )
    listed_governance = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/governance",
        headers=_headers(),
    )
    listed_development = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/development",
        headers=_headers(),
    )
    assert created_governance.status_code == 201
    assert listed_governance.status_code == 200
    assert listed_governance.json()[0]["proposal_id"] == "prop-42"
    assert listed_governance.json()[0]["status"] == "executed"
    assert created_development.status_code == 201
    assert listed_development.status_code == 200
    assert listed_development.json()[0]["repository"] == "rsi/atlas"
    assert listed_development.json()[0]["event_type"] == "release"

    mismatch = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/observations",
        headers=_headers(),
        json={**payload, "authority": "chain"},
    )
    assert mismatch.status_code == 422
    coercion = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/observations",
        headers=_headers(),
        json={**payload, "resolution_confidence": "1.0"},
    )
    assert coercion.status_code == 422


def test_subject_dossier_authority_requires_registered_subject_and_sanitizes_failure() -> None:
    class FailingResearch:
        def list_workflows(self, **_kwargs: object) -> list[object]:
            raise RuntimeError("private database path")

        def list_subject_report_authority(self, **_kwargs: object) -> list[object]:
            raise RuntimeError("private report authority path")

    service = SubjectStub()
    subject = _subject()
    service.subjects = [subject]
    client = TestClient(
        create_app(
            subject_service=service,
            research_service=FailingResearch(),  # type: ignore[arg-type]
            require_ipc_auth=False,
        )
    )
    missing = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/subject:{'f' * 32}/research",
        headers=_headers(),
    )
    failed = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/research",
        headers=_headers(),
    )
    missing_claims = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/subject:{'f' * 32}/claims",
        headers=_headers(),
    )
    failed_claims = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/claims",
        headers=_headers(),
    )
    failed_contradictions = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/contradictions",
        headers=_headers(),
    )
    missing_tokenomics = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/subject:{'f' * 32}/tokenomics",
        headers=_headers(),
    )
    failed_tokenomics = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/tokenomics",
        headers=_headers(),
    )
    failed_security = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/security",
        headers=_headers(),
    )
    failed_treasury = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/treasury",
        headers=_headers(),
    )

    assert missing.status_code == 404
    assert missing.json() == {"detail": "Subject was not found."}
    assert failed.status_code == 503
    assert failed.json() == {"detail": "Subject research authority is temporarily unavailable."}
    assert missing_claims.status_code == 404
    assert missing_claims.json() == {"detail": "Subject was not found."}
    assert failed_claims.status_code == 503
    assert failed_claims.json() == {
        "detail": "Subject claims authority is temporarily unavailable."
    }
    assert failed_contradictions.status_code == 503
    assert failed_contradictions.json() == {
        "detail": "Subject contradiction authority is temporarily unavailable."
    }
    assert missing_tokenomics.status_code == 404
    assert missing_tokenomics.json() == {"detail": "Subject was not found."}
    assert failed_tokenomics.status_code == 503
    assert failed_tokenomics.json() == {
        "detail": "Subject tokenomics authority is temporarily unavailable."
    }
    assert failed_security.status_code == 503
    assert failed_security.json() == {
        "detail": "Subject security authority is temporarily unavailable."
    }
    assert failed_treasury.status_code == 503
    assert failed_treasury.json() == {
        "detail": "Subject treasury authority is temporarily unavailable."
    }

    class FailingObservations(SubjectStub):
        def list_bound_observations(self, **_kwargs: object) -> list[object]:
            raise RuntimeError("private observation storage path")

    observation_service = FailingObservations()
    observation_service.subjects = [subject]
    observation_client = TestClient(
        create_app(subject_service=observation_service, require_ipc_auth=False)
    )
    missing_governance = observation_client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/subject:{'f' * 32}/governance",
        headers=_headers(),
    )
    failed_governance = observation_client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/governance",
        headers=_headers(),
    )
    failed_development = observation_client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/{subject.subject_id}/development",
        headers=_headers(),
    )

    assert missing_governance.status_code == 404
    assert missing_governance.json() == {"detail": "Subject was not found."}
    assert failed_governance.status_code == 503
    assert failed_governance.json() == {
        "detail": "Subject governance authority is temporarily unavailable."
    }
    assert failed_development.status_code == 503
    assert failed_development.json() == {
        "detail": "Subject development authority is temporarily unavailable."
    }


def test_workflow_start_rejects_unregistered_canonical_subject_scope() -> None:
    class NeverStarts:
        def start_workflow(self, **_kwargs: object) -> dict[str, object]:
            raise AssertionError("workflow must not start without subject authority")

    query = ResearchQuery(
        context=_context(),
        query_id=UUID("40000000-0000-4000-8000-000000000003"),
        text="Review missing subject authority",
        subject_ids=("subject:" + ("f" * 32),),
        document_version_ids=("canonical:" + ("a" * 64),),
        chunk_set_ids=("chunkset:" + ("b" * 64),),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    client = TestClient(
        create_app(
            subject_service=SubjectStub(),
            research_service=NeverStarts(),  # type: ignore[arg-type]
            require_ipc_auth=False,
        )
    )

    response = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/research/workflows:start",
        headers=_headers(),
        json={"query": query.model_dump(mode="json"), "title": "Missing authority"},
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "Canonical subject authority is missing."}


def test_subject_conflicts_and_integrity_failures_are_sanitized() -> None:
    class FailingSubjects(SubjectStub):
        def save_subject(self, *, subject: SubjectRecord) -> SubjectRecord:
            raise SubjectConflictError("private identity value")

        def save_relationship(self, *, relationship: SubjectRelationship) -> SubjectRelationship:
            raise SubjectRelationshipEndpointError("private endpoint value")

    client = TestClient(create_app(subject_service=FailingSubjects(), require_ipc_auth=False))
    conflict = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects",
        headers=_headers(),
        json=_registration_payload(),
    )
    integrity = client.post(
        f"/v1/workspaces/{WORKSPACE_ID}/subject-relationships",
        headers=_headers(),
        json={
            "source_subject_id": "subject:" + ("1" * 32),
            "target_subject_id": "subject:" + ("2" * 32),
            "relationship_type": "governed_by",
            "valid_from": NOW.isoformat().replace("+00:00", "Z"),
            "valid_to": None,
            "resolution_confidence": 0.9,
            "evidence_refs": ["observation:" + ("c" * 64)],
            "recorded_at": NOW.isoformat().replace("+00:00", "Z"),
        },
    )

    assert conflict.status_code == 409
    assert conflict.json() == {"detail": "Subject identity conflicts with stored authority."}
    assert integrity.status_code == 422
    assert integrity.json() == {"detail": "Subject relationship endpoints are invalid."}


@pytest.mark.parametrize(
    ("change", "expected_location"),
    [
        ({"resolution_confidence": "1.0"}, "body"),
        ({"subject_uuid": "20000000000040008000000000000001"}, "body"),
        ({"unexpected": True}, "unexpected"),
    ],
)
def test_subject_registration_rejects_coercion_and_unknown_fields(
    change: dict[str, object], expected_location: str
) -> None:
    payload = _registration_payload()
    payload.update(change)
    response = TestClient(create_app(subject_service=SubjectStub(), require_ipc_auth=False)).post(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects",
        headers=_headers(),
        json=payload,
    )

    assert response.status_code == 422
    assert expected_location in str(response.json()["detail"])


def test_subject_lookup_rejects_invalid_id_and_distinguishes_missing_subject() -> None:
    client = TestClient(create_app(subject_service=SubjectStub(), require_ipc_auth=False))

    invalid = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/not-a-subject",
        headers=_headers(),
    )
    missing = client.get(
        f"/v1/workspaces/{WORKSPACE_ID}/subjects/subject:{'f' * 32}",
        headers=_headers(),
    )

    assert invalid.status_code == 422
    assert invalid.json() == {"detail": "Subject identifier is invalid."}
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Subject was not found."}
