"""Append-only PostgreSQL authority for canonical subjects and relationships."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from json import dumps
from pathlib import PurePath

from psycopg import Cursor
from psycopg.errors import ForeignKeyViolation
from psycopg.types.json import Jsonb
from rsi_atlas_contracts import (
    Alert,
    ArtifactCommandContext,
    Observation,
    SubjectAlertBinding,
    SubjectDocumentBinding,
    SubjectDocumentRole,
    SubjectObservationAuthority,
    SubjectObservationBinding,
    SubjectRecord,
    SubjectRelationship,
    build_subject_alert_binding,
    build_subject_document_binding,
    build_subject_observation_binding,
)

from rsi_atlas_storage.database import PostgresDatabase, Row


class SubjectConflictError(RuntimeError):
    """Raised when an immutable subject identity conflicts with stored authority."""


class SubjectIntegrityError(RuntimeError):
    """Raised when stored subject authority cannot be trusted."""


class SubjectRelationshipEndpointError(SubjectIntegrityError):
    """Raised when a relationship names a subject outside its workspace authority."""


class SubjectDocumentEndpointError(SubjectIntegrityError):
    """Raised when a subject or active document endpoint is unavailable."""


class SubjectAlertEndpointError(SubjectIntegrityError):
    """Raised when a subject or durable alert endpoint is unavailable."""


class SubjectObservationEndpointError(SubjectIntegrityError):
    """Raised when a subject or durable observation endpoint is unavailable."""


class SubjectRepository:
    """Persist and replay workspace-scoped canonical subject evidence."""

    def __init__(self, database: PostgresDatabase) -> None:
        self._database = database

    def save_subject(self, *, subject: SubjectRecord) -> SubjectRecord:
        record = SubjectRecord.model_validate(subject)
        context = record.context
        with self._database.connect() as connection, connection.cursor() as cursor:
            self._ensure_context(cursor=cursor, context=context)
            cursor.execute(
                """
                INSERT INTO atlas_domain.subject_entities (
                    tenant_id, workspace_id, subject_id, subject_type, created_at
                ) VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (
                    context.tenant_id,
                    context.workspace_id,
                    record.subject_id,
                    record.subject_type.value,
                    record.recorded_at,
                ),
            )
            cursor.execute(
                """
                SELECT subject_type
                FROM atlas_domain.subject_entities
                WHERE tenant_id = %s AND workspace_id = %s AND subject_id = %s
                """,
                (context.tenant_id, context.workspace_id, record.subject_id),
            )
            entity = cursor.fetchone()
            if entity is None:
                raise SubjectIntegrityError("subject entity was not persisted")
            if entity[0] != record.subject_type.value:
                raise SubjectConflictError("immutable subject type cannot be rebound")

            cursor.execute(
                """
                INSERT INTO atlas_domain.subject_records (
                    tenant_id, workspace_id, record_hash, subject_id, subject_type,
                    canonical_name, resolution_decision, valid_from, valid_to,
                    recorded_by_actor_id, registration_trace_id, recorded_at, payload
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (
                    context.tenant_id,
                    context.workspace_id,
                    record.record_hash,
                    record.subject_id,
                    record.subject_type.value,
                    record.canonical_name,
                    record.resolution_decision.value,
                    record.valid_from,
                    record.valid_to,
                    context.actor_id,
                    context.trace_id,
                    record.recorded_at,
                    Jsonb(record.model_dump(mode="json")),
                ),
            )
            cursor.execute(
                """
                SELECT payload
                FROM atlas_domain.subject_records
                WHERE tenant_id = %s AND workspace_id = %s AND record_hash = %s
                """,
                (context.tenant_id, context.workspace_id, record.record_hash),
            )
            stored_row = cursor.fetchone()
            if stored_row is None:
                raise SubjectIntegrityError("subject record was not persisted")
            stored = self._decode_subject(stored_row[0])
            if stored != record:
                raise SubjectConflictError("stored subject record conflicts with submitted content")

            for identity_kind, namespace, normalized_value in self._identity_keys(record):
                cursor.execute(
                    """
                    INSERT INTO atlas_domain.subject_identity_keys (
                        tenant_id, workspace_id, identity_kind, namespace,
                        normalized_value, subject_id, authority_record_hash, recorded_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (
                        context.tenant_id,
                        context.workspace_id,
                        identity_kind,
                        namespace,
                        normalized_value,
                        record.subject_id,
                        record.record_hash,
                        record.recorded_at,
                    ),
                )
                cursor.execute(
                    """
                    SELECT subject_id
                    FROM atlas_domain.subject_identity_keys
                    WHERE tenant_id = %s AND workspace_id = %s
                      AND identity_kind = %s AND namespace = %s AND normalized_value = %s
                    """,
                    (
                        context.tenant_id,
                        context.workspace_id,
                        identity_kind,
                        namespace,
                        normalized_value,
                    ),
                )
                owner = cursor.fetchone()
                if owner is None:
                    raise SubjectIntegrityError("subject identity authority was not persisted")
                if owner[0] != record.subject_id:
                    raise SubjectConflictError("subject identity belongs to another subject")
        return record

    def get_subject(
        self, *, context: ArtifactCommandContext, subject_id: str
    ) -> SubjectRecord | None:
        command = ArtifactCommandContext.model_validate(context)
        row = self._database.fetch_one(
            """
            SELECT payload
            FROM atlas_domain.subject_records
            WHERE tenant_id = %s AND workspace_id = %s AND subject_id = %s
            ORDER BY recorded_at DESC, record_hash DESC
            LIMIT 1
            """,
            (command.tenant_id, command.workspace_id, subject_id),
        )
        return None if row is None else self._decode_subject(row[0])

    def list_subjects(
        self, *, context: ArtifactCommandContext, limit: int = 200
    ) -> list[SubjectRecord]:
        command = ArtifactCommandContext.model_validate(context)
        bound = max(1, min(limit, 200))
        with self._database.connect(autocommit=True) as connection:
            rows = connection.execute(
                """
                WITH latest AS (
                    SELECT DISTINCT ON (subject_id) subject_id, canonical_name, payload
                    FROM atlas_domain.subject_records
                    WHERE tenant_id = %s AND workspace_id = %s
                    ORDER BY subject_id, recorded_at DESC, record_hash DESC
                )
                SELECT payload
                FROM latest
                ORDER BY canonical_name COLLATE "C", subject_id
                LIMIT %s
                """,
                (command.tenant_id, command.workspace_id, bound),
            ).fetchall()
        return [self._decode_subject(row[0]) for row in rows]

    def save_relationship(self, *, relationship: SubjectRelationship) -> SubjectRelationship:
        relation = SubjectRelationship.model_validate(relationship)
        context = relation.context
        try:
            with self._database.connect() as connection, connection.cursor() as cursor:
                self._ensure_context(cursor=cursor, context=context)
                cursor.execute(
                    """
                    INSERT INTO atlas_domain.subject_relationships (
                        tenant_id, workspace_id, relationship_id, source_subject_id,
                        target_subject_id, relationship_type, recorded_by_actor_id,
                        registration_trace_id, recorded_at, payload
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (
                        context.tenant_id,
                        context.workspace_id,
                        relation.relationship_id,
                        relation.source_subject_id,
                        relation.target_subject_id,
                        relation.relationship_type.value,
                        context.actor_id,
                        context.trace_id,
                        relation.recorded_at,
                        Jsonb(relation.model_dump(mode="json")),
                    ),
                )
                cursor.execute(
                    """
                    SELECT payload
                    FROM atlas_domain.subject_relationships
                    WHERE tenant_id = %s AND workspace_id = %s AND relationship_id = %s
                    """,
                    (context.tenant_id, context.workspace_id, relation.relationship_id),
                )
                stored_row = cursor.fetchone()
                if stored_row is None:
                    raise SubjectIntegrityError("subject relationship was not persisted")
                stored = self._decode_relationship(stored_row[0])
                if stored != relation:
                    raise SubjectConflictError(
                        "stored subject relationship conflicts with submitted content"
                    )
        except ForeignKeyViolation as error:
            raise SubjectRelationshipEndpointError(
                "subject relationship endpoint is missing from this workspace"
            ) from error
        return relation

    def list_relationships(
        self,
        *,
        context: ArtifactCommandContext,
        subject_id: str | None = None,
        limit: int = 200,
    ) -> list[SubjectRelationship]:
        command = ArtifactCommandContext.model_validate(context)
        bound = max(1, min(limit, 200))
        if subject_id is None:
            query = """
                SELECT payload
                FROM atlas_domain.subject_relationships
                WHERE tenant_id = %s AND workspace_id = %s
                ORDER BY recorded_at DESC, relationship_id ASC
                LIMIT %s
                """
            parameters: tuple[object, ...] = (command.tenant_id, command.workspace_id, bound)
        else:
            query = """
                SELECT payload
                FROM atlas_domain.subject_relationships
                WHERE tenant_id = %s AND workspace_id = %s
                  AND (source_subject_id = %s OR target_subject_id = %s)
                ORDER BY recorded_at DESC, relationship_id ASC
                LIMIT %s
                """
            parameters = (
                command.tenant_id,
                command.workspace_id,
                subject_id,
                subject_id,
                bound,
            )
        with self._database.connect(autocommit=True) as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [self._decode_relationship(row[0]) for row in rows]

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
        command = ArtifactCommandContext.model_validate(context)
        with self._database.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 1 FROM atlas_domain.subject_entities
                WHERE tenant_id = %s AND workspace_id = %s AND subject_id = %s
                """,
                (command.tenant_id, command.workspace_id, subject_id),
            )
            if cursor.fetchone() is None:
                raise SubjectDocumentEndpointError("subject document endpoint is missing")
            cursor.execute(
                """
                SELECT active.index_version_id, active.publication_id, active.activated_at,
                       jsonb_array_length(chunk_set.manifest #> '{chunk_set,chunks}'),
                       acquisition.request ->> 'original_filename'
                FROM atlas_ingestion.document_retrieval_active AS active
                JOIN atlas_ingestion.retrieval_index_versions AS index_version
                  ON index_version.tenant_id = active.tenant_id
                 AND index_version.workspace_id = active.workspace_id
                 AND index_version.index_version_id = active.index_version_id
                 AND index_version.status = 'active'
                JOIN atlas_ingestion.chunk_set_versions AS chunk_set
                  ON chunk_set.tenant_id = active.tenant_id
                 AND chunk_set.workspace_id = active.workspace_id
                 AND chunk_set.chunk_set_id = active.chunk_set_id
                JOIN atlas_ingestion.canonical_document_versions AS canonical
                  ON canonical.tenant_id = active.tenant_id
                 AND canonical.workspace_id = active.workspace_id
                 AND canonical.document_version_id = active.document_version_id
                JOIN atlas_ingestion.document_acquisitions AS acquisition
                  ON acquisition.tenant_id = canonical.tenant_id
                 AND acquisition.workspace_id = canonical.workspace_id
                 AND acquisition.acquisition_id = canonical.acquisition_id
                WHERE active.tenant_id = %s AND active.workspace_id = %s
                  AND active.document_version_id = %s AND active.chunk_set_id = %s
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    document_version_id,
                    chunk_set_id,
                ),
            )
            publication = cursor.fetchone()
            if publication is None:
                raise SubjectDocumentEndpointError("active subject document is unavailable")
            source_filename = str(publication[4]) if publication[4] is not None else None
            title = _document_title(
                source_filename=source_filename,
                document_version_id=document_version_id,
            )
            activated_at = publication[2]
            if not isinstance(activated_at, datetime):
                raise SubjectIntegrityError("active subject document timestamp is invalid")
            binding = build_subject_document_binding(
                context=command,
                subject_id=subject_id,
                document_version_id=document_version_id,
                chunk_set_id=chunk_set_id,
                index_version_id=publication[0],
                publication_id=str(publication[1]),
                title=title,
                source_filename=source_filename,
                chunk_count=int(publication[3]),
                activated_at=activated_at.astimezone(UTC),
                role=role,
                resolution_confidence=resolution_confidence,
                evidence_refs=evidence_refs,
                recorded_at=recorded_at,
            )
            cursor.execute(
                """
                INSERT INTO atlas_domain.subject_document_bindings (
                    tenant_id, workspace_id, binding_id, subject_id, document_version_id,
                    chunk_set_id, index_version_id, publication_id, role,
                    recorded_by_actor_id, registration_trace_id, recorded_at, payload
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    binding.binding_id,
                    binding.subject_id,
                    binding.document_version_id,
                    binding.chunk_set_id,
                    binding.index_version_id,
                    binding.publication_id,
                    binding.role.value,
                    command.actor_id,
                    command.trace_id,
                    binding.recorded_at,
                    Jsonb(binding.model_dump(mode="json")),
                ),
            )
            cursor.execute(
                """
                SELECT payload FROM atlas_domain.subject_document_bindings
                WHERE tenant_id = %s AND workspace_id = %s AND subject_id = %s
                  AND document_version_id = %s
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    subject_id,
                    document_version_id,
                ),
            )
            stored_row = cursor.fetchone()
            if stored_row is None:
                raise SubjectIntegrityError("subject document binding was not persisted")
            stored = self._decode_document_binding(stored_row[0])
            if stored != binding:
                raise SubjectConflictError("stored subject document binding conflicts")
        return binding

    def list_active_documents(
        self,
        *,
        context: ArtifactCommandContext,
        subject_id: str,
        limit: int = 200,
    ) -> list[SubjectDocumentBinding]:
        command = ArtifactCommandContext.model_validate(context)
        bound = max(1, min(limit, 200))
        with self._database.connect(autocommit=True) as connection:
            rows = connection.execute(
                """
                SELECT binding.payload
                FROM atlas_domain.subject_document_bindings AS binding
                JOIN atlas_ingestion.document_retrieval_active AS active
                  ON active.tenant_id = binding.tenant_id
                 AND active.workspace_id = binding.workspace_id
                 AND active.document_version_id = binding.document_version_id
                 AND active.chunk_set_id = binding.chunk_set_id
                 AND active.index_version_id = binding.index_version_id
                 AND active.publication_id = binding.publication_id
                JOIN atlas_ingestion.retrieval_index_versions AS index_version
                  ON index_version.tenant_id = active.tenant_id
                 AND index_version.workspace_id = active.workspace_id
                 AND index_version.index_version_id = active.index_version_id
                 AND index_version.status = 'active'
                WHERE binding.tenant_id = %s AND binding.workspace_id = %s
                  AND binding.subject_id = %s
                ORDER BY binding.recorded_at DESC, binding.binding_id ASC
                LIMIT %s
                """,
                (command.tenant_id, command.workspace_id, subject_id, bound),
            ).fetchall()
        return [self._decode_document_binding(row[0]) for row in rows]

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
        command = ArtifactCommandContext.model_validate(context)
        with self._database.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 1 FROM atlas_domain.subject_entities
                WHERE tenant_id = %s AND workspace_id = %s AND subject_id = %s
                """,
                (command.tenant_id, command.workspace_id, subject_id),
            )
            if cursor.fetchone() is None:
                raise SubjectAlertEndpointError("subject alert endpoint is missing")
            cursor.execute(
                """
                SELECT payload FROM atlas_monitoring.alerts
                WHERE tenant_id = %s AND workspace_id = %s AND alert_id = %s
                """,
                (command.tenant_id, command.workspace_id, alert_id),
            )
            alert_row = cursor.fetchone()
            if alert_row is None:
                raise SubjectAlertEndpointError("subject alert endpoint is missing")
            alert = self._decode_alert(alert_row[0])
            binding = build_subject_alert_binding(
                context=command,
                subject_id=subject_id,
                alert_id=alert.alert_id,
                source_subject_id=alert.subject_id,
                resolution_confidence=resolution_confidence,
                evidence_refs=evidence_refs,
                recorded_at=recorded_at,
            )
            cursor.execute(
                """
                INSERT INTO atlas_domain.subject_alert_bindings (
                    tenant_id, workspace_id, binding_id, subject_id, alert_id,
                    source_subject_id, recorded_by_actor_id, registration_trace_id,
                    recorded_at, payload
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    binding.binding_id,
                    binding.subject_id,
                    binding.alert_id,
                    binding.source_subject_id,
                    command.actor_id,
                    command.trace_id,
                    binding.recorded_at,
                    Jsonb(binding.model_dump(mode="json")),
                ),
            )
            cursor.execute(
                """
                SELECT payload FROM atlas_domain.subject_alert_bindings
                WHERE tenant_id = %s AND workspace_id = %s
                  AND subject_id = %s AND alert_id = %s
                """,
                (command.tenant_id, command.workspace_id, subject_id, alert_id),
            )
            stored_row = cursor.fetchone()
            if stored_row is None:
                raise SubjectIntegrityError("subject alert binding was not persisted")
            stored = self._decode_alert_binding(stored_row[0])
            if stored != binding:
                raise SubjectConflictError("stored subject alert binding conflicts")
        return binding

    def list_bound_alerts(
        self,
        *,
        context: ArtifactCommandContext,
        subject_id: str,
        limit: int = 200,
    ) -> list[tuple[SubjectAlertBinding, Alert]]:
        command = ArtifactCommandContext.model_validate(context)
        bound = max(1, min(limit, 200))
        with self._database.connect(autocommit=True) as connection:
            rows = connection.execute(
                """
                SELECT binding.payload, alert.payload
                FROM atlas_domain.subject_alert_bindings AS binding
                JOIN atlas_monitoring.alerts AS alert
                  ON alert.tenant_id = binding.tenant_id
                 AND alert.workspace_id = binding.workspace_id
                 AND alert.alert_id = binding.alert_id
                WHERE binding.tenant_id = %s AND binding.workspace_id = %s
                  AND binding.subject_id = %s
                ORDER BY alert.detected_at DESC, binding.binding_id ASC
                LIMIT %s
                """,
                (command.tenant_id, command.workspace_id, subject_id, bound),
            ).fetchall()
        records: list[tuple[SubjectAlertBinding, Alert]] = []
        for row in rows:
            binding = self._decode_alert_binding(row[0])
            alert = self._decode_alert(row[1])
            if (
                binding.alert_id != alert.alert_id
                or binding.source_subject_id != alert.subject_id
                or alert.context.tenant_id != command.tenant_id
                or alert.context.workspace_id != command.workspace_id
            ):
                raise SubjectIntegrityError("subject alert authority is inconsistent")
            records.append((binding, alert))
        return records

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
        command = ArtifactCommandContext.model_validate(context)
        category = SubjectObservationAuthority(authority)
        with self._database.connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 1 FROM atlas_domain.subject_entities
                WHERE tenant_id = %s AND workspace_id = %s AND subject_id = %s
                """,
                (command.tenant_id, command.workspace_id, subject_id),
            )
            if cursor.fetchone() is None:
                raise SubjectObservationEndpointError("subject observation endpoint is missing")
            cursor.execute(
                """
                SELECT payload FROM atlas_observations.observations
                WHERE tenant_id = %s AND workspace_id = %s AND observation_id = %s
                """,
                (command.tenant_id, command.workspace_id, observation_id),
            )
            observation_row = cursor.fetchone()
            if observation_row is None:
                raise SubjectObservationEndpointError("subject observation endpoint is missing")
            observation = self._decode_observation(observation_row[0])
            if source_subject_id not in observation.header.subject_ids:
                raise SubjectObservationEndpointError(
                    "source subject is absent from observation authority"
                )
            allowed_types = {
                SubjectObservationAuthority.MARKET: {"market_tick"},
                SubjectObservationAuthority.CHAIN: {
                    "bitcoin_block",
                    "evm_block",
                    "solana_slot",
                },
                SubjectObservationAuthority.GOVERNANCE: {"governance_proposal"},
                SubjectObservationAuthority.DEVELOPMENT: {"github_release"},
            }
            if observation.header.observation_type.value not in allowed_types[category]:
                raise SubjectObservationEndpointError(
                    "observation type does not match requested authority"
                )
            binding = build_subject_observation_binding(
                context=command,
                subject_id=subject_id,
                authority=category,
                observation_id=observation.header.observation_id,
                observation_type=observation.header.observation_type,
                source_subject_id=source_subject_id,
                resolution_confidence=resolution_confidence,
                evidence_refs=evidence_refs,
                recorded_at=recorded_at,
            )
            cursor.execute(
                """
                INSERT INTO atlas_domain.subject_observation_bindings (
                    tenant_id, workspace_id, binding_id, subject_id, authority,
                    observation_id, observation_type, source_subject_id,
                    recorded_by_actor_id, registration_trace_id, recorded_at, payload
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    binding.binding_id,
                    binding.subject_id,
                    binding.authority.value,
                    binding.observation_id,
                    binding.observation_type.value,
                    binding.source_subject_id,
                    command.actor_id,
                    command.trace_id,
                    binding.recorded_at,
                    Jsonb(binding.model_dump(mode="json")),
                ),
            )
            cursor.execute(
                """
                SELECT payload FROM atlas_domain.subject_observation_bindings
                WHERE tenant_id = %s AND workspace_id = %s
                  AND subject_id = %s AND authority = %s AND observation_id = %s
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    subject_id,
                    category.value,
                    observation_id,
                ),
            )
            stored_row = cursor.fetchone()
            if stored_row is None:
                raise SubjectIntegrityError("subject observation binding was not persisted")
            stored = self._decode_observation_binding(stored_row[0])
            if stored != binding:
                raise SubjectConflictError("stored subject observation binding conflicts")
        return binding

    def list_bound_observations(
        self,
        *,
        context: ArtifactCommandContext,
        subject_id: str,
        authority: SubjectObservationAuthority,
        limit: int = 200,
    ) -> list[tuple[SubjectObservationBinding, Observation]]:
        command = ArtifactCommandContext.model_validate(context)
        category = SubjectObservationAuthority(authority)
        bound = max(1, min(limit, 200))
        with self._database.connect(autocommit=True) as connection:
            rows = connection.execute(
                """
                SELECT binding.payload, observation.payload
                FROM atlas_domain.subject_observation_bindings AS binding
                JOIN atlas_observations.observations AS observation
                  ON observation.tenant_id = binding.tenant_id
                 AND observation.workspace_id = binding.workspace_id
                 AND observation.observation_id = binding.observation_id
                WHERE binding.tenant_id = %s AND binding.workspace_id = %s
                  AND binding.subject_id = %s AND binding.authority = %s
                ORDER BY observation.available_time DESC, binding.binding_id ASC
                LIMIT %s
                """,
                (
                    command.tenant_id,
                    command.workspace_id,
                    subject_id,
                    category.value,
                    bound,
                ),
            ).fetchall()
        records: list[tuple[SubjectObservationBinding, Observation]] = []
        for row in rows:
            binding = self._decode_observation_binding(row[0])
            observation = self._decode_observation(row[1])
            if (
                binding.observation_id != observation.header.observation_id
                or binding.observation_type is not observation.header.observation_type
                or binding.source_subject_id not in observation.header.subject_ids
                or binding.authority is not category
                or observation.context.tenant_id != command.tenant_id
                or observation.context.workspace_id != command.workspace_id
            ):
                raise SubjectIntegrityError("subject observation authority is inconsistent")
            records.append((binding, observation))
        return records

    @staticmethod
    def _decode_subject(payload: object) -> SubjectRecord:
        return SubjectRecord.model_validate_json(dumps(payload, separators=(",", ":")))

    @staticmethod
    def _decode_relationship(payload: object) -> SubjectRelationship:
        return SubjectRelationship.model_validate_json(dumps(payload, separators=(",", ":")))

    @staticmethod
    def _decode_document_binding(payload: object) -> SubjectDocumentBinding:
        return SubjectDocumentBinding.model_validate_json(dumps(payload, separators=(",", ":")))

    @staticmethod
    def _decode_alert_binding(payload: object) -> SubjectAlertBinding:
        return SubjectAlertBinding.model_validate_json(dumps(payload, separators=(",", ":")))

    @staticmethod
    def _decode_alert(payload: object) -> Alert:
        return Alert.model_validate_json(dumps(payload, separators=(",", ":")))

    @staticmethod
    def _decode_observation_binding(payload: object) -> SubjectObservationBinding:
        return SubjectObservationBinding.model_validate_json(dumps(payload, separators=(",", ":")))

    @staticmethod
    def _decode_observation(payload: object) -> Observation:
        return Observation.model_validate_json(dumps(payload, separators=(",", ":")))

    @staticmethod
    def _identity_keys(record: SubjectRecord) -> Iterable[tuple[str, str, str]]:
        yield ("name", "", record.canonical_name.casefold())
        for alias in record.aliases:
            yield ("name", "", alias.casefold())
        for external_identifier in record.external_identifiers:
            yield ("external", external_identifier.namespace, external_identifier.value)
        for chain_identifier in record.chain_identifiers:
            yield (
                "chain",
                f"{chain_identifier.family}:{chain_identifier.network}",
                chain_identifier.identifier,
            )

    @staticmethod
    def _ensure_context(*, cursor: Cursor[Row], context: ArtifactCommandContext) -> None:
        command = ArtifactCommandContext.model_validate(context)
        cursor.execute(
            "INSERT INTO atlas_core.tenants (id) VALUES (%s) ON CONFLICT DO NOTHING",
            (command.tenant_id,),
        )
        cursor.execute(
            "SELECT tenant_id FROM atlas_core.workspaces WHERE id = %s",
            (command.workspace_id,),
        )
        workspace = cursor.fetchone()
        if workspace is not None and workspace[0] != command.tenant_id:
            raise PermissionError("workspace belongs to another tenant")
        cursor.execute(
            """
            INSERT INTO atlas_core.workspaces (id, tenant_id)
            VALUES (%s, %s) ON CONFLICT DO NOTHING
            """,
            (command.workspace_id, command.tenant_id),
        )
        cursor.execute("SELECT tenant_id FROM atlas_core.actors WHERE id = %s", (command.actor_id,))
        actor = cursor.fetchone()
        if actor is not None and actor[0] != command.tenant_id:
            raise PermissionError("actor belongs to another tenant")
        cursor.execute(
            """
            INSERT INTO atlas_core.actors (id, tenant_id)
            VALUES (%s, %s) ON CONFLICT DO NOTHING
            """,
            (command.actor_id, command.tenant_id),
        )


def _document_title(*, source_filename: str | None, document_version_id: str) -> str:
    if source_filename is not None:
        stem = PurePath(source_filename).stem.strip()
        if stem:
            return stem[:200]
    return f"Published document {document_version_id[-12:]}"


__all__ = [
    "SubjectAlertEndpointError",
    "SubjectConflictError",
    "SubjectDocumentEndpointError",
    "SubjectIntegrityError",
    "SubjectObservationEndpointError",
    "SubjectRelationshipEndpointError",
    "SubjectRepository",
]
