-- Require post-draft numerical validation state to be durable before human review.

ALTER TABLE atlas_research.research_workflow_attempts
    ADD COLUMN numerical_validation_id text
        CHECK (
            numerical_validation_id IS NULL
            OR numerical_validation_id ~ '^report-numerical-validation:[0-9a-f]{64}$'
        ),
    ADD COLUMN numerical_validation_payload jsonb
        CHECK (
            numerical_validation_payload IS NULL
            OR jsonb_typeof(numerical_validation_payload) = 'object'
        );

ALTER TABLE atlas_research.research_workflow_attempts
    DROP CONSTRAINT research_workflow_attempts_step_check;

ALTER TABLE atlas_research.research_workflow_attempts
    ADD CONSTRAINT research_workflow_numerical_validation_fk
    FOREIGN KEY (tenant_id, workspace_id, numerical_validation_id)
    REFERENCES atlas_research.report_numerical_validations(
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
            'awaiting_human',
            'completed',
            'aborted'
        )
    );

-- Legacy awaiting/completed attempts did not pass the new deterministic gate.
-- Reopen them at the draft checkpoint; no prior report or review artifact is mutated.
UPDATE atlas_research.research_workflow_attempts
SET step = 'drafted',
    detail = 'numerical revalidation required',
    checkpoint = jsonb_set(
        jsonb_set(checkpoint, '{step}', '"drafted"'::jsonb, true),
        '{detail}',
        '"numerical revalidation required"'::jsonb,
        true
    ),
    updated_at = clock_timestamp()
WHERE step IN ('awaiting_human', 'completed');

ALTER TABLE atlas_research.research_workflow_attempts
    ADD CONSTRAINT research_workflow_numerical_checkpoint_complete CHECK (
        (
            step IN ('numerically_validated', 'awaiting_human', 'completed')
            AND numerical_validation_id IS NOT NULL
            AND numerical_validation_payload IS NOT NULL
            AND numerical_validation_payload ->> 'validation_id' = numerical_validation_id
            AND numerical_validation_payload ->> 'report_id' = report_id
        )
        OR (
            step NOT IN ('numerically_validated', 'awaiting_human', 'completed')
            AND numerical_validation_id IS NULL
            AND numerical_validation_payload IS NULL
        )
    );
