-- Persist bounded report repair tasks and structural candidate assessments append-only.

CREATE TABLE atlas_research.report_repair_tasks (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    task_id text NOT NULL CHECK (task_id ~ '^report-repair:[0-9a-f]{64}$'),
    original_report_id text NOT NULL CHECK (original_report_id ~ '^report:[0-9a-f]{64}$'),
    original_content_hash char(64) NOT NULL
        CHECK (original_content_hash ~ '^[0-9a-f]{64}$'),
    round_number integer NOT NULL CHECK (round_number BETWEEN 1 AND 2),
    failure_kind text NOT NULL CHECK (
        failure_kind IN (
            'missing_citation',
            'overstrong_wording',
            'numerical_mismatch',
            'unsupported_claim',
            'missing_contradiction',
            'stale_evidence',
            'entity_mismatch'
        )
    ),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    created_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, workspace_id, task_id),
    FOREIGN KEY (tenant_id, workspace_id, original_report_id)
        REFERENCES atlas_research.report_drafts(tenant_id, workspace_id, report_id)
);

CREATE TABLE atlas_research.report_repair_assessments (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    assessment_id text NOT NULL
        CHECK (assessment_id ~ '^report-repair-assessment:[0-9a-f]{64}$'),
    task_id text NOT NULL CHECK (task_id ~ '^report-repair:[0-9a-f]{64}$'),
    candidate_report_id text NOT NULL CHECK (candidate_report_id ~ '^report:[0-9a-f]{64}$'),
    candidate_content_hash char(64) NOT NULL
        CHECK (candidate_content_hash ~ '^[0-9a-f]{64}$'),
    disposition text NOT NULL CHECK (disposition = 'requires_full_revalidation'),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    evaluated_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, workspace_id, assessment_id),
    UNIQUE (tenant_id, workspace_id, task_id, candidate_report_id),
    FOREIGN KEY (tenant_id, workspace_id, task_id)
        REFERENCES atlas_research.report_repair_tasks(tenant_id, workspace_id, task_id),
    FOREIGN KEY (tenant_id, workspace_id, candidate_report_id)
        REFERENCES atlas_research.report_drafts(tenant_id, workspace_id, report_id)
);

CREATE TRIGGER report_repair_tasks_are_append_only
BEFORE UPDATE OR DELETE ON atlas_research.report_repair_tasks
FOR EACH ROW EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER report_repair_tasks_reject_truncate
BEFORE TRUNCATE ON atlas_research.report_repair_tasks
FOR EACH STATEMENT EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER report_repair_assessments_are_append_only
BEFORE UPDATE OR DELETE ON atlas_research.report_repair_assessments
FOR EACH ROW EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER report_repair_assessments_reject_truncate
BEFORE TRUNCATE ON atlas_research.report_repair_assessments
FOR EACH STATEMENT EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();
