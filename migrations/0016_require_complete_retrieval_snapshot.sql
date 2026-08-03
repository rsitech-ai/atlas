-- Reject partial snapshot column pairs; PostgreSQL CHECK constraints accept UNKNOWN.

ALTER TABLE atlas_research.research_runs
    DROP CONSTRAINT research_run_snapshot_is_complete;

ALTER TABLE atlas_research.research_runs
    ADD CONSTRAINT research_run_snapshot_is_complete CHECK (
        (snapshot_hash IS NULL AND snapshot_payload IS NULL)
        OR (
            snapshot_hash IS NOT NULL
            AND snapshot_payload IS NOT NULL
            AND snapshot_hash ~ '^[0-9a-f]{64}$'
            AND jsonb_typeof(snapshot_payload) = 'object'
        )
    );
