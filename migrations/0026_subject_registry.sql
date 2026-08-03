-- Canonical subject authority and evidenced relationships for protocol/asset workspaces.

CREATE SCHEMA IF NOT EXISTS atlas_domain;

CREATE TABLE atlas_domain.subject_entities (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    subject_id text NOT NULL CHECK (subject_id ~ '^subject:[0-9a-f]{32}$'),
    subject_type text NOT NULL CHECK (subject_type IN (
        'protocol', 'crypto_asset', 'blockchain_network', 'organization',
        'governance_system', 'smart_contract', 'solana_program', 'bitcoin_entity',
        'wallet_or_treasury', 'exchange', 'repository', 'market'
    )),
    created_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, workspace_id, subject_id),
    FOREIGN KEY (tenant_id, workspace_id)
        REFERENCES atlas_core.workspaces(tenant_id, id)
);

CREATE TABLE atlas_domain.subject_records (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    record_hash text NOT NULL CHECK (record_hash ~ '^sha256:[0-9a-f]{64}$'),
    subject_id text NOT NULL CHECK (subject_id ~ '^subject:[0-9a-f]{32}$'),
    subject_type text NOT NULL,
    canonical_name text NOT NULL CHECK (
        length(canonical_name) BETWEEN 1 AND 200
        AND canonical_name = btrim(canonical_name)
    ),
    resolution_decision text NOT NULL CHECK (resolution_decision IN (
        'auto_resolved', 'analyst_confirmed', 'ambiguous', 'rejected', 'superseded'
    )),
    valid_from timestamptz NOT NULL,
    valid_to timestamptz,
    recorded_by_actor_id uuid NOT NULL,
    registration_trace_id uuid NOT NULL,
    recorded_at timestamptz NOT NULL,
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    PRIMARY KEY (tenant_id, workspace_id, record_hash),
    FOREIGN KEY (tenant_id, workspace_id, subject_id)
        REFERENCES atlas_domain.subject_entities(tenant_id, workspace_id, subject_id),
    FOREIGN KEY (tenant_id, recorded_by_actor_id)
        REFERENCES atlas_core.actors(tenant_id, id),
    CHECK (valid_to IS NULL OR valid_to >= valid_from),
    CHECK (payload ->> 'record_hash' = record_hash),
    CHECK (payload ->> 'subject_id' = subject_id),
    CHECK (payload ->> 'subject_type' = subject_type),
    CHECK (payload ->> 'canonical_name' = canonical_name),
    CHECK (payload ->> 'resolution_decision' = resolution_decision),
    CHECK ((payload -> 'context' ->> 'tenant_id')::uuid = tenant_id),
    CHECK ((payload -> 'context' ->> 'workspace_id')::uuid = workspace_id),
    CHECK ((payload -> 'context' ->> 'actor_id')::uuid = recorded_by_actor_id),
    CHECK ((payload -> 'context' ->> 'trace_id')::uuid = registration_trace_id)
);

CREATE TABLE atlas_domain.subject_identity_keys (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    identity_kind text NOT NULL CHECK (identity_kind IN ('name', 'external', 'chain')),
    namespace text NOT NULL CHECK (length(namespace) <= 128),
    normalized_value text NOT NULL CHECK (
        length(normalized_value) BETWEEN 1 AND 256
        AND normalized_value = btrim(normalized_value)
    ),
    subject_id text NOT NULL CHECK (subject_id ~ '^subject:[0-9a-f]{32}$'),
    authority_record_hash text NOT NULL CHECK (authority_record_hash ~ '^sha256:[0-9a-f]{64}$'),
    recorded_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, workspace_id, identity_kind, namespace, normalized_value),
    FOREIGN KEY (tenant_id, workspace_id, subject_id)
        REFERENCES atlas_domain.subject_entities(tenant_id, workspace_id, subject_id),
    FOREIGN KEY (tenant_id, workspace_id, authority_record_hash)
        REFERENCES atlas_domain.subject_records(tenant_id, workspace_id, record_hash)
);

