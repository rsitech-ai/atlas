from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb
from rsi_atlas_contracts import (
    AcquisitionMethod,
    AcquisitionRequest,
    AdmissionOutcome,
    ArtifactCommandContext,
    DocumentAdmissionRecord,
    DocumentLifecycle,
    NetworkProfile,
    PDFSafetyProfile,
    ResolutionDecision,
    SafetyCheckState,
    SubjectDocumentRole,
    SubjectType,
    build_subject_record,
)
from rsi_atlas_storage import (
    AcquisitionRepository,
    ArtifactRepository,
    ContentAddressedArtifactStore,
    DatabaseSettings,
    MigrationRunner,
    PostgresDatabase,
    SubjectConflictError,
    SubjectDocumentEndpointError,
    SubjectRepository,
)
from rsi_atlas_storage.document_processing_repository import (
    AttemptEventKind,
    AttemptOperation,
    DocumentProcessingRepository,
    binding_hash,
)


@pytest.fixture(scope="session")
def postgres_database() -> Iterator[PostgresDatabase]:
    database = PostgresDatabase(
        DatabaseSettings.from_conninfo(os.environ["RSI_ATLAS_TEST_DATABASE_URL"])
    )
    MigrationRunner(database, Path("migrations")).apply_all()
    yield database


def _context() -> ArtifactCommandContext:
    return ArtifactCommandContext(
        tenant_id=uuid4(),
        workspace_id=uuid4(),
        actor_id=uuid4(),
        trace_id=uuid4(),
    )


def _admit(database: PostgresDatabase, tmp_path: Path, context: ArtifactCommandContext):
    store = ContentAddressedArtifactStore(tmp_path / "artifacts")
    descriptor = store.put_bytes(
        b"%PDF-1.7\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n",
        media_type="application/pdf",
        context=context,
    )
    ArtifactRepository(database, store).register(context=context, descriptor=descriptor)
    acquisition_id = uuid4()
    record = DocumentAdmissionRecord(
        context=context,
        request=AcquisitionRequest(
            acquisition_id=acquisition_id,
            method=AcquisitionMethod.MANUAL_CLI,
            original_filename="evidence.pdf",
            source_locator=f"manual-import:{acquisition_id}",
            declared_media_type="application/pdf",
            collector_version="atlas-cli-0.1.0",
            network_profile=NetworkProfile.OFFLINE,
        ),
        artifact=descriptor,
        profile=PDFSafetyProfile(
            artifact_id=descriptor.artifact_id,
            digest=descriptor.digest,
            size_bytes=descriptor.size_bytes,
            header_version="1.7",
            eof_marker_present=True,
            page_marker_count=1,
            mime_signature_consistency=SafetyCheckState.PASS,
            size_limit=SafetyCheckState.PASS,
            page_count_limit=SafetyCheckState.UNKNOWN,
            encryption_password_state=SafetyCheckState.UNKNOWN,
            malformed_structure=SafetyCheckState.UNKNOWN,
            embedded_files=SafetyCheckState.UNKNOWN,
            active_actions=SafetyCheckState.UNKNOWN,
            suspicious_references=SafetyCheckState.UNKNOWN,
            decompression_ratio=SafetyCheckState.UNKNOWN,
            source_policy=SafetyCheckState.PASS,
            available_disk=SafetyCheckState.PASS,
            inspected_at=datetime(2026, 7, 19, 10, 0, tzinfo=UTC),
        ),
        lifecycle=DocumentLifecycle.AWAITING_REVIEW,
        outcome=AdmissionOutcome.QUARANTINE_FOR_REVIEW,
        reason_codes=("required_check_unknown",),
        recorded_at=datetime(2026, 7, 19, 10, 1, tzinfo=UTC),
    )
    AcquisitionRepository(database).record(record)
    return descriptor, acquisition_id


def test_binding_hash_is_stable() -> None:
    acquisition_id = uuid4()
    first = binding_hash(
        acquisition_id=acquisition_id,
        artifact_id="artifact:abc",
        operation=AttemptOperation.PREFLIGHT,
        configuration_hash="a" * 64,
    )
    second = binding_hash(
        acquisition_id=acquisition_id,
        artifact_id="artifact:abc",
        operation=AttemptOperation.PREFLIGHT,
        configuration_hash="a" * 64,
    )
    assert first == second


