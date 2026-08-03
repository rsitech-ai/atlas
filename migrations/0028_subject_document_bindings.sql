-- Immutable analyst-confirmed bindings from canonical subjects to exact active evidence.

CREATE TABLE atlas_domain.subject_document_bindings (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    binding_id text NOT NULL CHECK (binding_id ~ '^subjectdoc:[0-9a-f]{64}$'),
    subject_id text NOT NULL CHECK (subject_id ~ '^subject:[0-9a-f]{32}$'),
    document_version_id text NOT NULL CHECK (document_version_id ~ '^canonical:[0-9a-f]{64}$'),
    chunk_set_id text NOT NULL CHECK (chunk_set_id ~ '^chunkset:[0-9a-f]{64}$'),
    index_version_id uuid NOT NULL,
    publication_id text NOT NULL CHECK (publication_id ~ '^publication:[0-9a-f]{64}$'),
    role text NOT NULL CHECK (role IN ('primary', 'supporting', 'mention')),
    recorded_by_actor_id uuid NOT NULL,
    registration_trace_id uuid NOT NULL,
    recorded_at timestamptz NOT NULL,
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    PRIMARY KEY (tenant_id, workspace_id, binding_id),
    UNIQUE (tenant_id, workspace_id, subject_id, document_version_id, chunk_set_id),
    FOREIGN KEY (tenant_id, workspace_id, subject_id)
        REFERENCES atlas_domain.subject_entities(tenant_id, workspace_id, subject_id),
    FOREIGN KEY (tenant_id, workspace_id, document_version_id)
        REFERENCES atlas_ingestion.canonical_document_versions(
            tenant_id, workspace_id, document_version_id
        ),
    FOREIGN KEY (tenant_id, workspace_id, index_version_id)
        REFERENCES atlas_ingestion.retrieval_index_versions(
            tenant_id, workspace_id, index_version_id
        ),
    FOREIGN KEY (tenant_id, recorded_by_actor_id)
        REFERENCES atlas_core.actors(tenant_id, id),
    CHECK (payload ->> 'binding_id' = binding_id),
    CHECK (payload ->> 'subject_id' = subject_id),
    CHECK (payload ->> 'document_version_id' = document_version_id),
    CHECK (payload ->> 'chunk_set_id' = chunk_set_id),
    CHECK ((payload ->> 'index_version_id')::uuid = index_version_id),
    CHECK (payload ->> 'publication_id' = publication_id),
    CHECK (payload ->> 'role' = role),
    CHECK ((payload -> 'context' ->> 'tenant_id')::uuid = tenant_id),
    CHECK ((payload -> 'context' ->> 'workspace_id')::uuid = workspace_id),
    CHECK ((payload -> 'context' ->> 'actor_id')::uuid = recorded_by_actor_id),
    CHECK ((payload -> 'context' ->> 'trace_id')::uuid = registration_trace_id)
);

CREATE INDEX subject_document_bindings_subject
ON atlas_domain.subject_document_bindings (
    tenant_id, workspace_id, subject_id, recorded_at DESC
);

CREATE TRIGGER subject_document_bindings_are_append_only
BEFORE UPDATE OR DELETE ON atlas_domain.subject_document_bindings
FOR EACH ROW EXECUTE FUNCTION atlas_domain.reject_domain_mutation();

CREATE TRIGGER subject_document_bindings_reject_truncate
BEFORE TRUNCATE ON atlas_domain.subject_document_bindings
FOR EACH STATEMENT EXECUTE FUNCTION atlas_domain.reject_domain_mutation();
