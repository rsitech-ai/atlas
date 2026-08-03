-- Permit up to four immutable query variants for one evidence-changing repair task.

ALTER TABLE atlas_research.report_repair_retrieval_expansions
    DROP CONSTRAINT report_repair_retrieval_expan_tenant_id_workspace_id_task_i_key,
    ADD CONSTRAINT report_repair_retrieval_expansion_query_unique
        UNIQUE (tenant_id, workspace_id, task_id, expanded_query_hash);

CREATE INDEX report_repair_retrieval_expansions_task_created
ON atlas_research.report_repair_retrieval_expansions (
    tenant_id,
    workspace_id,
    task_id,
    created_at,
    expansion_id
);
