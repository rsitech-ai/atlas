import importlib.util
import os
import select
import shutil
import stat
import struct
import subprocess
import tempfile
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.types.json import Jsonb
from rsi_atlas_contracts import (
    ArtifactCommandContext,
    ArtifactIntegrityError,
    CalculationInput,
    CalculationOperation,
    ChainIdentifier,
    CitationBinding,
    CitationRole,
    CitationSourceMaterial,
    ComponentRank,
    CoverageCell,
    CoverageStatus,
    DataCutoffManifest,
    EvidencePacket,
    ExternalIdentifier,
    FusedEvidenceItem,
    QueryFamily,
    ReportDraft,
    ReportNumberBinding,
    ReportNumberSource,
    ReportRepairFailureKind,
    ResearchAssertion,
    ResearchQuery,
    ResolutionDecision,
    RetrievalAbstention,
    RetrievalDataPlane,
    RetrievalExecutionSnapshot,
    RetrievalOutcome,
    RetrievalPlan,
    RetrievalReplayRecord,
    RetrievalStep,
    ReviewAction,
    ReviewDecision,
    SubjectRecord,
    SubjectRelationshipType,
    SubjectType,
    build_subject_record,
    build_subject_relationship,
    calculation_input_id,
    citation_binding_id,
    citation_source_material_id,
    data_cutoff_manifest_hash,
    evidence_packet_id,
    report_draft_id,
    report_number_binding_id,
    research_assertion_id,
    research_query_hash,
    retrieval_plan_hash,
    retrieval_run_id,
    retrieval_snapshot_hash,
)
from rsi_atlas_research import (
    CitationDependencyValidator,
    DeterministicCalculator,
    PostgresWorkflowStore,
    ReportGate,
    ReportLineageValidator,
    ReportNumericalValidator,
    WorkflowAttempt,
    WorkflowCheckpoint,
    WorkflowStep,
    assess_report_repair_candidate,
    bind_exact_assertion_sentences,
    create_report_repair_retrieval_expansion,
    create_report_repair_task,
    record_report_repair_revalidation,
)
from rsi_atlas_storage import (
    ArtifactRepository,
    ContentAddressedArtifactStore,
    DatabaseSettings,
    MigrationIntegrityError,
    MigrationRunner,
    PostgresDatabase,
    SubjectConflictError,
    SubjectRelationshipEndpointError,
    SubjectRepository,
    WorkflowRepository,
)
from rsi_atlas_storage.retrieval_research_repository import (
    CitationValidationConflictError,
    CitationValidationIntegrityError,
    LineageValidationConflictError,
    LineageValidationIntegrityError,
    NumericalValidationConflictError,
    NumericalValidationIntegrityError,
    ReportDraftConflictError,
    ReportDraftIntegrityError,
    ReportRepairConflictError,
    ReportRepairIntegrityError,
    RetrievalResearchRepository,
    RetrievalRunConflictError,
    RetrievalRunIntegrityError,
    ReviewDecisionConflictError,
)

SECURE_PATH_SPEC = importlib.util.spec_from_file_location(
    "rsi_atlas_secure_path", "infra/local/secure_path.py"
)
assert SECURE_PATH_SPEC is not None and SECURE_PATH_SPEC.loader is not None
secure_path = importlib.util.module_from_spec(SECURE_PATH_SPEC)
SECURE_PATH_SPEC.loader.exec_module(secure_path)


class FakeBootstrapSocket:
    def __init__(self, payload: bytes = b"", *, timeout_on_recv: bool = False) -> None:
        self.payload = bytearray(payload)
        self.timeout_on_recv = timeout_on_recv
        self.recv_sizes: list[int] = []
        self.sent: list[bytes] = []

    def recv(self, size: int) -> bytes:
        self.recv_sizes.append(size)
        if self.timeout_on_recv:
            raise TimeoutError("injected timeout")
        result = bytes(self.payload[:size])
        del self.payload[:size]
        return result

    def sendall(self, payload: bytes) -> None:
        self.sent.append(payload)

    def settimeout(self, timeout: float) -> None:
        assert timeout > 0


def _backend_message(message_type: bytes, payload: bytes) -> bytes:
    return message_type + struct.pack("!I", len(payload) + 4) + payload


def _row_description(field_count: int) -> bytes:
    fields = b"".join(
        f"column_{index}".encode() + b"\0" + (b"\0" * 18) for index in range(field_count)
    )
    return struct.pack("!H", field_count) + fields


def _data_row(values: list[bytes]) -> bytes:
    return struct.pack("!H", len(values)) + b"".join(
        struct.pack("!i", len(value)) + value for value in values
    )


@pytest.fixture(scope="session")
def postgres_database() -> Iterator[PostgresDatabase]:
    conninfo = os.environ["RSI_ATLAS_TEST_DATABASE_URL"]
    database = PostgresDatabase(DatabaseSettings.from_conninfo(conninfo))
    MigrationRunner(database, Path("migrations")).apply_all()
    yield database


def _context(
    *, tenant_id: UUID | None = None, workspace_id: UUID | None = None
) -> ArtifactCommandContext:
    return ArtifactCommandContext(
        tenant_id=tenant_id or uuid4(),
        workspace_id=workspace_id or uuid4(),
        actor_id=uuid4(),
        trace_id=uuid4(),
    )


def _subject_record(
    *,
    context: ArtifactCommandContext,
    subject_uuid: UUID,
    canonical_name: str,
    aliases: tuple[str, ...] = (),
    recorded_at: datetime | None = None,
) -> SubjectRecord:
    timestamp = recorded_at or datetime(2026, 8, 3, 18, 0, tzinfo=UTC)
    return build_subject_record(
        context=context,
        subject_uuid=subject_uuid,
        subject_type=SubjectType.PROTOCOL,
        canonical_name=canonical_name,
        aliases=aliases,
        external_identifiers=(
            ExternalIdentifier(
                namespace="coingecko", value=canonical_name.casefold().replace(" ", "-")
            ),
        ),
        chain_identifiers=(),
        valid_from=timestamp,
        resolution_decision=ResolutionDecision.ANALYST_CONFIRMED,
        resolution_confidence=1.0,
        resolution_evidence_refs=("sha256:" + (subject_uuid.hex * 2),),
        recorded_at=timestamp,
    )


