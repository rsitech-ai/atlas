-- Persist deterministic repair revalidation and bind round two to round one.

CREATE TABLE atlas_research.report_repair_revalidations (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    revalidation_id text NOT NULL
        CHECK (revalidation_id ~ '^report-repair-revalidation:[0-9a-f]{64}$'),
    task_id text NOT NULL CHECK (task_id ~ '^report-repair:[0-9a-f]{64}$'),
    assessment_id text NOT NULL
        CHECK (assessment_id ~ '^report-repair-assessment:[0-9a-f]{64}$'),
    candidate_report_id text NOT NULL CHECK (candidate_report_id ~ '^report:[0-9a-f]{64}$'),
    candidate_content_hash char(64) NOT NULL
        CHECK (candidate_content_hash ~ '^[0-9a-f]{64}$'),
    round_number integer NOT NULL CHECK (round_number BETWEEN 1 AND 2),
    numerical_validation_id text
        CHECK (
            numerical_validation_id IS NULL
            OR numerical_validation_id ~ '^report-numerical-validation:[0-9a-f]{64}$'
        ),
    citation_validation_id text
        CHECK (
            citation_validation_id IS NULL
            OR citation_validation_id ~ '^citation-dependency-validation:[0-9a-f]{64}$'
        ),
    lineage_validation_id text
        CHECK (
            lineage_validation_id IS NULL
            OR lineage_validation_id ~ '^report-lineage-validation:[0-9a-f]{64}$'
        ),
    outcome text NOT NULL CHECK (outcome IN ('passed', 'failed')),
    next_action text NOT NULL CHECK (
        next_action IN (
            'start_second_repair',
            'review_repaired_report',
            'review_repeated_failure'
        )
    ),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    evaluated_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, workspace_id, revalidation_id),
    UNIQUE (tenant_id, workspace_id, task_id, assessment_id),
    FOREIGN KEY (tenant_id, workspace_id, task_id)
        REFERENCES atlas_research.report_repair_tasks(tenant_id, workspace_id, task_id),
    FOREIGN KEY (tenant_id, workspace_id, assessment_id)
        REFERENCES atlas_research.report_repair_assessments(
            tenant_id, workspace_id, assessment_id
        ),
    FOREIGN KEY (tenant_id, workspace_id, candidate_report_id)
        REFERENCES atlas_research.report_drafts(tenant_id, workspace_id, report_id),
    FOREIGN KEY (tenant_id, workspace_id, numerical_validation_id)
        REFERENCES atlas_research.report_numerical_validations(
            tenant_id, workspace_id, validation_id
        ),
    FOREIGN KEY (tenant_id, workspace_id, citation_validation_id)
        REFERENCES atlas_research.report_citation_validations(
            tenant_id, workspace_id, validation_id
        ),
    FOREIGN KEY (tenant_id, workspace_id, lineage_validation_id)
        REFERENCES atlas_research.report_lineage_validations(
            tenant_id, workspace_id, validation_id
        ),
    CHECK (
        (
            outcome = 'passed'
            AND next_action = 'review_repaired_report'
            AND numerical_validation_id IS NOT NULL
            AND citation_validation_id IS NOT NULL
            AND lineage_validation_id IS NOT NULL
        )
        OR (
            outcome = 'failed'
            AND round_number = 1
            AND next_action = 'start_second_repair'
        )
        OR (
            outcome = 'failed'
            AND round_number = 2
            AND next_action = 'review_repeated_failure'
        )
    ),
    CHECK (
        citation_validation_id IS NULL OR numerical_validation_id IS NOT NULL
    ),
    CHECK (
        lineage_validation_id IS NULL
        OR (numerical_validation_id IS NOT NULL AND citation_validation_id IS NOT NULL)
    )
);

ALTER TABLE atlas_research.report_repair_tasks
    ADD COLUMN prior_revalidation_id text
        CHECK (
            prior_revalidation_id IS NULL
            OR prior_revalidation_id ~ '^report-repair-revalidation:[0-9a-f]{64}$'
        ),
    ADD CONSTRAINT report_repair_task_round_chain CHECK (
        (round_number = 1 AND prior_revalidation_id IS NULL)
        OR (round_number = 2 AND prior_revalidation_id IS NOT NULL)
    ),
    ADD CONSTRAINT report_repair_task_prior_revalidation_fk
        FOREIGN KEY (tenant_id, workspace_id, prior_revalidation_id)
        REFERENCES atlas_research.report_repair_revalidations(
            tenant_id, workspace_id, revalidation_id
        );

CREATE TRIGGER report_repair_revalidations_are_append_only
BEFORE UPDATE OR DELETE ON atlas_research.report_repair_revalidations
FOR EACH ROW EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER report_repair_revalidations_reject_truncate
BEFORE TRUNCATE ON atlas_research.report_repair_revalidations
FOR EACH STATEMENT EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();