def test_start_finish_and_reconcile_attempt_journal(
    postgres_database: PostgresDatabase, tmp_path: Path
) -> None:
    context = _context()
    descriptor, acquisition_id = _admit(postgres_database, tmp_path, context)
    repo = DocumentProcessingRepository(postgres_database)
    attempt = repo.start_attempt(
        context=context,
        acquisition_id=acquisition_id,
        artifact_id=str(descriptor.artifact_id),
        operation=AttemptOperation.PREFLIGHT,
        configuration_hash="b" * 64,
    )
    assert (
        repo.start_attempt(
            context=context,
            acquisition_id=acquisition_id,
            artifact_id=str(descriptor.artifact_id),
            operation=AttemptOperation.PREFLIGHT,
            configuration_hash="b" * 64,
            attempt_id=attempt.attempt_id,
            now=attempt.created_at,
        )
        == attempt
    )

    repo.finish_attempt(
        context=context,
        attempt_id=attempt.attempt_id,
        event_kind=AttemptEventKind.SUCCEEDED,
        payload={"status": "ok"},
    )
    repo.finish_attempt(
        context=context,
        attempt_id=attempt.attempt_id,
        event_kind=AttemptEventKind.SUCCEEDED,
        payload={"status": "ok"},
    )

    abandoned_context = _context()
    abandoned_root = tmp_path / "abandoned"
    abandoned_root.mkdir()
    abandoned_descriptor, abandoned_acquisition = _admit(
        postgres_database, abandoned_root, abandoned_context
    )
    abandoned = repo.start_attempt(
        context=abandoned_context,
        acquisition_id=abandoned_acquisition,
        artifact_id=str(abandoned_descriptor.artifact_id),
        operation=AttemptOperation.PREFLIGHT,
        configuration_hash="c" * 64,
        now=datetime.now(UTC) - timedelta(hours=2),
    )
    closed = repo.reconcile_abandoned(
        context=abandoned_context,
        older_than=datetime.now(UTC) - timedelta(hours=1),
    )
    assert closed == 1
    assert abandoned.attempt_id is not None


