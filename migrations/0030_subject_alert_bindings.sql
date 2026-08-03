-- Immutable analyst-confirmed bindings from canonical subjects to durable monitoring alerts.

CREATE TABLE atlas_domain.subject_alert_bindings (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    binding_id text NOT NULL CHECK (binding_id ~ '^subjectalert:[0-9a-f]{64}$'),
    subject_id text NOT NULL CHECK (subject_id ~ '^subject:[0-9a-f]{32}$'),
    alert_id text NOT NULL CHECK (alert_id ~ '^alert:[0-9a-f]{64}$'),
    source_subject_id text NOT NULL CHECK (
        source_subject_id ~ '^[a-z0-9][a-z0-9:_./-]{0,127}$'
    ),
    recorded_by_actor_id uuid NOT NULL,
    registration_trace_id uuid NOT NULL,
    recorded_at timestamptz NOT NULL,
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    PRIMARY KEY (tenant_id, workspace_id, binding_id),
    UNIQUE (tenant_id, workspace_id, subject_id, alert_id),
    FOREIGN KEY (tenant_id, workspace_id, subject_id)
        REFERENCES atlas_domain.subject_entities(tenant_id, workspace_id, subject_id),
    FOREIGN KEY (tenant_id, workspace_id, alert_id)
        REFERENCES atlas_monitoring.alerts(tenant_id, workspace_id, alert_id),
    FOREIGN KEY (tenant_id, recorded_by_actor_id)
        REFERENCES atlas_core.actors(tenant_id, id),
    CHECK (payload ->> 'binding_id' = binding_id),
    CHECK (payload ->> 'subject_id' = subject_id),
    CHECK (payload ->> 'alert_id' = alert_id),
    CHECK (payload ->> 'source_subject_id' = source_subject_id),
    CHECK ((payload -> 'context' ->> 'tenant_id')::uuid = tenant_id),
    CHECK ((payload -> 'context' ->> 'workspace_id')::uuid = workspace_id),
    CHECK ((payload -> 'context' ->> 'actor_id')::uuid = recorded_by_actor_id),
    CHECK ((payload -> 'context' ->> 'trace_id')::uuid = registration_trace_id)
);

CREATE INDEX subject_alert_bindings_subject
ON atlas_domain.subject_alert_bindings (
    tenant_id, workspace_id, subject_id, recorded_at DESC
);

CREATE TRIGGER subject_alert_bindings_are_append_only
BEFORE UPDATE OR DELETE ON atlas_domain.subject_alert_bindings
FOR EACH ROW EXECUTE FUNCTION atlas_domain.reject_domain_mutation();

CREATE TRIGGER subject_alert_bindings_reject_truncate
BEFORE TRUNCATE ON atlas_domain.subject_alert_bindings
FOR EACH STATEMENT EXECUTE FUNCTION atlas_domain.reject_domain_mutation();
