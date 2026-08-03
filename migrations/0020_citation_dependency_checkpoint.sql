-- Persist exact citation-source replay and require it before sentence lineage/review.

CREATE TABLE atlas_research.report_citation_validations (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    validation_id text NOT NULL
        CHECK (validation_id ~ '^citation-dependency-validation:[0-9a-f]{64}$'),
    report_id text NOT NULL CHECK (report_id ~ '^report:[0-9a-f]{64}$'),
    run_id text NOT NULL CHECK (run_id ~ '^retrievalrun:[0-9a-f]{64}$'),
    report_content_hash char(64) NOT NULL
        CHECK (report_content_hash ~ '^[0-9a-f]{64}$'),
    retrieval_snapshot_hash char(64) NOT NULL
        CHECK (retrieval_snapshot_hash ~ '^[0-9a-f]{64}$'),
    validation_hash char(64) NOT NULL
        CHECK (validation_hash ~ '^[0-9a-f]{64}$'),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    validated_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, workspace_id, validation_id),
    UNIQUE (tenant_id, workspace_id, report_id),
    FOREIGN KEY (tenant_id, workspace_id, report_id)
        REFERENCES atlas_research.report_drafts(tenant_id, workspace_id, report_id),
    FOREIGN KEY (tenant_id, workspace_id, run_id)
        REFERENCES atlas_research.research_runs(tenant_id, workspace_id, run_id),
    CHECK (validation_id = 'citation-dependency-validation:' || validation_hash)
);

CREATE TABLE atlas_research.report_citation_dependencies (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    validation_id text NOT NULL,
    dependency_id text NOT NULL
        CHECK (dependency_id ~ '^citation-dependency:[0-9a-f]{64}$'),
    citation_id text NOT NULL CHECK (citation_id ~ '^citation:[0-9a-f]{64}$'),
    ordinal integer NOT NULL CHECK (ordinal >= 0),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    PRIMARY KEY (tenant_id, workspace_id, validation_id, dependency_id),
    UNIQUE (tenant_id, workspace_id, validation_id, citation_id),
    UNIQUE (tenant_id, workspace_id, validation_id, ordinal),
    FOREIGN KEY (tenant_id, workspace_id, validation_id)
        REFERENCES atlas_research.report_citation_validations(
            tenant_id, workspace_id, validation_id
        )
);

CREATE TRIGGER report_citation_validations_are_append_only
BEFORE UPDATE OR DELETE ON atlas_research.report_citation_validations
FOR EACH ROW EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER report_citation_validations_reject_truncate
BEFORE TRUNCATE ON atlas_research.report_citation_validations
FOR EACH STATEMENT EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER report_citation_dependencies_are_append_only
BEFORE UPDATE OR DELETE ON atlas_research.report_citation_dependencies
FOR EACH ROW EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER report_citation_dependencies_reject_truncate
BEFORE TRUNCATE ON atlas_research.report_citation_dependencies
FOR EACH STATEMENT EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

ALTER TABLE atlas_research.research_workflow_attempts
    ADD COLUMN citation_validation_id text
        CHECK (
            citation_validation_id IS NULL
            OR citation_validation_id ~ '^citation-dependency-validation:[0-9a-f]{64}$'
        ),
    ADD COLUMN citation_validation_payload jsonb
        CHECK (
            citation_validation_payload IS NULL
            OR jsonb_typeof(citation_validation_payload) = 'object'
        );

ALTER TABLE atlas_research.research_workflow_attempts
    DROP CONSTRAINT research_workflow_attempts_step_check,
    DROP CONSTRAINT research_workflow_numerical_checkpoint_complete,
    DROP CONSTRAINT research_workflow_lineage_checkpoint_complete;

ALTER TABLE atlas_research.research_workflow_attempts
    ADD CONSTRAINT research_workflow_citation_validation_fk
    FOREIGN KEY (tenant_id, workspace_id, citation_validation_id)
    REFERENCES atlas_research.report_citation_validations(
        tenant_id, workspace_id, validation_id
    );

ALTER TABLE atlas_research.research_workflow_attempts
    ADD CONSTRAINT research_workflow_attempts_step_check CHECK (
        step IN (
            'planned',
            'retrieved',
            'specialist_done',
            'drafted',
            'numerically_validated',
            'citations_validated',
            'lineage_validated',
            'awaiting_human',
            'completed',
            'aborted'
        )
    );

-- Legacy lineage/review states predate deterministic source replay. Reopen at
-- their last proven numerical checkpoint without mutating reports or decisions.
UPDATE atlas_research.research_workflow_attempts
SET step = 'numerically_validated',
    detail = 'citation dependency revalidation required',
    lineage_validation_id = NULL,
    lineage_validation_payload = NULL,
    checkpoint = jsonb_set(
        jsonb_set(
            checkpoint - 'lineage_validation_id',
            '{step}',
            '"numerically_validated"'::jsonb,
            true
        ),
        '{detail}',
        '"citation dependency revalidation required"'::jsonb,
        true
    ),
    updated_at = clock_timestamp()
WHERE step IN ('lineage_validated', 'awaiting_human', 'completed');

ALTER TABLE atlas_research.research_workflow_attempts
    ADD CONSTRAINT research_workflow_numerical_checkpoint_complete CHECK (
        (
            step IN (
                'numerically_validated',
                'citations_validated',
                'lineage_validated',
                'awaiting_human',
                'completed'
            )
            AND numerical_validation_id IS NOT NULL
            AND numerical_validation_payload IS NOT NULL
            AND numerical_validation_payload ->> 'validation_id' = numerical_validation_id
            AND numerical_validation_payload ->> 'report_id' = report_id
        )
        OR (
            step NOT IN (
                'numerically_validated',
                'citations_validated',
                'lineage_validated',
                'awaiting_human',
                'completed'
            )
            AND numerical_validation_id IS NULL
            AND numerical_validation_payload IS NULL
        )
    ),
    ADD CONSTRAINT research_workflow_citation_checkpoint_complete CHECK (
        (
            step IN (
                'citations_validated',
                'lineage_validated',
                'awaiting_human',
                'completed'
            )
            AND citation_validation_id IS NOT NULL
            AND citation_validation_payload IS NOT NULL
            AND citation_validation_payload ->> 'validation_id' = citation_validation_id
            AND citation_validation_payload ->> 'report_id' = report_id
            AND citation_validation_payload ->> 'run_id' = run_id
        )
        OR (
            step NOT IN (
                'citations_validated',
                'lineage_validated',
                'awaiting_human',
                'completed'
            )
            AND citation_validation_id IS NULL
            AND citation_validation_payload IS NULL
        )
    ),
    ADD CONSTRAINT research_workflow_lineage_checkpoint_complete CHECK (
        (
            step IN ('lineage_validated', 'awaiting_human', 'completed')
            AND lineage_validation_id IS NOT NULL
            AND lineage_validation_payload IS NOT NULL
            AND lineage_validation_payload ->> 'validation_id' = lineage_validation_id
            AND lineage_validation_payload ->> 'report_id' = report_id
            AND lineage_validation_payload ->> 'numerical_validation_id'
                = numerical_validation_id
        )
        OR (
            step NOT IN ('lineage_validated', 'awaiting_human', 'completed')
            AND lineage_validation_id IS NULL
            AND lineage_validation_payload IS NULL
        )
    );