CREATE TABLE atlas_domain.subject_relationships (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    relationship_id text NOT NULL CHECK (relationship_id ~ '^subjectrel:[0-9a-f]{64}$'),
    source_subject_id text NOT NULL CHECK (source_subject_id ~ '^subject:[0-9a-f]{32}$'),
    target_subject_id text NOT NULL CHECK (target_subject_id ~ '^subject:[0-9a-f]{32}$'),
    relationship_type text NOT NULL CHECK (relationship_type IN (
        'operates_on', 'issues', 'governed_by', 'developed_in', 'deployed_as',
        'controlled_by', 'audited_in', 'competes_with'
    )),
    recorded_by_actor_id uuid NOT NULL,
    registration_trace_id uuid NOT NULL,
    recorded_at timestamptz NOT NULL,
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    PRIMARY KEY (tenant_id, workspace_id, relationship_id),
    FOREIGN KEY (tenant_id, workspace_id, source_subject_id)
        REFERENCES atlas_domain.subject_entities(tenant_id, workspace_id, subject_id),
    FOREIGN KEY (tenant_id, workspace_id, target_subject_id)
        REFERENCES atlas_domain.subject_entities(tenant_id, workspace_id, subject_id),
    FOREIGN KEY (tenant_id, recorded_by_actor_id)
        REFERENCES atlas_core.actors(tenant_id, id),
    CHECK (source_subject_id <> target_subject_id),
    CHECK (payload ->> 'relationship_id' = relationship_id),
    CHECK (payload ->> 'source_subject_id' = source_subject_id),
    CHECK (payload ->> 'target_subject_id' = target_subject_id),
    CHECK (payload ->> 'relationship_type' = relationship_type),
    CHECK ((payload -> 'context' ->> 'tenant_id')::uuid = tenant_id),
    CHECK ((payload -> 'context' ->> 'workspace_id')::uuid = workspace_id),
    CHECK ((payload -> 'context' ->> 'actor_id')::uuid = recorded_by_actor_id),
    CHECK ((payload -> 'context' ->> 'trace_id')::uuid = registration_trace_id)
);

CREATE INDEX subject_records_latest
ON atlas_domain.subject_records (
    tenant_id, workspace_id, subject_id, recorded_at DESC, record_hash DESC
);

CREATE INDEX subject_relationships_source
ON atlas_domain.subject_relationships (
    tenant_id, workspace_id, source_subject_id, recorded_at DESC
);

CREATE INDEX subject_relationships_target
ON atlas_domain.subject_relationships (
    tenant_id, workspace_id, target_subject_id, recorded_at DESC
);

CREATE OR REPLACE FUNCTION atlas_domain.reject_domain_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'subject authority is append-only'
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER subject_entities_are_append_only
BEFORE UPDATE OR DELETE ON atlas_domain.subject_entities
FOR EACH ROW EXECUTE FUNCTION atlas_domain.reject_domain_mutation();
CREATE TRIGGER subject_entities_reject_truncate
BEFORE TRUNCATE ON atlas_domain.subject_entities
FOR EACH STATEMENT EXECUTE FUNCTION atlas_domain.reject_domain_mutation();

CREATE TRIGGER subject_records_are_append_only
BEFORE UPDATE OR DELETE ON atlas_domain.subject_records
FOR EACH ROW EXECUTE FUNCTION atlas_domain.reject_domain_mutation();
CREATE TRIGGER subject_records_reject_truncate
BEFORE TRUNCATE ON atlas_domain.subject_records
FOR EACH STATEMENT EXECUTE FUNCTION atlas_domain.reject_domain_mutation();

CREATE TRIGGER subject_identity_keys_are_append_only
BEFORE UPDATE OR DELETE ON atlas_domain.subject_identity_keys
FOR EACH ROW EXECUTE FUNCTION atlas_domain.reject_domain_mutation();
CREATE TRIGGER subject_identity_keys_reject_truncate
BEFORE TRUNCATE ON atlas_domain.subject_identity_keys
FOR EACH STATEMENT EXECUTE FUNCTION atlas_domain.reject_domain_mutation();

CREATE TRIGGER subject_relationships_are_append_only
BEFORE UPDATE OR DELETE ON atlas_domain.subject_relationships
FOR EACH ROW EXECUTE FUNCTION atlas_domain.reject_domain_mutation();
CREATE TRIGGER subject_relationships_reject_truncate
BEFORE TRUNCATE ON atlas_domain.subject_relationships
FOR EACH STATEMENT EXECUTE FUNCTION atlas_domain.reject_domain_mutation();
