-- Bind evidence-changing report repairs to one immutable expanded retrieval run.

CREATE TABLE atlas_research.report_repair_retrieval_expansions (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    expansion_id text NOT NULL
        CHECK (expansion_id ~ '^report-repair-retrieval:[0-9a-f]{64}$'),
    task_id text NOT NULL CHECK (task_id ~ '^report-repair:[0-9a-f]{64}$'),
    original_report_id text NOT NULL CHECK (original_report_id ~ '^report:[0-9a-f]{64}$'),
    original_run_id text NOT NULL CHECK (original_run_id ~ '^retrievalrun:[0-9a-f]{64}$'),
    original_snapshot_hash char(64) NOT NULL
        CHECK (original_snapshot_hash ~ '^[0-9a-f]{64}$'),
    expanded_query_hash char(64) NOT NULL
        CHECK (expanded_query_hash ~ '^[0-9a-f]{64}$'),
    expanded_run_id text NOT NULL CHECK (expanded_run_id ~ '^retrievalrun:[0-9a-f]{64}$'),
    expanded_snapshot_hash char(64) NOT NULL
        CHECK (expanded_snapshot_hash ~ '^[0-9a-f]{64}$'),
    strategy text NOT NULL CHECK (
        strategy IN (
            'exact_citation_search',
            'contradiction_probe',
            'freshness_refresh',
            'entity_resolution_probe'
        )
    ),
    outcome text NOT NULL CHECK (outcome IN ('packet', 'abstain')),
    packet_id text CHECK (
        packet_id IS NULL OR packet_id ~ '^evidencepacket:[0-9a-f]{64}$'
    ),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    created_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, workspace_id, expansion_id),
    UNIQUE (tenant_id, workspace_id, task_id),
    FOREIGN KEY (tenant_id, workspace_id, task_id)
        REFERENCES atlas_research.report_repair_tasks(tenant_id, workspace_id, task_id),
    FOREIGN KEY (tenant_id, workspace_id, original_report_id)
        REFERENCES atlas_research.report_drafts(tenant_id, workspace_id, report_id),
    FOREIGN KEY (tenant_id, workspace_id, original_run_id)
        REFERENCES atlas_research.research_runs(tenant_id, workspace_id, run_id),
    FOREIGN KEY (tenant_id, workspace_id, expanded_run_id)
        REFERENCES atlas_research.research_runs(tenant_id, workspace_id, run_id),
    CHECK (original_run_id <> expanded_run_id),
    CHECK ((outcome = 'packet') = (packet_id IS NOT NULL))
);

CREATE TRIGGER report_repair_retrieval_expansions_are_append_only
BEFORE UPDATE OR DELETE ON atlas_research.report_repair_retrieval_expansions
FOR EACH ROW EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER report_repair_retrieval_expansions_reject_truncate
BEFORE TRUNCATE ON atlas_research.report_repair_retrieval_expansions
FOR EACH STATEMENT EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();
