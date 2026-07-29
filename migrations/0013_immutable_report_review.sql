-- Enforce one immutable analyst decision for each report.

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM atlas_research.review_decisions
        GROUP BY tenant_id, workspace_id, report_id
        HAVING count(*) > 1
    ) THEN
        RAISE EXCEPTION
            'cannot enforce immutable report review: duplicate report decisions exist';
    END IF;
END
$$;

CREATE UNIQUE INDEX review_decisions_one_per_report
ON atlas_research.review_decisions (tenant_id, workspace_id, report_id);
