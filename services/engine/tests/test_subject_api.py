from datetime import UTC, datetime
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from rsi_atlas_contracts import (
    ArtifactCommandContext,
    ResolutionDecision,
    SubjectDocumentBinding,
    SubjectDocumentRole,
    SubjectRecord,
    SubjectRelationship,
    SubjectRelationshipType,
    SubjectType,
    build_subject_document_binding,
    build_subject_record,
    build_subject_relationship,
)
from rsi_atlas_engine.api import create_app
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