def test_list_active_research_evidence_ignores_nonactive_index_versions(
    postgres_database: PostgresDatabase, tmp_path: Path
) -> None:
    context = _context()
    descriptor, acquisition_id = _admit(postgres_database, tmp_path, context)
    repository = DocumentProcessingRepository(postgres_database)
    parse_attempt = repository.start_attempt(
        context=context,
        acquisition_id=acquisition_id,
        artifact_id=str(descriptor.artifact_id),
        operation=AttemptOperation.PARSE,
        configuration_hash="1" * 64,
    )
    document_version_id = "canonical:" + ("2" * 64)
    chunk_set_id = "chunkset:" + ("3" * 64)
    active_index_id = uuid4()
    staged_index_id = uuid4()
    superseded_index_id = uuid4()
    publication_id = "publication:" + ("4" * 64)
    recorded_at = datetime(2026, 7, 28, 8, 30, tzinfo=UTC)
    canonical_recorded_at = recorded_at - timedelta(days=1)

    with postgres_database.connect() as connection:
        connection.execute(
            """
            INSERT INTO atlas_ingestion.canonical_document_versions (
                tenant_id, workspace_id, document_version_id, manifest_id,
                acquisition_id, parse_attempt_id, artifact_id, canonical_artifact_id,
                canonical_content_hash, parser_configuration_hash,
                manifest, qualification, recorded_at
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            """,
            (
                context.tenant_id,
                context.workspace_id,
                document_version_id,
                uuid4(),
                acquisition_id,
                parse_attempt.attempt_id,
                str(descriptor.artifact_id),
                str(descriptor.artifact_id),
                "5" * 64,
                "1" * 64,
                Jsonb({"document_version_id": document_version_id}),
                Jsonb({"status": "qualified"}),
                canonical_recorded_at,
            ),
        )
        connection.execute(
            """
            INSERT INTO atlas_ingestion.chunk_set_versions (
                tenant_id, workspace_id, chunk_set_id, manifest_id,
                acquisition_id, document_version_id, strategy_id,
                configuration_hash, chunk_set_content_hash, chunk_set_artifact_id,
                manifest, recorded_at
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            """,
            (
                context.tenant_id,
                context.workspace_id,
                chunk_set_id,
                uuid4(),
                acquisition_id,
                document_version_id,
                "parent_child",
                "6" * 64,
                "7" * 64,
                str(descriptor.artifact_id),
                Jsonb({"chunk_set": {"chunks": [{"ordinal": index} for index in range(8)]}}),
                recorded_at,
            ),
        )
        for index, (index_version_id, status) in enumerate(
            (
                (active_index_id, "active"),
                (staged_index_id, "staging"),
                (superseded_index_id, "superseded"),
            )
        ):
            suffix = ("8", "9", "a")[index]
            connection.execute(
                """
                INSERT INTO atlas_ingestion.retrieval_index_versions (
                    tenant_id, workspace_id, index_version_id, acquisition_id,
                    document_version_id, chunk_set_id, chunk_set_content_hash,
                    embedding_model_id, embedding_configuration_hash, status,
                    dense_cardinality, lexical_cardinality, exact_identifier_cardinality,
                    dense_content_hash, lexical_content_hash, exact_content_hash,
                    dense_index_artifact_id, lexical_index_artifact_id, recorded_at
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s
                )
                """,
                (
                    context.tenant_id,
                    context.workspace_id,
                    index_version_id,
                    acquisition_id,
                    document_version_id,
                    chunk_set_id,
                    "7" * 64,
                    "deterministic-test",
                    suffix * 64,
                    status,
                    8,
                    8,
                    0,
                    suffix * 64,
                    ("b", "c", "d")[index] * 64,
                    ("e", "f", "0")[index] * 64,
                    str(descriptor.artifact_id),
                    str(descriptor.artifact_id),
                    recorded_at,
                ),
            )
        connection.execute(
            """
            INSERT INTO atlas_ingestion.document_retrieval_active (
                tenant_id, workspace_id, document_version_id, chunk_set_id,
                index_version_id, publication_id, activated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                context.tenant_id,
                context.workspace_id,
                document_version_id,
                chunk_set_id,
                active_index_id,
                publication_id,
                recorded_at,
            ),
        )
        connection.commit()

    rows = repository.list_active_research_evidence(context=context)

    assert [(row["document_version_id"], row["chunk_set_id"]) for row in rows] == [
        (document_version_id, chunk_set_id)
    ]
    assert rows[0]["index_version_id"] == active_index_id
    assert rows[0]["index_status"] == "active"
    assert rows[0]["chunk_count"] == 8
    assert rows[0]["source_filename"] == "evidence.pdf"
    assert rows[0]["published_at"] == recorded_at
    assert "manifest" not in rows[0]

    subjects = SubjectRepository(postgres_database)
    subject = build_subject_record(
        context=context,
        subject_uuid=uuid4(),
        subject_type=SubjectType.PROTOCOL,
        canonical_name="Uniswap",
        aliases=(),
        external_identifiers=(),
        chain_identifiers=(),
        valid_from=recorded_at,
        resolution_decision=ResolutionDecision.ANALYST_CONFIRMED,
        resolution_confidence=1.0,
        resolution_evidence_refs=("sha256:" + ("1" * 64),),
        recorded_at=recorded_at,
    )
    subjects.save_subject(subject=subject)
    binding = subjects.register_active_document(
        context=context,
        subject_id=subject.subject_id,
        document_version_id=document_version_id,
        chunk_set_id=chunk_set_id,
        role=SubjectDocumentRole.PRIMARY,
        resolution_confidence=1.0,
        evidence_refs=("sha256:" + ("2" * 64),),
        recorded_at=recorded_at,
    )

    assert (
        subjects.register_active_document(
            context=context,
            subject_id=subject.subject_id,
            document_version_id=document_version_id,
            chunk_set_id=chunk_set_id,
            role=SubjectDocumentRole.PRIMARY,
            resolution_confidence=1.0,
            evidence_refs=("sha256:" + ("2" * 64),),
            recorded_at=recorded_at,
        )
        == binding
    )
    assert binding.title == "evidence"
    assert binding.chunk_count == 8
    assert subjects.list_active_documents(context=context, subject_id=subject.subject_id) == [
        binding
    ]

    with pytest.raises(SubjectConflictError, match="binding"):
        subjects.register_active_document(
            context=context,
            subject_id=subject.subject_id,
            document_version_id=document_version_id,
            chunk_set_id=chunk_set_id,
            role=SubjectDocumentRole.SUPPORTING,
            resolution_confidence=0.9,
            evidence_refs=("sha256:" + ("3" * 64),),
            recorded_at=recorded_at + timedelta(seconds=1),
        )
    with pytest.raises(SubjectDocumentEndpointError, match="active"):
        subjects.register_active_document(
            context=context,
            subject_id=subject.subject_id,
            document_version_id="canonical:" + ("f" * 64),
            chunk_set_id=chunk_set_id,
            role=SubjectDocumentRole.PRIMARY,
            resolution_confidence=1.0,
            evidence_refs=("sha256:" + ("4" * 64),),
            recorded_at=recorded_at,
        )
