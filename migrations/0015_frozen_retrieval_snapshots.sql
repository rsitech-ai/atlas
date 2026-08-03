-- Persist complete content-addressed retrieval inputs beside immutable exact results.

ALTER TABLE atlas_research.research_runs
    ADD COLUMN snapshot_hash text,
    ADD COLUMN snapshot_payload jsonb;

ALTER TABLE atlas_research.research_runs
    ADD CONSTRAINT research_run_snapshot_is_complete CHECK (
        (snapshot_hash IS NULL AND snapshot_payload IS NULL)
        OR (
            snapshot_hash ~ '^[0-9a-f]{64}$'
            AND jsonb_typeof(snapshot_payload) = 'object'
        )
    );

CREATE INDEX research_runs_snapshot_hash
ON atlas_research.research_runs (tenant_id, workspace_id, snapshot_hash)
WHERE snapshot_hash IS NOT NULL;
