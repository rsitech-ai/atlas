-- Make stored research evidence and analyst decisions append-only at the database boundary.

CREATE OR REPLACE FUNCTION atlas_research.reject_research_artifact_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'research artifacts are append-only'
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER research_runs_are_append_only
BEFORE UPDATE OR DELETE ON atlas_research.research_runs
FOR EACH ROW EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER research_runs_reject_truncate
BEFORE TRUNCATE ON atlas_research.research_runs
FOR EACH STATEMENT EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER report_drafts_are_append_only
BEFORE UPDATE OR DELETE ON atlas_research.report_drafts
FOR EACH ROW EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER report_drafts_reject_truncate
BEFORE TRUNCATE ON atlas_research.report_drafts
FOR EACH STATEMENT EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER review_decisions_are_append_only
BEFORE UPDATE OR DELETE ON atlas_research.review_decisions
FOR EACH ROW EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER review_decisions_reject_truncate
BEFORE TRUNCATE ON atlas_research.review_decisions
FOR EACH STATEMENT EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();