def test_subject_registry_is_append_only_scoped_and_revision_aware(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    repository = SubjectRepository(postgres_database)
    subject_uuid = UUID("55555555-5555-4555-8555-555555555555")
    first = _subject_record(
        context=context,
        subject_uuid=subject_uuid,
        canonical_name="Uniswap",
        aliases=("UNI Protocol",),
    )
    revised = build_subject_record(
        context=context,
        subject_uuid=subject_uuid,
        subject_type=SubjectType.PROTOCOL,
        canonical_name="Uniswap Protocol",
        aliases=("Uniswap", "UNI Protocol"),
        external_identifiers=(ExternalIdentifier(namespace="coingecko", value="uniswap"),),
        chain_identifiers=(
            ChainIdentifier(
                family="evm",
                network="ethereum-mainnet",
                identifier="0x1111111111111111111111111111111111111111",
            ),
        ),
        valid_from=first.valid_from,
        resolution_decision=ResolutionDecision.ANALYST_CONFIRMED,
        resolution_confidence=1.0,
        resolution_evidence_refs=("sha256:" + ("a" * 64),),
        recorded_at=first.recorded_at + timedelta(seconds=1),
    )

    assert repository.save_subject(subject=first) == first
    assert repository.save_subject(subject=first) == first
    assert repository.save_subject(subject=revised) == revised
    assert repository.get_subject(context=context, subject_id=first.subject_id) == revised
    assert repository.list_subjects(context=context) == [revised]
    assert (
        repository.get_subject(
            context=context.model_copy(update={"workspace_id": uuid4()}),
            subject_id=first.subject_id,
        )
        is None
    )
    assert (
        postgres_database.fetch_value(
            """
        SELECT count(*) FROM atlas_domain.subject_records
        WHERE tenant_id = %s AND workspace_id = %s AND subject_id = %s
        """,
            (context.tenant_id, context.workspace_id, first.subject_id),
        )
        == 2
    )


def test_subject_registry_rejects_identity_collisions_and_type_rebinding(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    repository = SubjectRepository(postgres_database)
    first = _subject_record(
        context=context,
        subject_uuid=UUID("66666666-6666-4666-8666-666666666666"),
        canonical_name="Aave",
        aliases=("AAVE Protocol",),
    )
    colliding = _subject_record(
        context=context,
        subject_uuid=UUID("77777777-7777-4777-8777-777777777777"),
        canonical_name="aave protocol",
    )
    repository.save_subject(subject=first)

    with pytest.raises(SubjectConflictError, match="identity"):
        repository.save_subject(subject=colliding)

    rebound = build_subject_record(
        context=context,
        subject_uuid=UUID("66666666-6666-4666-8666-666666666666"),
        subject_type=SubjectType.ORGANIZATION,
        canonical_name="Aave Labs",
        aliases=(),
        external_identifiers=(),
        chain_identifiers=(),
        valid_from=first.valid_from,
        resolution_decision=ResolutionDecision.ANALYST_CONFIRMED,
        resolution_confidence=1.0,
        resolution_evidence_refs=("sha256:" + ("b" * 64),),
        recorded_at=first.recorded_at + timedelta(seconds=1),
    )
    with pytest.raises(SubjectConflictError, match="type"):
        repository.save_subject(subject=rebound)

    with (
        postgres_database.connect() as connection,
        pytest.raises(psycopg.errors.ForeignKeyViolation),
    ):
        connection.execute(
            """
            INSERT INTO atlas_domain.subject_records (
                tenant_id, workspace_id, record_hash, subject_id, subject_type,
                canonical_name, resolution_decision, valid_from, valid_to,
                recorded_by_actor_id, registration_trace_id, recorded_at, payload
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                context.tenant_id,
                context.workspace_id,
                rebound.record_hash,
                rebound.subject_id,
                rebound.subject_type.value,
                rebound.canonical_name,
                rebound.resolution_decision.value,
                rebound.valid_from,
                rebound.valid_to,
                context.actor_id,
                context.trace_id,
                rebound.recorded_at,
                Jsonb(rebound.model_dump(mode="json")),
            ),
        )


def test_subject_relationship_requires_scoped_endpoints_and_is_replayable(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    repository = SubjectRepository(postgres_database)
    source = _subject_record(
        context=context,
        subject_uuid=UUID("88888888-8888-4888-8888-888888888888"),
        canonical_name="Maker",
    )
    target = _subject_record(
        context=context,
        subject_uuid=UUID("99999999-9999-4999-8999-999999999999"),
        canonical_name="Maker Governance",
    )
    repository.save_subject(subject=source)
    repository.save_subject(subject=target)
    relationship = build_subject_relationship(
        context=context,
        source_subject_id=source.subject_id,
        target_subject_id=target.subject_id,
        relationship_type=SubjectRelationshipType.GOVERNED_BY,
        valid_from=source.valid_from,
        resolution_confidence=0.9,
        evidence_refs=("observation:" + ("c" * 64),),
        recorded_at=source.recorded_at,
    )

    assert repository.save_relationship(relationship=relationship) == relationship
    assert repository.save_relationship(relationship=relationship) == relationship
    assert repository.list_relationships(context=context, subject_id=source.subject_id) == [
        relationship
    ]

    missing = build_subject_relationship(
        context=context,
        source_subject_id=source.subject_id,
        target_subject_id="subject:" + ("f" * 32),
        relationship_type=SubjectRelationshipType.OPERATES_ON,
        valid_from=source.valid_from,
        resolution_confidence=0.8,
        evidence_refs=("observation:" + ("d" * 64),),
        recorded_at=source.recorded_at,
    )
    with pytest.raises(SubjectRelationshipEndpointError, match="endpoint"):
        repository.save_relationship(relationship=missing)


def test_subject_registry_tables_reject_update_delete_and_truncate(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    subject = _subject_record(
        context=context,
        subject_uuid=UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
        canonical_name="Compound",
    )
    SubjectRepository(postgres_database).save_subject(subject=subject)

    statements = (
        (
            "UPDATE atlas_domain.subject_records SET canonical_name = 'tampered' "
            "WHERE tenant_id = %s AND workspace_id = %s AND record_hash = %s",
            (context.tenant_id, context.workspace_id, subject.record_hash),
        ),
        (
            "DELETE FROM atlas_domain.subject_entities "
            "WHERE tenant_id = %s AND workspace_id = %s AND subject_id = %s",
            (context.tenant_id, context.workspace_id, subject.subject_id),
        ),
        ("TRUNCATE atlas_domain.subject_identity_keys", ()),
    )
    for statement, parameters in statements:
        with (
            postgres_database.connect() as connection,
            pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState, match="append-only"),
        ):
            connection.execute(statement, parameters)


def test_migrations_enable_vector_and_are_idempotent(
    postgres_database: PostgresDatabase,
) -> None:
    runner = MigrationRunner(postgres_database, Path("migrations"))

    runner.apply_all()
    runner.apply_all()
    runner.verify_all_applied()

    assert postgres_database.fetch_value(
        "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
    )
    assert postgres_database.fetch_value(
        "SELECT array_agg(version ORDER BY version) FROM atlas_meta.schema_migrations"
    ) == list(runner.expected_versions())


def test_fresh_database_migrations_serialize_concurrent_runners(
    postgres_database: PostgresDatabase,
) -> None:
    database_name = f"atlas_concurrency_{uuid4().hex}"
    with postgres_database.connect(autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database_name)))
    settings = DatabaseSettings.from_conninfo(
        f"host={postgres_database.settings.socket_directory} "
        f"user={postgres_database.settings.user} dbname={database_name}"
    )
    fresh_database = PostgresDatabase(settings)

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(MigrationRunner(fresh_database, Path("migrations")).apply_all)
                for _ in range(2)
            ]
            for future in futures:
                future.result()
        assert fresh_database.fetch_value(
            "SELECT array_agg(version ORDER BY version) FROM atlas_meta.schema_migrations"
        ) == list(MigrationRunner(fresh_database, Path("migrations")).expected_versions())
    finally:
        with postgres_database.connect(autocommit=True) as connection:
            connection.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database_name))
            )


def test_migration_bytes_are_hash_locked(
    postgres_database: PostgresDatabase, tmp_path: Path
) -> None:
    migration_directory = tmp_path / "migrations"
    shutil.copytree("migrations", migration_directory)
    migration_path = migration_directory / "0001_foundation.sql"
    migration_path.write_text(migration_path.read_text() + "\n-- modified\n")

    with pytest.raises(MigrationIntegrityError, match="checksum"):
        MigrationRunner(postgres_database, migration_directory).apply_all()

    with pytest.raises(MigrationIntegrityError, match="checksum"):
        MigrationRunner(postgres_database, migration_directory).verify_all_applied()


def test_migration_verification_does_not_create_schema(
    postgres_database: PostgresDatabase,
) -> None:
    database_name = f"atlas_verify_only_{uuid4().hex}"
    with postgres_database.connect(autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database_name)))
    settings = DatabaseSettings.from_conninfo(
        f"host={postgres_database.settings.socket_directory} "
        f"user={postgres_database.settings.user} dbname={database_name}"
    )
    fresh_database = PostgresDatabase(settings)

    try:
        with pytest.raises(MigrationIntegrityError, match="not fully applied"):
            MigrationRunner(fresh_database, Path("migrations")).verify_all_applied()
        assert fresh_database.fetch_value("SELECT to_regnamespace('atlas_meta')") is None
    finally:
        with postgres_database.connect(autocommit=True) as connection:
            connection.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database_name))
            )


def test_artifact_metadata_requires_verified_bytes(
    postgres_database: PostgresDatabase, tmp_path: Path
) -> None:
    context = _context()
    artifact_store = ContentAddressedArtifactStore(tmp_path / "artifacts")
    descriptor = artifact_store.put_bytes(
        b"evidence", media_type="application/pdf", context=context
    )
    artifact_store.payload_path(descriptor.artifact_id).unlink()
    repository = ArtifactRepository(postgres_database, artifact_store)

    with pytest.raises(ArtifactIntegrityError):
        repository.register(context=context, descriptor=descriptor)

    assert repository.find(context=context, artifact_id=descriptor.artifact_id) is None


def test_find_fails_closed_when_registered_bytes_disappear(
    postgres_database: PostgresDatabase, tmp_path: Path
) -> None:
    context = _context()
    artifact_store = ContentAddressedArtifactStore(tmp_path / "artifacts")
    descriptor = artifact_store.put_bytes(
        b"registered evidence", media_type="application/pdf", context=context
    )
    repository = ArtifactRepository(postgres_database, artifact_store)
    repository.register(context=context, descriptor=descriptor)
    artifact_store.payload_path(descriptor.artifact_id).unlink()

    with pytest.raises(ArtifactIntegrityError):
        repository.find(context=context, artifact_id=descriptor.artifact_id)


def test_registration_is_scoped_and_records_actor_and_trace(
    postgres_database: PostgresDatabase, tmp_path: Path
) -> None:
    tenant_id = uuid4()
    workspace_id = uuid4()
    context = _context(tenant_id=tenant_id, workspace_id=workspace_id)
    other_workspace = _context(tenant_id=tenant_id)
    artifact_store = ContentAddressedArtifactStore(tmp_path / "artifacts")
    descriptor = artifact_store.put_bytes(
        b"scoped evidence", media_type="application/pdf", context=context
    )
    repository = ArtifactRepository(postgres_database, artifact_store)

    assert repository.register(context=context, descriptor=descriptor) == descriptor
    assert repository.find(context=context, artifact_id=descriptor.artifact_id) == descriptor
    assert repository.find(context=other_workspace, artifact_id=descriptor.artifact_id) is None
    assert postgres_database.fetch_one(
        """
        SELECT registered_by_actor_id, registration_trace_id
        FROM atlas_core.artifact_references
        WHERE tenant_id = %s AND workspace_id = %s AND artifact_id = %s
        """,
        (tenant_id, workspace_id, str(descriptor.artifact_id)),
    ) == (context.actor_id, context.trace_id)


def test_workspace_cannot_be_rebound_to_another_tenant(
    postgres_database: PostgresDatabase, tmp_path: Path
) -> None:
    workspace_id = uuid4()
    first = _context(workspace_id=workspace_id)
    second = _context(workspace_id=workspace_id)
    artifact_store = ContentAddressedArtifactStore(tmp_path / "artifacts")
    descriptor = artifact_store.put_bytes(
        b"tenant boundary", media_type="application/pdf", context=first
    )
    repository = ArtifactRepository(postgres_database, artifact_store)
    repository.register(context=first, descriptor=descriptor)

    with pytest.raises(PermissionError, match="workspace"):
        repository.register(context=second, descriptor=descriptor)

    assert repository.find(context=second, artifact_id=descriptor.artifact_id) is None


def test_conflicting_content_metadata_rolls_back_reference(
    postgres_database: PostgresDatabase, tmp_path: Path
) -> None:
    first_context = _context()
    second_context = _context()
    first_store = ContentAddressedArtifactStore(tmp_path / "first-artifacts")
    second_store = ContentAddressedArtifactStore(tmp_path / "second-artifacts")
    first_descriptor = first_store.put_bytes(
        b"same bytes", media_type="application/pdf", context=first_context
    )
    second_descriptor = second_store.put_bytes(
        b"same bytes", media_type="text/plain", context=second_context
    )
    ArtifactRepository(postgres_database, first_store).register(
        context=first_context, descriptor=first_descriptor
    )
    second_repository = ArtifactRepository(postgres_database, second_store)

    with pytest.raises(ArtifactIntegrityError, match="metadata"):
        second_repository.register(context=second_context, descriptor=second_descriptor)

    assert (
        second_repository.find(context=second_context, artifact_id=second_descriptor.artifact_id)
        is None
    )


def test_artifact_content_rows_are_database_immutable(
    postgres_database: PostgresDatabase, tmp_path: Path
) -> None:
    context = _context()
    artifact_store = ContentAddressedArtifactStore(tmp_path / "artifacts")
    descriptor = artifact_store.put_bytes(
        b"immutable database evidence", media_type="application/pdf", context=context
    )
    ArtifactRepository(postgres_database, artifact_store).register(
        context=context, descriptor=descriptor
    )

    with postgres_database.connect() as connection:
        try:
            with pytest.raises(psycopg.Error, match="immutable"):
                connection.execute(
                    "UPDATE atlas_core.artifact_contents SET media_type = %s "
                    "WHERE artifact_id = %s",
                    ("text/plain", str(descriptor.artifact_id)),
                )
        finally:
            connection.rollback()
    with postgres_database.connect() as connection:
        try:
            with pytest.raises(psycopg.Error, match="immutable"):
                connection.execute(
                    "TRUNCATE atlas_core.artifact_references, atlas_core.artifact_contents CASCADE"
                )
        finally:
            connection.rollback()
    with postgres_database.connect() as connection:
        try:
            with pytest.raises(psycopg.Error, match="immutable"):
                connection.execute(
                    "DELETE FROM atlas_core.artifact_contents WHERE artifact_id = %s",
                    (str(descriptor.artifact_id),),
                )
        finally:
            connection.rollback()

    assert (
        ArtifactRepository(postgres_database, artifact_store).find(
            context=context, artifact_id=descriptor.artifact_id
        )
        == descriptor
    )


def test_database_is_socket_only_and_owner_private(
    postgres_database: PostgresDatabase,
) -> None:
    socket_directory = postgres_database.settings.socket_directory

    assert postgres_database.fetch_value("SHOW listen_addresses") == ""
    assert postgres_database.fetch_value("SHOW data_checksums") == "on"
    server_socket_setting = Path(postgres_database.fetch_value("SHOW unix_socket_directories"))
    assert stat.S_IMODE(socket_directory.stat().st_mode) == 0o700
    data_directory = socket_directory.parent / "data"
    assert data_directory.is_absolute()
    assert (data_directory / server_socket_setting).resolve() == socket_directory.resolve()
    assert stat.S_IMODE(data_directory.stat().st_mode) == 0o700


def test_connect_rejects_libpq_service_and_hostaddr_environment(
    postgres_database: PostgresDatabase,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service_file = tmp_path / "pg_service.conf"
    service_file.write_text("[remote]\nhostaddr=127.0.0.1\nport=1\nuser=remote\ndbname=remote\n")
    monkeypatch.setenv("PGSERVICE", "remote")
    monkeypatch.setenv("PGSERVICEFILE", str(service_file))
    monkeypatch.setenv("PGHOSTADDR", "127.0.0.1")

    with pytest.raises(ValueError, match="unsafe libpq environment"):
        postgres_database.fetch_value("SELECT inet_server_addr()")

    monkeypatch.delenv("PGSERVICE")
    monkeypatch.delenv("PGSERVICEFILE")
    monkeypatch.delenv("PGHOSTADDR")
    assert postgres_database.fetch_value("SELECT inet_server_addr()") is None


def test_local_postgres_start_neutralizes_libpq_network_environment(
    tmp_path: Path,
) -> None:
    service_file = tmp_path / "pg_service.conf"
    service_file.write_text("[remote]\nhostaddr=127.0.0.1\nport=1\nuser=remote\ndbname=remote\n")
    environment = {
        **os.environ,
        "PGSERVICE": "remote",
        "PGSERVICEFILE": str(service_file),
        "PGHOSTADDR": "127.0.0.1",
        "PGPORT": "1",
    }

    result = subprocess.run(
        ["./infra/local/postgres.sh", "start"],
        check=False,
        capture_output=True,
        text=True,
        env=environment,
    )

    assert result.returncode == 0, result.stderr


def test_local_postgres_script_rejects_relative_data_root() -> None:
    environment = {**os.environ, "RSI_ATLAS_DATA_ROOT": "relative/data"}

    result = subprocess.run(
        ["./infra/local/postgres.sh", "test-url"],
        check=False,
        capture_output=True,
        text=True,
        env=environment,
    )

    assert result.returncode == 2
    assert "absolute path" in result.stderr


@pytest.mark.parametrize("command", ["test-url", "start", "stop", "status", "restart"])
def test_local_postgres_rejects_symlinked_data_root_ancestor(tmp_path: Path, command: str) -> None:
    outside = tmp_path / "outside"
    outside.mkdir(mode=0o700)
    linked_parent = tmp_path / "linked-parent"
    linked_parent.symlink_to(outside, target_is_directory=True)
    data_root = linked_parent / "atlas-data"

    result = subprocess.run(
        ["./infra/local/postgres.sh", command],
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "RSI_ATLAS_DATA_ROOT": str(data_root)},
    )

    assert result.returncode != 0
    assert "symlink" in result.stderr
    assert not (outside / "atlas-data").exists()


@pytest.mark.parametrize("command", ["stop", "status"])
def test_local_postgres_inspection_does_not_create_missing_root(
    tmp_path: Path, command: str
) -> None:
    data_root = tmp_path / "missing-root"

    result = subprocess.run(
        ["./infra/local/postgres.sh", command],
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "RSI_ATLAS_DATA_ROOT": str(data_root)},
    )

    assert result.returncode in {0, 1, 3}
    assert not data_root.exists()


def test_local_postgres_rejects_existing_cluster_without_checksums() -> None:
    with tempfile.TemporaryDirectory(prefix="atlas-checksum-", dir="/private/tmp") as root:
        data_root = Path(root) / "root"
        data_directory = data_root / "postgres" / "data"
        subprocess.run(
            [
                "/opt/homebrew/opt/postgresql@17/bin/initdb",
                f"--pgdata={data_directory}",
                "--username=atlas",
                "--auth-local=trust",
                "--auth-host=reject",
                "--encoding=UTF8",
                "--no-locale",
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        result = subprocess.run(
            ["./infra/local/postgres.sh", "start"],
            check=False,
            capture_output=True,
            text=True,
            env={**os.environ, "RSI_ATLAS_DATA_ROOT": str(data_root)},
        )

        assert result.returncode != 0
        assert "checksums" in result.stderr
        assert not (data_directory / "postmaster.pid").exists()


def test_local_postgres_repairs_existing_data_directory_mode() -> None:
    with tempfile.TemporaryDirectory(prefix="atlas-mode-", dir="/private/tmp") as root:
        data_root = Path(root) / "root"
        environment = {**os.environ, "RSI_ATLAS_DATA_ROOT": str(data_root)}
        subprocess.run(
            ["./infra/local/postgres.sh", "start"],
            check=True,
            capture_output=True,
            text=True,
            env=environment,
        )
        try:
            subprocess.run(
                ["./infra/local/postgres.sh", "stop"],
                check=True,
                capture_output=True,
                text=True,
                env=environment,
            )
            data_directory = data_root / "postgres" / "data"
            data_directory.chmod(0o755)

            subprocess.run(
                ["./infra/local/postgres.sh", "start"],
                check=True,
                capture_output=True,
                text=True,
                env=environment,
            )

            assert stat.S_IMODE(data_directory.stat().st_mode) == 0o700
        finally:
            subprocess.run(
                ["./infra/local/postgres.sh", "stop"],
                check=False,
                capture_output=True,
                text=True,
                env=environment,
            )


def test_local_postgres_supports_absolute_data_root_with_spaces() -> None:
    with tempfile.TemporaryDirectory(prefix="atlas space ", dir="/private/tmp") as root:
        data_root = Path(root) / "data root"
        environment = {**os.environ, "RSI_ATLAS_DATA_ROOT": str(data_root)}
        subprocess.run(
            ["./infra/local/postgres.sh", "start"],
            check=True,
            capture_output=True,
            text=True,
            env=environment,
        )
        try:
            conninfo = subprocess.run(
                ["./infra/local/postgres.sh", "test-url"],
                check=True,
                capture_output=True,
                text=True,
                env=environment,
            ).stdout.strip()
            database = PostgresDatabase(DatabaseSettings.from_conninfo(conninfo))

            assert database.fetch_value("SELECT inet_server_addr()") is None
        finally:
            subprocess.run(
                ["./infra/local/postgres.sh", "stop"],
                check=False,
                capture_output=True,
                text=True,
                env=environment,
            )


@pytest.mark.parametrize(
    ("command", "bind_mode", "expected_running"),
    [
        ("start", "prepare", True),
        ("stop", "inspect", False),
        ("status", "inspect", True),
        ("restart", "prepare", True),
    ],
)
def test_postgres_lifecycle_stays_bound_after_post_bind_ancestor_swap(
    command: str, bind_mode: str, expected_running: bool
) -> None:
    with tempfile.TemporaryDirectory(prefix=f"atlas-bind-{command}-", dir="/private/tmp") as root:
        data_root = Path(root) / "root"
        environment = {**os.environ, "RSI_ATLAS_DATA_ROOT": str(data_root)}
        subprocess.run(
            ["./infra/local/postgres.sh", "start"],
            check=True,
            capture_output=True,
            text=True,
            env=environment,
        )
        if command == "start":
            subprocess.run(
                ["./infra/local/postgres.sh", "stop"],
                check=True,
                capture_output=True,
                text=True,
                env=environment,
            )

        postgres_root = data_root / "postgres"
        bound_root = data_root / f"postgres-bound-{command}"
        outside = Path(root) / "outside"
        outside.mkdir(mode=0o700)
        ready = Path(root) / "ready"
        release = Path(root) / "release"
        wrapper = """
import os
import sys
import time
from pathlib import Path

ready, release, script, command = sys.argv[1:]
Path(ready).touch()
while not Path(release).exists():
    time.sleep(0.01)
os.execve(script, [script, "--bound", command], os.environ)
"""
        process = subprocess.Popen(
            [
                "/usr/bin/python3",
                "infra/local/secure_path.py",
                "exec",
                bind_mode,
                str(data_root),
                "--",
                "/usr/bin/python3",
                "-c",
                wrapper,
                str(ready),
                str(release),
                str(Path("infra/local/postgres.sh").resolve()),
                command,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=environment,
        )
        try:
            for _ in range(300):
                if ready.exists() or process.poll() is not None:
                    break
                time.sleep(0.01)
            assert ready.exists(), process.communicate(timeout=1)

            postgres_root.rename(bound_root)
            postgres_root.symlink_to(outside, target_is_directory=True)
            release.touch()
            stdout, stderr = process.communicate(timeout=20)

            assert process.returncode == 0, (stdout, stderr)
            assert tuple(outside.iterdir()) == ()
            assert (bound_root / "data" / "PG_VERSION").is_file()
            status = subprocess.run(
                [
                    "/opt/homebrew/opt/postgresql@17/bin/pg_ctl",
                    f"--pgdata={bound_root / 'data'}",
                    "status",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            assert (status.returncode == 0) is expected_running
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            subprocess.run(
                [
                    "/opt/homebrew/opt/postgresql@17/bin/pg_ctl",
                    f"--pgdata={bound_root / 'data'}",
                    "--mode=fast",
                    "--wait",
                    "stop",
                ],
                check=False,
                capture_output=True,
                text=True,
            )


def test_postgres_socket_stays_bound_after_second_ancestor_swap() -> None:
    with tempfile.TemporaryDirectory(prefix="atlas-socket-bind-", dir="/private/tmp") as root:
        data_root = Path(root) / "root"
        postgres_root = data_root / "postgres"
        bound_root = data_root / "postgres-bound-second"
        outside = Path(root) / "outside"
        outside.mkdir(mode=0o700)
        outside_socket = outside / "socket"
        outside_socket.mkdir(mode=0o700)
        ready_read, ready_write = os.pipe()
        continue_read, continue_write = os.pipe()
        environment = {
            **os.environ,
            "RSI_ATLAS_DATA_ROOT": str(data_root),
            "RSI_ATLAS_TEST_READY_FD": str(ready_write),
            "RSI_ATLAS_TEST_CONTINUE_FD": str(continue_read),
        }
        process = subprocess.Popen(
            ["./infra/local/postgres.sh", "start"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=environment,
            pass_fds=(ready_write, continue_read),
        )
        os.close(ready_write)
        os.close(continue_read)
        try:
            readable, _, _ = select.select([ready_read], [], [], 15)
            assert readable, process.communicate(timeout=1)
            assert os.read(ready_read, 1) == b"1"
            assert (postgres_root / "data" / "PG_VERSION").is_file()

            postgres_root.rename(bound_root)
            postgres_root.symlink_to(outside, target_is_directory=True)
            os.write(continue_write, b"1")
            stdout, stderr = process.communicate(timeout=20)

            assert process.returncode == 0, (stdout, stderr)
            assert tuple(outside_socket.iterdir()) == ()
            socket_entries = {path.name for path in (bound_root / "socket").iterdir()}
            assert ".s.PGSQL.5432" in socket_entries
            assert ".s.PGSQL.5432.lock" in socket_entries
            assert (
                subprocess.run(
                    [
                        "/opt/homebrew/opt/postgresql@17/bin/psql",
                        f"host={bound_root / 'socket'} user=atlas dbname=atlas",
                        "--tuples-only",
                        "--no-align",
                        "--command=SELECT 1",
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout.strip()
                == "1"
            )
        finally:
            os.close(ready_read)
            os.close(continue_write)
            if process.poll() is None:
                process.kill()
                process.wait()
            subprocess.run(
                [
                    "/opt/homebrew/opt/postgresql@17/bin/pg_ctl",
                    f"--pgdata={bound_root / 'data'}",
                    "--mode=fast",
                    "--wait",
                    "stop",
                ],
                check=False,
                capture_output=True,
                text=True,
            )


def test_bootstrap_rejects_oversized_frame_before_payload_read() -> None:
    connection = FakeBootstrapSocket(b"D" + struct.pack("!I", secure_path.MAX_FRAME_BYTES + 1))

    with pytest.raises(secure_path.SecurePathError, match="frame"):
        secure_path._read_message(connection)

    assert max(connection.recv_sizes) <= 4


def test_bootstrap_rejects_truncated_frame_with_domain_error() -> None:
    connection = FakeBootstrapSocket(b"D" + struct.pack("!I", 10) + b"\x00")

    with pytest.raises(secure_path.SecurePathError, match="protocol"):
        secure_path._read_message(connection)


@pytest.mark.parametrize(
    "payload",
    [
        b"\x00\x01",
        b"\x00\x01" + struct.pack("!i", -2),
        b"\x00\x01" + struct.pack("!i", 5) + b"ab",
        b"\x00\x01" + struct.pack("!i", 1) + b"\xff",
        struct.pack("!H", 65),
    ],
)
def test_bootstrap_rejects_invalid_data_row_structure(payload: bytes) -> None:
    connection = FakeBootstrapSocket(_backend_message(b"D", payload))

    with pytest.raises(secure_path.SecurePathError, match="DataRow"):
        secure_path._query(connection, "SELECT 1", expected_command="select")


def test_bootstrap_rejects_ready_before_authentication() -> None:
    connection = FakeBootstrapSocket(_backend_message(b"Z", b"I"))

    with pytest.raises(secure_path.SecurePathError, match="authentication"):
        secure_path._perform_bootstrap(connection, "atlas", "atlas")


def test_bootstrap_rejects_invalid_ready_state_after_authentication() -> None:
    connection = FakeBootstrapSocket(
        _backend_message(b"R", struct.pack("!I", 0)) + _backend_message(b"Z", b"X")
    )

    with pytest.raises(secure_path.SecurePathError, match="ReadyForQuery"):
        secure_path._perform_bootstrap(connection, "atlas", "atlas")


@pytest.mark.parametrize("transaction_state", [b"T", b"E"])
def test_bootstrap_requires_idle_ready_after_authentication(
    transaction_state: bytes,
) -> None:
    connection = FakeBootstrapSocket(
        _backend_message(b"R", struct.pack("!I", 0)) + _backend_message(b"Z", transaction_state)
    )

    with pytest.raises(secure_path.SecurePathError, match="idle"):
        secure_path._perform_bootstrap(connection, "atlas", "atlas")


def test_select_rejects_data_row_without_description() -> None:
    connection = FakeBootstrapSocket(
        _backend_message(b"D", _data_row([b"1"]))
        + _backend_message(b"C", b"SELECT 1\0")
        + _backend_message(b"Z", b"I")
    )

    with pytest.raises(secure_path.SecurePathError, match="RowDescription"):
        secure_path._query(connection, "SELECT 1", expected_command="select")


def test_select_rejects_data_row_column_mismatch() -> None:
    connection = FakeBootstrapSocket(
        _backend_message(b"T", _row_description(1))
        + _backend_message(b"D", _data_row([b"1", b"2"]))
    )

    with pytest.raises(secure_path.SecurePathError, match="column count"):
        secure_path._query(connection, "SELECT 1", expected_command="select")


def test_select_rejects_unexpected_result_value() -> None:
    connection = FakeBootstrapSocket(
        _backend_message(b"T", _row_description(1))
        + _backend_message(b"D", _data_row([b"unexpected"]))
    )

    with pytest.raises(secure_path.SecurePathError, match="result value"):
        secure_path._query(connection, "SELECT 1", expected_command="select")


@pytest.mark.parametrize(
    "messages",
    [
        _backend_message(b"T", _row_description(1))
        + _backend_message(b"C", b"SELECT 0\0")
        + _backend_message(b"C", b"SELECT 0\0"),
        _backend_message(b"T", _row_description(1)) + _backend_message(b"C", b"UPDATE 9\0"),
    ],
)
def test_select_rejects_duplicate_or_arbitrary_completion(messages: bytes) -> None:
    connection = FakeBootstrapSocket(messages)

    with pytest.raises(secure_path.SecurePathError, match="CommandComplete"):
        secure_path._query(connection, "SELECT 1", expected_command="select")


def test_select_rejects_row_after_completion() -> None:
    connection = FakeBootstrapSocket(
        _backend_message(b"T", _row_description(1))
        + _backend_message(b"C", b"SELECT 0\0")
        + _backend_message(b"D", _data_row([b"1"]))
    )

    with pytest.raises(secure_path.SecurePathError, match="completion"):
        secure_path._query(connection, "SELECT 1", expected_command="select")


def test_select_rejects_duplicate_data_row() -> None:
    row = _backend_message(b"D", _data_row([b"1"]))
    connection = FakeBootstrapSocket(_backend_message(b"T", _row_description(1)) + row + row)

    with pytest.raises(secure_path.SecurePathError, match="too many rows"):
        secure_path._query(connection, "SELECT 1", expected_command="select")


def test_select_rejects_duplicate_row_description() -> None:
    description = _backend_message(b"T", _row_description(1))
    connection = FakeBootstrapSocket(description + description)

    with pytest.raises(secure_path.SecurePathError, match="RowDescription"):
        secure_path._query(connection, "SELECT 1", expected_command="select")


@pytest.mark.parametrize("transaction_state", [b"T", b"E"])
def test_select_requires_idle_ready_after_completion(transaction_state: bytes) -> None:
    connection = FakeBootstrapSocket(
        _backend_message(b"T", _row_description(1))
        + _backend_message(b"C", b"SELECT 0\0")
        + _backend_message(b"Z", transaction_state)
    )

    with pytest.raises(secure_path.SecurePathError, match="idle"):
        secure_path._query(connection, "SELECT 1", expected_command="select")


def test_select_rejects_ready_before_completion() -> None:
    connection = FakeBootstrapSocket(
        _backend_message(b"T", _row_description(1)) + _backend_message(b"Z", b"I")
    )

    with pytest.raises(secure_path.SecurePathError, match="before command completion"):
        secure_path._query(connection, "SELECT 1", expected_command="select")


def test_select_allows_structurally_valid_notice_without_changing_state() -> None:
    connection = FakeBootstrapSocket(
        _backend_message(b"N", b"Mnotice\0\0")
        + _backend_message(b"T", _row_description(1))
        + _backend_message(b"C", b"SELECT 0\0")
        + _backend_message(b"N", b"Mnotice\0\0")
        + _backend_message(b"Z", b"I")
    )

    assert secure_path._query(connection, "SELECT 1", expected_command="select") == []


def test_select_rejects_malformed_notice() -> None:
    connection = FakeBootstrapSocket(_backend_message(b"N", b"unterminated"))

    with pytest.raises(secure_path.SecurePathError, match="ErrorResponse"):
        secure_path._query(connection, "SELECT 1", expected_command="select")


def test_create_database_rejects_row_description_and_data() -> None:
    for messages in (
        _backend_message(b"T", _row_description(1)),
        _backend_message(b"D", _data_row([b"1"])),
    ):
        connection = FakeBootstrapSocket(messages)

        with pytest.raises(secure_path.SecurePathError, match="CREATE DATABASE"):
            secure_path._query(
                connection,
                'CREATE DATABASE "atlas"',
                expected_command="create_database",
            )


def test_create_database_rejects_arbitrary_completion() -> None:
    connection = FakeBootstrapSocket(
        _backend_message(b"C", b"CREATE TABLE\0") + _backend_message(b"Z", b"I")
    )

    with pytest.raises(secure_path.SecurePathError, match="CommandComplete"):
        secure_path._query(
            connection,
            'CREATE DATABASE "atlas"',
            expected_command="create_database",
        )


def test_bootstrap_handles_error_response_as_stable_domain_error() -> None:
    connection = FakeBootstrapSocket(_backend_message(b"E", b"Mdenied\0\0"))

    with pytest.raises(secure_path.SecurePathError, match="server rejected"):
        secure_path._perform_bootstrap(connection, "atlas", "atlas")


def test_bootstrap_timeout_becomes_stable_domain_error() -> None:
    connection = FakeBootstrapSocket(timeout_on_recv=True)

    with pytest.raises(secure_path.SecurePathError, match="timed out"):
        secure_path._read_message(connection)


def test_bootstrap_cli_never_leaks_traceback_for_runtime_failure() -> None:
    result = subprocess.run(
        ["/usr/bin/python3", "infra/local/secure_path.py", "bootstrap", "atlas", "atlas"],
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "RSI_ATLAS_BOUND_POSTGRES_FD": "999999"},
    )

    assert result.returncode == 1
    assert result.stderr == (
        "Secure PostgreSQL bootstrap failed: PostgreSQL bootstrap protocol failure\n"
    )
    assert "Traceback" not in result.stderr


def test_postmaster_and_backend_do_not_retain_bound_directory_fd(
    postgres_database: PostgresDatabase,
) -> None:
    postgres_root = postgres_database.settings.socket_directory.parent
    postmaster_pid = int((postgres_root / "data" / "postmaster.pid").read_text().splitlines()[0])
    with postgres_database.connect() as connection:
        backend_pid = connection.execute("SELECT pg_backend_pid()").fetchone()
        assert backend_pid is not None

        for process_id in (postmaster_pid, backend_pid[0]):
            output = subprocess.run(
                ["lsof", "-a", "-p", str(process_id), "-d", "3-999", "-Fftn"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout
            records = output.split("f")[1:]
            retained_directories = {
                line[1:]
                for record in records
                if "\ntDIR\n" in f"\n{record}"
                for line in record.splitlines()
                if line.startswith("n")
            }
            assert str(postgres_root) not in retained_directories


def test_registration_round_trip(postgres_database: PostgresDatabase, tmp_path: Path) -> None:
    context = _context()
    artifact_store = ContentAddressedArtifactStore(tmp_path / "artifacts")
    descriptor = artifact_store.put_bytes(
        b"restart evidence", media_type="application/pdf", context=context
    )
    repository = ArtifactRepository(postgres_database, artifact_store)

    repository.register(context=context, descriptor=descriptor)

    assert repository.find(context=context, artifact_id=descriptor.artifact_id) == descriptor


def _retrieval_abstention(*, query_id: UUID) -> RetrievalAbstention:
    recorded_at = datetime(2026, 8, 3, 12, 0, tzinfo=UTC)
    publication_id = "publication:" + ("6" * 64)
    index_version_id = UUID("00000000-0000-4000-8000-000000000006")
    plan_hash = "7" * 64
    cutoff_hash = data_cutoff_manifest_hash(
        effective_as_of=recorded_at,
        document_cutoff=recorded_at,
        publication_ids=(publication_id,),
        index_version_ids=(index_version_id,),
        staleness_findings=(),
    )
    return RetrievalAbstention(
        run_id=retrieval_run_id(
            query_id=query_id,
            plan_hash=plan_hash,
            cutoff_hash=cutoff_hash,
        ),
        query_id=query_id,
        plan_hash=plan_hash,
        cutoff=DataCutoffManifest(
            effective_as_of=recorded_at,
            document_cutoff=recorded_at,
            publication_ids=(publication_id,),
            index_version_ids=(index_version_id,),
            staleness_findings=(),
            manifest_hash=cutoff_hash,
        ),
        coverage=(
            CoverageCell(
                requirement_id="primary_document_evidence",
                status=CoverageStatus.MISSING,
                detail="no matching evidence",
            ),
        ),
        reason="insufficient evidence for material question",
        recorded_at=recorded_at,
    )


def _retrieval_snapshot(
    *,
    context: ArtifactCommandContext,
    query_text: str = "missing evidence question",
) -> RetrievalExecutionSnapshot:
    result = _retrieval_abstention(query_id=uuid4())
    query = ResearchQuery(
        context=context,
        query_id=result.query_id,
        text=query_text,
        document_version_ids=("canonical:" + ("1" * 64),),
        chunk_set_ids=("chunkset:" + ("2" * 64),),
        as_of=result.cutoff.effective_as_of,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    step = RetrievalStep(
        step_id="lexical_primary",
        data_plane=RetrievalDataPlane.LEXICAL,
        retriever="pg_fts_v1",
        query_text=query.text,
        top_k=40,
        required=True,
        expected_evidence="source passages",
    )
    plan = RetrievalPlan(
        plan_id=uuid4(),
        query_id=query.query_id,
        query_family=query.query_family,
        steps=(step,),
        plan_hash=retrieval_plan_hash(
            query_id=query.query_id,
            query_family=query.query_family,
            steps=(step,),
        ),
    )
    result = result.model_copy(
        update={
            "run_id": retrieval_run_id(
                query_id=query.query_id,
                plan_hash=plan.plan_hash,
                cutoff_hash=result.cutoff.manifest_hash,
            ),
            "plan_hash": plan.plan_hash,
        }
    )
    replay = RetrievalReplayRecord(
        run_id=result.run_id,
        query_hash=research_query_hash(query),
        plan_hash=plan.plan_hash,
        cutoff_hash=result.cutoff.manifest_hash,
        fusion_configuration_hash="3" * 64,
        rerank_configuration_hash="4" * 64,
        context_policy_hash="5" * 64,
        component_versions=("fusion:test_v1",),
        packet_id=None,
        outcome=RetrievalOutcome.ABSTAIN,
        code_version="test-v1",
    )
    snapshot_hash = retrieval_snapshot_hash(
        query=query,
        plan=plan,
        replay=replay,
        candidate_batches=(),
        unavailable_planes=(),
        result=result,
    )
    return RetrievalExecutionSnapshot(
        query=query,
        plan=plan,
        replay=replay,
        candidate_batches=(),
        unavailable_planes=(),
        result=result,
        snapshot_hash=snapshot_hash,
    )


def _citation_snapshot(
    *, context: ArtifactCommandContext
) -> tuple[RetrievalExecutionSnapshot, CitationSourceMaterial]:
    recorded_at = datetime(2026, 8, 3, 12, 0, tzinfo=UTC)
    document_version_id = "canonical:" + ("a" * 64)
    chunk_set_id = "chunkset:" + ("b" * 64)
    chunk_id = "chunk:" + ("c" * 64)
    publication_id = "publication:" + ("d" * 64)
    index_version_id = uuid4()
    statement = "Token unlocks begin in 2027."
    excerpt_hash = sha256(statement.encode()).hexdigest()
    query = ResearchQuery(
        context=context,
        query_id=uuid4(),
        text="When do token unlocks begin?",
        subject_ids=("evm:protocol:atlas",),
        document_version_ids=(document_version_id,),
        chunk_set_ids=(chunk_set_id,),
        as_of=recorded_at,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    step = RetrievalStep(
        step_id="lexical_primary",
        data_plane=RetrievalDataPlane.LEXICAL,
        retriever="pg_fts_v1",
        query_text=query.text,
        top_k=40,
        expected_evidence="source passage",
    )
    plan = RetrievalPlan(
        plan_id=uuid4(),
        query_id=query.query_id,
        query_family=query.query_family,
        steps=(step,),
        plan_hash=retrieval_plan_hash(
            query_id=query.query_id,
            query_family=query.query_family,
            steps=(step,),
        ),
    )
    cutoff_hash = data_cutoff_manifest_hash(
        effective_as_of=recorded_at,
        document_cutoff=recorded_at,
        publication_ids=(publication_id,),
        index_version_ids=(index_version_id,),
        staleness_findings=(),
    )
    cutoff = DataCutoffManifest(
        effective_as_of=recorded_at,
        document_cutoff=recorded_at,
        publication_ids=(publication_id,),
        index_version_ids=(index_version_id,),
        staleness_findings=(),
        manifest_hash=cutoff_hash,
    )
    run_id = retrieval_run_id(
        query_id=query.query_id,
        plan_hash=plan.plan_hash,
        cutoff_hash=cutoff_hash,
    )
    item = FusedEvidenceItem(
        chunk_id=chunk_id,
        document_version_id=document_version_id,
        chunk_set_id=chunk_set_id,
        publication_id=publication_id,
        index_version_id=index_version_id,
        fusion_score=0.5,
        fusion_rank=1,
        reliability_score=0.9,
        component_ranks=(
            ComponentRank(
                data_plane=RetrievalDataPlane.LEXICAL,
                rank=1,
                raw_score=1.0,
            ),
        ),
        excerpt_hash=excerpt_hash,
        text_preview=statement,
    )
    packet = EvidencePacket(
        packet_id=evidence_packet_id(
            run_id=run_id,
            plan_hash=plan.plan_hash,
            cutoff_hash=cutoff_hash,
            items=(item,),
        ),
        run_id=run_id,
        query_id=query.query_id,
        plan_hash=plan.plan_hash,
        cutoff=cutoff,
        items=(item,),
        coverage=(
            CoverageCell(
                requirement_id="primary_document_evidence",
                status=CoverageStatus.SATISFIED,
                detail="resolved",
            ),
        ),
        recorded_at=recorded_at,
    )
    replay = RetrievalReplayRecord(
        run_id=run_id,
        query_hash=research_query_hash(query),
        plan_hash=plan.plan_hash,
        cutoff_hash=cutoff_hash,
        fusion_configuration_hash="7" * 64,
        rerank_configuration_hash="8" * 64,
        context_policy_hash="9" * 64,
        component_versions=("fusion:test_v1",),
        packet_id=packet.packet_id,
        outcome=RetrievalOutcome.PACKET,
        code_version="test-v1",
    )
    snapshot_hash = retrieval_snapshot_hash(
        query=query,
        plan=plan,
        replay=replay,
        candidate_batches=(),
        unavailable_planes=(),
        result=packet,
    )
    snapshot = RetrievalExecutionSnapshot(
        query=query,
        plan=plan,
        replay=replay,
        candidate_batches=(),
        unavailable_planes=(),
        result=packet,
        snapshot_hash=snapshot_hash,
    )
    content_hash = "e" * 64
    artifact_id = f"sha256:{content_hash}"
    source_element_ids = ("element:" + ("f" * 64),)
    chunk_set_recorded_at = recorded_at - timedelta(minutes=2)
    publication_recorded_at = recorded_at - timedelta(minutes=1)
    material_id = citation_source_material_id(
        chunk_id=chunk_id,
        chunk_text_hash=excerpt_hash,
        source_element_ids=source_element_ids,
        page_numbers=(1,),
        document_version_id=document_version_id,
        chunk_set_id=chunk_set_id,
        chunk_set_content_hash=content_hash,
        chunk_set_artifact_id=artifact_id,
        chunk_set_artifact_digest=content_hash,
        chunk_set_recorded_at=chunk_set_recorded_at,
        publication_id=publication_id,
        index_version_id=index_version_id,
        publication_recorded_at=publication_recorded_at,
    )
    return snapshot, CitationSourceMaterial(
        material_id=material_id,
        chunk_id=chunk_id,
        chunk_text_hash=excerpt_hash,
        source_element_ids=source_element_ids,
        page_numbers=(1,),
        document_version_id=document_version_id,
        chunk_set_id=chunk_set_id,
        chunk_set_content_hash=content_hash,
        chunk_set_artifact_id=artifact_id,
        chunk_set_artifact_digest=content_hash,
        chunk_set_recorded_at=chunk_set_recorded_at,
        publication_id=publication_id,
        index_version_id=index_version_id,
        publication_recorded_at=publication_recorded_at,
    )


def test_frozen_retrieval_snapshot_round_trips_with_workspace_isolation(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    snapshot = _retrieval_snapshot(context=context)
    repository = RetrievalResearchRepository(postgres_database)

    repository.save_run(context=context, snapshot=snapshot)

    assert repository.replay_snapshot(context=context, run_id=snapshot.result.run_id) == snapshot
    assert (
        repository.replay_exact(context=context, run_id=snapshot.result.run_id) == snapshot.result
    )
    other_workspace = context.model_copy(update={"workspace_id": uuid4()})
    assert (
        repository.replay_snapshot(
            context=other_workspace,
            run_id=snapshot.result.run_id,
        )
        is None
    )


def test_retrieval_repository_revalidates_copied_snapshot_instances(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    snapshot = _retrieval_snapshot(context=context)
    tampered = snapshot.model_copy(update={"snapshot_hash": "0" * 64})

    with pytest.raises(RetrievalRunIntegrityError, match="snapshot is invalid"):
        RetrievalResearchRepository(postgres_database).save_run(
            context=context,
            snapshot=tampered,
        )


def test_research_run_rejects_partial_frozen_snapshot_columns(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    with (
        pytest.raises(psycopg.errors.CheckViolation),
        postgres_database.connect() as connection,
    ):
        connection.execute(
            """
            INSERT INTO atlas_research.research_runs (
                tenant_id, workspace_id, run_id, query_id, outcome,
                plan_hash, cutoff_hash, payload, recorded_at, snapshot_hash
            ) VALUES (%s, %s, %s, %s, 'abstain', %s, %s, %s, %s, %s)
            """,
            (
                context.tenant_id,
                context.workspace_id,
                "retrievalrun:" + ("f" * 64),
                uuid4(),
                "1" * 64,
                "2" * 64,
                Jsonb({}),
                datetime(2026, 8, 3, 12, 0, tzinfo=UTC),
                "3" * 64,
            ),
        )


def test_research_run_payload_is_database_immutable(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    snapshot = _retrieval_snapshot(context=context)
    result = snapshot.result
    RetrievalResearchRepository(postgres_database).save_run(
        context=context,
        snapshot=snapshot,
    )

    with (
        pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState, match="append-only"),
        postgres_database.connect() as connection,
    ):
        connection.execute(
            """
            UPDATE atlas_research.research_runs
            SET payload = %s
            WHERE tenant_id = %s AND workspace_id = %s AND run_id = %s
            """,
            (
                Jsonb({"outcome": "tampered"}),
                context.tenant_id,
                context.workspace_id,
                result.run_id,
            ),
        )


def test_research_artifact_tables_install_append_only_triggers(
    postgres_database: PostgresDatabase,
) -> None:
    with postgres_database.connect(autocommit=True) as connection:
        rows = connection.execute(
            """
            SELECT relation.relname, trigger.tgname
            FROM pg_trigger AS trigger
            JOIN pg_class AS relation ON relation.oid = trigger.tgrelid
            JOIN pg_namespace AS namespace ON namespace.oid = relation.relnamespace
            WHERE namespace.nspname = 'atlas_research'
              AND relation.relname IN (
                  'research_runs',
                  'report_drafts',
                  'review_decisions',
                  'calculation_manifests',
                  'report_numerical_validations',
                  'report_numerical_calculations',
                  'report_citation_validations',
                  'report_citation_dependencies',
                  'report_repair_tasks',
                  'report_repair_assessments',
                  'report_repair_revalidations',
                  'report_repair_retrieval_expansions',
                  'report_lineage_validations',
                  'report_lineage_sentences'
              )
              AND NOT trigger.tgisinternal
            """
        ).fetchall()

    expected = {
        ("research_runs", "research_runs_are_append_only"),
        ("research_runs", "research_runs_reject_truncate"),
        ("report_drafts", "report_drafts_are_append_only"),
        ("report_drafts", "report_drafts_reject_truncate"),
        ("review_decisions", "review_decisions_are_append_only"),
        ("review_decisions", "review_decisions_reject_truncate"),
        ("calculation_manifests", "calculation_manifests_are_append_only"),
        ("calculation_manifests", "calculation_manifests_reject_truncate"),
        (
            "report_numerical_validations",
            "report_numerical_validations_are_append_only",
        ),
        (
            "report_numerical_validations",
            "report_numerical_validations_reject_truncate",
        ),
        (
            "report_numerical_calculations",
            "report_numerical_calculations_are_append_only",
        ),
        (
            "report_numerical_calculations",
            "report_numerical_calculations_reject_truncate",
        ),
        (
            "report_citation_validations",
            "report_citation_validations_are_append_only",
        ),
        (
            "report_citation_validations",
            "report_citation_validations_reject_truncate",
        ),
        (
            "report_citation_dependencies",
            "report_citation_dependencies_are_append_only",
        ),
        (
            "report_citation_dependencies",
            "report_citation_dependencies_reject_truncate",
        ),
        ("report_repair_tasks", "report_repair_tasks_are_append_only"),
        ("report_repair_tasks", "report_repair_tasks_reject_truncate"),
        ("report_repair_assessments", "report_repair_assessments_are_append_only"),
        ("report_repair_assessments", "report_repair_assessments_reject_truncate"),
        ("report_repair_revalidations", "report_repair_revalidations_are_append_only"),
        ("report_repair_revalidations", "report_repair_revalidations_reject_truncate"),
        (
            "report_repair_retrieval_expansions",
            "report_repair_retrieval_expansions_are_append_only",
        ),
        (
            "report_repair_retrieval_expansions",
            "report_repair_retrieval_expansions_reject_truncate",
        ),
        (
            "report_lineage_validations",
            "report_lineage_validations_are_append_only",
        ),
        (
            "report_lineage_validations",
            "report_lineage_validations_reject_truncate",
        ),
        (
            "report_lineage_sentences",
            "report_lineage_sentences_are_append_only",
        ),
        (
            "report_lineage_sentences",
            "report_lineage_sentences_reject_truncate",
        ),
    }
    assert expected <= {(str(row[0]), str(row[1])) for row in rows}


def test_exact_replay_returns_typed_stored_result_with_workspace_isolation(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    snapshot = _retrieval_snapshot(context=context)
    result = snapshot.result
    repository = RetrievalResearchRepository(postgres_database)
    repository.save_run(context=context, snapshot=snapshot)

    assert repository.replay_exact(context=context, run_id=result.run_id) == result

    other_workspace = context.model_copy(update={"workspace_id": uuid4()})
    assert repository.replay_exact(context=other_workspace, run_id=result.run_id) is None


def test_citation_validation_is_replayable_append_only_and_workspace_isolated(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    snapshot, source = _citation_snapshot(context=context)
    packet = snapshot.result
    assert isinstance(packet, EvidencePacket)
    item = packet.items[0]
    repository = RetrievalResearchRepository(postgres_database)
    repository.save_run(context=context, snapshot=snapshot)
    statement = item.text_preview
    finding_id = "finding:" + ("1" * 64)
    assertion_id = research_assertion_id(
        run_id=packet.run_id,
        finding_id=finding_id,
        statement=statement,
        supporting_chunk_ids=(item.chunk_id,),
    )
    assertion = ResearchAssertion(
        assertion_id=assertion_id,
        run_id=packet.run_id,
        finding_id=finding_id,
        statement=statement,
        subject_ids=snapshot.query.subject_ids,
        supporting_chunk_ids=(item.chunk_id,),
        confidence=0.9,
    )
    citation = CitationBinding(
        citation_id=citation_binding_id(
            assertion_id=assertion_id,
            chunk_id=item.chunk_id,
            role=CitationRole.DIRECT_SUPPORT,
            excerpt_hash=item.excerpt_hash,
        ),
        assertion_id=assertion_id,
        chunk_id=item.chunk_id,
        role=CitationRole.DIRECT_SUPPORT,
        excerpt_hash=item.excerpt_hash,
        locator=f"chunk:{item.chunk_id}:fusion_rank:{item.fusion_rank}",
    )
    report = ReportGate().draft(
        context=context,
        run_id=packet.run_id,
        title="Citation report",
        assertions=(assertion,),
        citations=(citation,),
        prose=statement,
        now=packet.recorded_at,
    )
    repository.save_report(context=context, report=report)
    validation = CitationDependencyValidator().validate(
        report=report,
        snapshot=snapshot,
        sources=(source,),
        validated_at=packet.recorded_at,
    )

    repository.save_citation_validation(context=context, validation=validation)
    repository.save_citation_validation(context=context, validation=validation)

    assert (
        repository.get_citation_validation(context=context, report_id=report.report_id)
        == validation
    )
    other_workspace = context.model_copy(update={"workspace_id": uuid4()})
    assert (
        repository.get_citation_validation(
            context=other_workspace,
            report_id=report.report_id,
        )
        is None
    )
    with pytest.raises(CitationValidationIntegrityError, match="not stored"):
        repository.save_citation_validation(
            context=other_workspace,
            validation=validation,
        )
    conflicting = validation.model_copy(
        update={"validated_at": validation.validated_at + timedelta(seconds=1)}
    )
    with pytest.raises(CitationValidationConflictError, match="different immutable"):
        repository.save_citation_validation(context=context, validation=conflicting)


def test_report_repair_artifacts_are_append_only_replayable_and_workspace_isolated(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    snapshot, _ = _citation_snapshot(context=context)
    packet = snapshot.result
    assert isinstance(packet, EvidencePacket)
    item = packet.items[0]
    repository = RetrievalResearchRepository(postgres_database)
    repository.save_run(context=context, snapshot=snapshot)
    assertion_id = research_assertion_id(
        run_id=packet.run_id,
        finding_id="finding:" + ("6" * 64),
        statement=item.text_preview,
        supporting_chunk_ids=(item.chunk_id,),
    )
    assertion = ResearchAssertion(
        assertion_id=assertion_id,
        run_id=packet.run_id,
        finding_id="finding:" + ("6" * 64),
        statement=item.text_preview,
        supporting_chunk_ids=(item.chunk_id,),
        confidence=0.9,
    )
    citation = CitationBinding(
        citation_id=citation_binding_id(
            assertion_id=assertion_id,
            chunk_id=item.chunk_id,
            role=CitationRole.DIRECT_SUPPORT,
            excerpt_hash=item.excerpt_hash,
        ),
        assertion_id=assertion_id,
        chunk_id=item.chunk_id,
        role=CitationRole.DIRECT_SUPPORT,
        excerpt_hash=item.excerpt_hash,
        locator=f"chunk:{item.chunk_id}:fusion_rank:{item.fusion_rank}",
    )
    report = ReportGate().draft(
        context=context,
        run_id=packet.run_id,
        title="Repair persistence report",
        assertions=(assertion,),
        citations=(citation,),
        prose=item.text_preview,
        now=packet.recorded_at,
    )
    repository.save_report(context=context, report=report)
    repository.save_report(context=context, report=report)
    changed_section = report.sections[0].model_copy(
        update={"prose": report.sections[0].prose + " Corrected."}
    )
    conflicting_report = ReportDraft.model_validate(
        report.model_copy(update={"sections": (changed_section,)}).model_dump(mode="python")
    )
    with pytest.raises(ReportDraftConflictError, match="different immutable"):
        repository.save_report(context=context, report=conflicting_report)
    with pytest.raises(ReportDraftIntegrityError, match="command context"):
        repository.save_report(
            context=context.model_copy(update={"workspace_id": uuid4()}),
            report=report,
        )
    task = create_report_repair_task(
        report=report,
        round_number=1,
        failure_kind=ReportRepairFailureKind.MISSING_CITATION,
        affected_section_ids=(report.sections[0].section_id,),
        numerical_bindings=(),
        deterministic_failure_codes=("unsupported_claim",),
        created_at=packet.recorded_at,
    )

    repository.save_repair_task(context=context, task=task)
    repository.save_repair_task(context=context, task=task)
    assert repository.get_repair_task(context=context, task_id=task.task_id) == task

    expanded_snapshot, _ = _citation_snapshot(context=context)
    expanded_query = expanded_snapshot.query.model_copy(
        update={"text": "Find exact primary support for the cited statement"}
    )
    expanded_plan = expanded_snapshot.plan.model_copy(
        update={
            "query_id": expanded_query.query_id,
            "steps": tuple(
                step.model_copy(update={"query_text": expanded_query.text})
                for step in expanded_snapshot.plan.steps
            ),
        }
    )
    expanded_plan = expanded_plan.model_copy(
        update={
            "plan_hash": retrieval_plan_hash(
                query_id=expanded_plan.query_id,
                query_family=expanded_plan.query_family,
                steps=expanded_plan.steps,
            )
        }
    )
    expanded_result = expanded_snapshot.result.model_copy(
        update={
            "run_id": retrieval_run_id(
                query_id=expanded_query.query_id,
                plan_hash=expanded_plan.plan_hash,
                cutoff_hash=expanded_snapshot.result.cutoff.manifest_hash,
            ),
            "plan_hash": expanded_plan.plan_hash,
        }
    )
    expanded_result = expanded_result.model_copy(
        update={
            "packet_id": evidence_packet_id(
                run_id=expanded_result.run_id,
                plan_hash=expanded_result.plan_hash,
                cutoff_hash=expanded_result.cutoff.manifest_hash,
                items=expanded_result.items,
            )
        }
    )
    expanded_replay = expanded_snapshot.replay.model_copy(
        update={
            "run_id": expanded_result.run_id,
            "query_hash": research_query_hash(expanded_query),
            "plan_hash": expanded_plan.plan_hash,
            "packet_id": expanded_result.packet_id,
        }
    )
    expanded_snapshot = RetrievalExecutionSnapshot(
        query=expanded_query,
        plan=expanded_plan,
        replay=expanded_replay,
        candidate_batches=expanded_snapshot.candidate_batches,
        unavailable_planes=expanded_snapshot.unavailable_planes,
        result=expanded_result,
        snapshot_hash=retrieval_snapshot_hash(
            query=expanded_query,
            plan=expanded_plan,
            replay=expanded_replay,
            candidate_batches=expanded_snapshot.candidate_batches,
            unavailable_planes=expanded_snapshot.unavailable_planes,
            result=expanded_result,
        ),
    )
    repository.save_run(context=context, snapshot=expanded_snapshot)
    expansion = create_report_repair_retrieval_expansion(
        task=task,
        original_report=report,
        original_snapshot=snapshot,
        expanded_snapshot=expanded_snapshot,
        created_at=packet.recorded_at,
    )
    repository.save_repair_retrieval_expansion(context=context, expansion=expansion)
    repository.save_repair_retrieval_expansion(context=context, expansion=expansion)
    assert repository.list_repair_retrieval_expansions_for_task(
        context=context,
        task_id=task.task_id,
    ) == (expansion,)

    candidate = ReportDraft.model_validate(
        report.model_copy(
            update={
                "report_id": report_draft_id(
                    run_id=expanded_snapshot.result.run_id,
                    title=report.title,
                    version=2,
                    assertions=report.assertions,
                    citations=report.citations,
                ),
                "run_id": expanded_snapshot.result.run_id,
                "sections": (report.sections[0].model_copy(update={"title": "Repaired findings"}),),
                "version": 2,
            }
        )
    )
    repository.save_report(context=context, report=candidate)
    assessment = assess_report_repair_candidate(
        task=task,
        original=report,
        candidate=candidate,
        original_numerical_bindings=(),
        candidate_numerical_bindings=(),
        authorized_candidate_run_id=expanded_snapshot.result.run_id,
        evaluated_at=packet.recorded_at,
    )
    repository.save_repair_assessment(context=context, assessment=assessment)
    repository.save_repair_assessment(context=context, assessment=assessment)
    assert (
        repository.get_repair_assessment(
            context=context,
            assessment_id=assessment.assessment_id,
        )
        == assessment
    )

    first_failed = record_report_repair_revalidation(
        task=task,
        assessment=assessment,
        numerical_validation_id=None,
        citation_validation_id=None,
        lineage_validation_id=None,
        deterministic_failure_codes=("unsupported_claim",),
        evaluated_at=packet.recorded_at,
    )
    repository.save_repair_revalidation(context=context, revalidation=first_failed)
    repository.save_repair_revalidation(context=context, revalidation=first_failed)
    assert (
        repository.get_repair_revalidation(
            context=context,
            revalidation_id=first_failed.revalidation_id,
        )
        == first_failed
    )
    second_task = create_report_repair_task(
        report=candidate,
        round_number=2,
        failure_kind=ReportRepairFailureKind.UNSUPPORTED_CLAIM,
        affected_section_ids=(candidate.sections[0].section_id,),
        numerical_bindings=(),
        deterministic_failure_codes=("unsupported_claim",),
        created_at=packet.recorded_at,
        prior_revalidation=first_failed,
    )
    repository.save_repair_task(context=context, task=second_task)
    assert repository.get_repair_task(context=context, task_id=second_task.task_id) == second_task
    assert repository.list_report_versions(context=context, run_id=report.run_id) == (
        report,
        candidate,
    )
    assert repository.list_repair_tasks_for_run(context=context, run_id=report.run_id) == (
        task,
        second_task,
    )
    assert (
        repository.get_repair_assessment_for_task(
            context=context,
            task_id=task.task_id,
        )
        == assessment
    )
    assert (
        repository.get_repair_revalidation_for_task(
            context=context,
            task_id=task.task_id,
        )
        == first_failed
    )
    assert (
        repository.get_repair_assessment_for_task(
            context=context,
            task_id=second_task.task_id,
        )
        is None
    )

    other_workspace = context.model_copy(update={"workspace_id": uuid4()})
    assert repository.get_repair_task(context=other_workspace, task_id=task.task_id) is None
    assert (
        repository.get_repair_revalidation(
            context=other_workspace,
            revalidation_id=first_failed.revalidation_id,
        )
        is None
    )
    with pytest.raises(ReportRepairIntegrityError, match="not stored"):
        repository.save_repair_task(context=other_workspace, task=task)
    conflicting = assessment.model_copy(
        update={"evaluated_at": assessment.evaluated_at + timedelta(seconds=1)}
    )
    with pytest.raises(ReportRepairConflictError, match="different immutable"):
        repository.save_repair_assessment(context=context, assessment=conflicting)
    conflicting_revalidation = first_failed.model_copy(
        update={"evaluated_at": first_failed.evaluated_at + timedelta(seconds=1)}
    )
    with pytest.raises(ReportRepairConflictError, match="different immutable"):
        repository.save_repair_revalidation(
            context=context,
            revalidation=conflicting_revalidation,
        )


def test_numerical_validation_is_atomic_replayable_and_workspace_isolated(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    snapshot = _retrieval_snapshot(context=context)
    repository = RetrievalResearchRepository(postgres_database)
    repository.save_run(context=context, snapshot=snapshot)

    statement = "Treasury increased 25% at the frozen cutoff."
    chunk_id = "chunk:" + ("3" * 64)
    finding_id = "finding:" + ("4" * 64)
    assertion_id = research_assertion_id(
        run_id=snapshot.result.run_id,
        finding_id=finding_id,
        statement=statement,
        supporting_chunk_ids=(chunk_id,),
    )
    assertion = ResearchAssertion(
        assertion_id=assertion_id,
        run_id=snapshot.result.run_id,
        finding_id=finding_id,
        statement=statement,
        supporting_chunk_ids=(chunk_id,),
        confidence=0.9,
    )
    excerpt_hash = "5" * 64
    citation = CitationBinding(
        citation_id=citation_binding_id(
            assertion_id=assertion_id,
            chunk_id=chunk_id,
            role=CitationRole.DIRECT_SUPPORT,
            excerpt_hash=excerpt_hash,
        ),
        assertion_id=assertion_id,
        chunk_id=chunk_id,
        role=CitationRole.DIRECT_SUPPORT,
        excerpt_hash=excerpt_hash,
        locator="page:1",
    )
    report = ReportGate().draft(
        context=context,
        run_id=snapshot.result.run_id,
        title="Numerical report",
        assertions=(assertion,),
        citations=(citation,),
        prose=statement,
        now=snapshot.result.recorded_at,
    )
    repository.save_report(context=context, report=report)

    def calculation_input(*, source_ref: str, value: str) -> CalculationInput:
        input_id = calculation_input_id(
            source_ref=source_ref,
            source_hash=excerpt_hash,
            value=value,
            unit="usd",
            observed_at=snapshot.result.recorded_at,
        )
        return CalculationInput(
            input_id=input_id,
            source_ref=source_ref,
            source_hash=excerpt_hash,
            value=value,
            unit="usd",
            observed_at=snapshot.result.recorded_at,
        )

    calculator = DeterministicCalculator(qualification_hash="6" * 64)
    calculation = calculator.execute(
        operation=CalculationOperation.PERCENT_CHANGE,
        inputs=(
            calculation_input(source_ref="observation:previous", value="80"),
            calculation_input(source_ref="observation:current", value="100"),
        ),
        as_of=snapshot.result.recorded_at,
        recorded_at=snapshot.result.recorded_at,
    )
    start = statement.index("25%")
    binding = ReportNumberBinding(
        binding_id=report_number_binding_id(
            section_id="findings",
            character_start=start,
            character_end=start + 3,
            display_text="25%",
            value="25",
            unit="percent",
            source=ReportNumberSource.CALCULATION,
            source_id=calculation.calculation_id,
        ),
        section_id="findings",
        character_start=start,
        character_end=start + 3,
        display_text="25%",
        value="25",
        unit="percent",
        source=ReportNumberSource.CALCULATION,
        source_id=calculation.calculation_id,
    )
    validation = ReportNumericalValidator(calculator=calculator).validate(
        report=report,
        bindings=(binding,),
        calculations=(calculation,),
        validated_at=snapshot.result.recorded_at,
    )

    repository.save_numerical_validation(
        context=context,
        validation=validation,
        calculations=(calculation,),
    )
    lineage = ReportLineageValidator().validate(
        report=report,
        numerical=validation,
        bindings=bind_exact_assertion_sentences(report=report, numerical=validation),
        validated_at=snapshot.result.recorded_at,
    )
    repository.save_lineage_validation(context=context, validation=lineage)
    repository.save_lineage_validation(context=context, validation=lineage)

    workflow_id = uuid4()
    workflow_checkpoint = WorkflowCheckpoint(
        workflow_id=workflow_id,
        query_id=snapshot.result.query_id,
        step=WorkflowStep.NUMERICALLY_VALIDATED,
        run_id=snapshot.result.run_id,
        report_id=report.report_id,
        numerical_validation_id=validation.validation_id,
        updated_at=snapshot.result.recorded_at,
    )
    workflow_store = PostgresWorkflowStore(
        repository=WorkflowRepository(postgres_database),
        context=context,
    )
    workflow_store.save(
        WorkflowAttempt(
            checkpoint=workflow_checkpoint,
            title=report.title,
            report=report,
            numerical_validation=validation,
        )
    )
    loaded_workflow = workflow_store.get(workflow_id)
    assert loaded_workflow is not None
    assert loaded_workflow.checkpoint == workflow_checkpoint
    assert loaded_workflow.numerical_validation == validation
    assert loaded_workflow.lineage_validation is None
    repository.save_numerical_validation(
        context=context,
        validation=validation,
        calculations=(calculation,),
    )

    assert repository.get_numerical_validation(context=context, report_id=report.report_id) == (
        validation,
        (calculation,),
    )
    assert repository.get_lineage_validation(context=context, report_id=report.report_id) == lineage
    other_workspace = context.model_copy(update={"workspace_id": uuid4()})
    assert (
        repository.get_numerical_validation(
            context=other_workspace,
            report_id=report.report_id,
        )
        is None
    )
    assert (
        repository.get_lineage_validation(
            context=other_workspace,
            report_id=report.report_id,
        )
        is None
    )
    with pytest.raises(NumericalValidationIntegrityError, match="not stored"):
        repository.save_numerical_validation(
            context=other_workspace,
            validation=validation,
            calculations=(calculation,),
        )
    with pytest.raises(LineageValidationIntegrityError, match="not stored"):
        repository.save_lineage_validation(
            context=other_workspace,
            validation=lineage,
        )
    conflicting_lineage = lineage.model_copy(
        update={"validated_at": lineage.validated_at + timedelta(seconds=1)}
    )
    with pytest.raises(LineageValidationConflictError, match="different immutable"):
        repository.save_lineage_validation(
            context=context,
            validation=conflicting_lineage,
        )

    cited_binding = binding.model_copy(
        update={
            "source": ReportNumberSource.CITATION,
            "source_id": citation.citation_id,
            "binding_id": report_number_binding_id(
                section_id="findings",
                character_start=start,
                character_end=start + 3,
                display_text="25%",
                value="25",
                unit="percent",
                source=ReportNumberSource.CITATION,
                source_id=citation.citation_id,
            ),
        }
    )
    conflicting = ReportNumericalValidator(calculator=calculator).validate(
        report=report,
        bindings=(cited_binding,),
        calculations=(),
        validated_at=snapshot.result.recorded_at,
    )
    with pytest.raises(NumericalValidationConflictError, match="different immutable"):
        repository.save_numerical_validation(
            context=context,
            validation=conflicting,
            calculations=(),
        )


def test_exact_replay_rejects_invalid_legacy_payload(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    run_id = "retrievalrun:" + ("8" * 64)
    with postgres_database.connect() as connection:
        connection.execute(
            """
            INSERT INTO atlas_research.research_runs (
                tenant_id, workspace_id, run_id, query_id, outcome,
                plan_hash, cutoff_hash, payload, recorded_at
            ) VALUES (%s, %s, %s, %s, 'abstain', %s, %s, %s, %s)
            """,
            (
                context.tenant_id,
                context.workspace_id,
                run_id,
                uuid4(),
                "9" * 64,
                "a" * 64,
                Jsonb({"outcome": "abstain", "run_id": "retrievalrun:" + ("0" * 64)}),
                datetime(2026, 8, 3, 12, 0, tzinfo=UTC),
            ),
        )
        connection.commit()

    with pytest.raises(RetrievalRunIntegrityError, match="invalid"):
        RetrievalResearchRepository(postgres_database).replay_exact(
            context=context,
            run_id=run_id,
        )


def test_exact_replay_rejects_relational_metadata_mismatch(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    result = _retrieval_abstention(query_id=uuid4())
    with postgres_database.connect() as connection:
        connection.execute(
            """
            INSERT INTO atlas_research.research_runs (
                tenant_id, workspace_id, run_id, query_id, outcome,
                plan_hash, cutoff_hash, payload, recorded_at
            ) VALUES (%s, %s, %s, %s, 'abstain', %s, %s, %s, %s)
            """,
            (
                context.tenant_id,
                context.workspace_id,
                result.run_id,
                result.query_id,
                "0" * 64,
                result.cutoff.manifest_hash,
                Jsonb(result.model_dump(mode="json")),
                result.recorded_at,
            ),
        )
        connection.commit()

    with pytest.raises(RetrievalRunIntegrityError, match="metadata mismatch"):
        RetrievalResearchRepository(postgres_database).replay_exact(
            context=context,
            run_id=result.run_id,
        )


def test_retrieval_run_save_is_idempotent_but_rejects_divergent_payload(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    snapshot = _retrieval_snapshot(context=context)
    repository = RetrievalResearchRepository(postgres_database)

    repository.save_run(context=context, snapshot=snapshot)
    repository.save_run(context=context, snapshot=snapshot)

    divergent_result = snapshot.result.model_copy(update={"reason": "different abstention reason"})
    divergent_hash = retrieval_snapshot_hash(
        query=snapshot.query,
        plan=snapshot.plan,
        replay=snapshot.replay,
        candidate_batches=snapshot.candidate_batches,
        unavailable_planes=snapshot.unavailable_planes,
        result=divergent_result,
    )
    divergent = RetrievalExecutionSnapshot(
        query=snapshot.query,
        plan=snapshot.plan,
        replay=snapshot.replay,
        candidate_batches=snapshot.candidate_batches,
        unavailable_planes=snapshot.unavailable_planes,
        result=divergent_result,
        snapshot_hash=divergent_hash,
    )
    with pytest.raises(RetrievalRunConflictError, match="different immutable snapshot"):
        repository.save_run(context=context, snapshot=divergent)


def test_review_decision_is_idempotent_and_conflicting_intent_is_rejected(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    run_id = "retrievalrun:" + ("1" * 64)
    report_id = "report:" + ("2" * 64)
    recorded_at = datetime(2026, 7, 28, 12, 0, tzinfo=UTC)
    with postgres_database.connect() as connection:
        connection.execute(
            """
            INSERT INTO atlas_research.research_runs (
                tenant_id, workspace_id, run_id, query_id, outcome,
                plan_hash, cutoff_hash, payload, recorded_at
            ) VALUES (%s, %s, %s, %s, 'abstain', %s, %s, %s, %s)
            """,
            (
                context.tenant_id,
                context.workspace_id,
                run_id,
                uuid4(),
                "3" * 64,
                "4" * 64,
                Jsonb({"outcome": "abstain"}),
                recorded_at,
            ),
        )
        connection.execute(
            """
            INSERT INTO atlas_research.report_drafts (
                tenant_id, workspace_id, report_id, run_id,
                version, payload, recorded_at
            ) VALUES (%s, %s, %s, %s, 1, %s, %s)
            """,
            (
                context.tenant_id,
                context.workspace_id,
                report_id,
                run_id,
                Jsonb({"report_id": report_id}),
                recorded_at,
            ),
        )
        connection.commit()

    repository = RetrievalResearchRepository(postgres_database)
    decision = ReviewDecision(
        decision_id=uuid4(),
        report_id=report_id,
        context=context,
        action=ReviewAction.APPROVE,
        rationale="Evidence and citation verified.",
        recorded_at=recorded_at,
    )

    assert repository.save_review(context=context, decision=decision) == decision
    assert repository.save_review(context=context, decision=decision) == decision
    assert repository.get_review(context=context, report_id=report_id) == decision

    conflicting = decision.model_copy(
        update={
            "decision_id": uuid4(),
            "action": ReviewAction.REJECT,
            "rationale": "Material citation issue.",
        }
    )
    with pytest.raises(ReviewDecisionConflictError):
        repository.save_review(context=context, decision=conflicting)

    concurrent_report_id = "report:" + ("5" * 64)
    with postgres_database.connect() as connection:
        connection.execute(
            """
            INSERT INTO atlas_research.report_drafts (
                tenant_id, workspace_id, report_id, run_id,
                version, payload, recorded_at
            ) VALUES (%s, %s, %s, %s, 2, %s, %s)
            """,
            (
                context.tenant_id,
                context.workspace_id,
                concurrent_report_id,
                run_id,
                Jsonb({"report_id": concurrent_report_id}),
                recorded_at,
            ),
        )
        connection.commit()
    concurrent_decisions = (
        decision.model_copy(
            update={
                "decision_id": uuid4(),
                "report_id": concurrent_report_id,
            }
        ),
        decision.model_copy(
            update={
                "decision_id": uuid4(),
                "report_id": concurrent_report_id,
                "action": ReviewAction.REJECT,
                "rationale": "Material citation issue.",
            }
        ),
    )
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                repository.save_review,
                context=context,
                decision=item,
            )
            for item in concurrent_decisions
        ]
        outcomes: list[ReviewDecision | Exception] = []
        for future in futures:
            try:
                outcomes.append(future.result())
            except Exception as error:
                outcomes.append(error)

    assert sum(isinstance(item, ReviewDecision) for item in outcomes) == 1
    assert sum(isinstance(item, ReviewDecisionConflictError) for item in outcomes) == 1
    assert (
        repository.get_review(
            context=context,
            report_id=concurrent_report_id,
        )
        in concurrent_decisions
    )
