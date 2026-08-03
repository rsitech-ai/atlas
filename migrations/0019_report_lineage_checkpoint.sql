-- Persist complete sentence lineage append-only and require it before human review.

CREATE TABLE atlas_research.report_lineage_validations (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    validation_id text NOT NULL
        CHECK (validation_id ~ '^report-lineage-validation:[0-9a-f]{64}$'),
    report_id text NOT NULL CHECK (report_id ~ '^report:[0-9a-f]{64}$'),
    report_content_hash char(64) NOT NULL
        CHECK (report_content_hash ~ '^[0-9a-f]{64}$'),
    numerical_validation_id text NOT NULL
        CHECK (numerical_validation_id ~ '^report-numerical-validation:[0-9a-f]{64}$'),
    validation_hash char(64) NOT NULL
        CHECK (validation_hash ~ '^[0-9a-f]{64}$'),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    validated_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, workspace_id, validation_id),
    UNIQUE (tenant_id, workspace_id, report_id),
    FOREIGN KEY (tenant_id, workspace_id, report_id)
        REFERENCES atlas_research.report_drafts(tenant_id, workspace_id, report_id),
    FOREIGN KEY (tenant_id, workspace_id, numerical_validation_id)
        REFERENCES atlas_research.report_numerical_validations(
            tenant_id, workspace_id, validation_id
        ),
    CHECK (validation_id = 'report-lineage-validation:' || validation_hash)
);

CREATE TABLE atlas_research.report_lineage_sentences (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    validation_id text NOT NULL,
    binding_id text NOT NULL
        CHECK (binding_id ~ '^report-sentence:[0-9a-f]{64}$'),
    ordinal integer NOT NULL CHECK (ordinal >= 0),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    PRIMARY KEY (tenant_id, workspace_id, validation_id, binding_id),
    UNIQUE (tenant_id, workspace_id, validation_id, ordinal),
    FOREIGN KEY (tenant_id, workspace_id, validation_id)
        REFERENCES atlas_research.report_lineage_validations(
            tenant_id, workspace_id, validation_id
        )
);

CREATE TRIGGER report_lineage_validations_are_append_only
BEFORE UPDATE OR DELETE ON atlas_research.report_lineage_validations
FOR EACH ROW EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER report_lineage_validations_reject_truncate
BEFORE TRUNCATE ON atlas_research.report_lineage_validations
FOR EACH STATEMENT EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER report_lineage_sentences_are_append_only
BEFORE UPDATE OR DELETE ON atlas_research.report_lineage_sentences
FOR EACH ROW EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER report_lineage_sentences_reject_truncate
BEFORE TRUNCATE ON atlas_research.report_lineage_sentences
FOR EACH STATEMENT EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

ALTER TABLE atlas_research.research_workflow_attempts
    ADD COLUMN lineage_validation_id text
        CHECK (
            lineage_validation_id IS NULL
            OR lineage_validation_id ~ '^report-lineage-validation:[0-9a-f]{64}$'
        ),
    ADD COLUMN lineage_validation_payload jsonb
        CHECK (
            lineage_validation_payload IS NULL
            OR jsonb_typeof(lineage_validation_payload) = 'object'
        );

ALTER TABLE atlas_research.research_workflow_attempts
    DROP CONSTRAINT research_workflow_attempts_step_check,
    DROP CONSTRAINT research_workflow_numerical_checkpoint_complete;

ALTER TABLE atlas_research.research_workflow_attempts
    ADD CONSTRAINT research_workflow_lineage_validation_fk
    FOREIGN KEY (tenant_id, workspace_id, lineage_validation_id)
    REFERENCES atlas_research.report_lineage_validations(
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
            'lineage_validated',
            'awaiting_human',
            'completed',
            'aborted'
        )
    );

-- Legacy awaiting/completed attempts did not pass the sentence-lineage gate.
-- Reopen them after their durable numerical checkpoint; immutable reports and
-- review decisions remain untouched.
UPDATE atlas_research.research_workflow_attempts
SET step = 'numerically_validated',
    detail = 'report lineage revalidation required',
    checkpoint = jsonb_set(
        jsonb_set(checkpoint, '{step}', '"numerically_validated"'::jsonb, true),
        '{detail}',
        '"report lineage revalidation required"'::jsonb,
        true
    ),
    updated_at = clock_timestamp()
WHERE step IN ('awaiting_human', 'completed');

ALTER TABLE atlas_research.research_workflow_attempts
    ADD CONSTRAINT research_workflow_numerical_checkpoint_complete CHECK (
        (
            step IN (
                'numerically_validated',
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
                'lineage_validated',
                'awaiting_human',
                'completed'
            )
            AND numerical_validation_id IS NULL
            AND numerical_validation_payload IS NULL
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
