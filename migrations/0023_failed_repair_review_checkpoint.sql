-- Bind a repeated repair failure to the exact candidate awaiting analyst disposition.

ALTER TABLE atlas_research.research_workflow_attempts
    ADD COLUMN repair_task_id text
        CHECK (
            repair_task_id IS NULL
            OR repair_task_id ~ '^report-repair:[0-9a-f]{64}$'
        ),
    ADD COLUMN repair_revalidation_id text
        CHECK (
            repair_revalidation_id IS NULL
            OR repair_revalidation_id ~ '^report-repair-revalidation:[0-9a-f]{64}$'
        );

ALTER TABLE atlas_research.research_workflow_attempts
    DROP CONSTRAINT research_workflow_attempts_step_check;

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
            'repair_review_required',
            'completed',
            'aborted'
        )
    ),
    ADD CONSTRAINT research_workflow_repair_review_binding CHECK (
        (
            repair_task_id IS NULL
            AND repair_revalidation_id IS NULL
            AND step <> 'repair_review_required'
        )
        OR (
            repair_task_id IS NOT NULL
            AND repair_revalidation_id IS NOT NULL
            AND step IN ('repair_review_required', 'aborted')
            AND report_id IS NOT NULL
            AND checkpoint ->> 'report_id' = report_id
            AND checkpoint ->> 'repair_task_id' = repair_task_id
            AND checkpoint ->> 'repair_revalidation_id' = repair_revalidation_id
        )
    );
