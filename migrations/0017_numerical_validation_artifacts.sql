-- Persist deterministic calculations and exact report-number validation append-only.

CREATE TABLE atlas_research.calculation_manifests (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    calculation_id text NOT NULL
        CHECK (calculation_id ~ '^calculation:[0-9a-f]{64}$'),
    reproducibility_hash char(64) NOT NULL
        CHECK (reproducibility_hash ~ '^[0-9a-f]{64}$'),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    as_of timestamptz NOT NULL,
    recorded_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, workspace_id, calculation_id),
    CHECK (calculation_id = 'calculation:' || reproducibility_hash)
);

CREATE TABLE atlas_research.report_numerical_validations (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    validation_id text NOT NULL
        CHECK (validation_id ~ '^report-numerical-validation:[0-9a-f]{64}$'),
    report_id text NOT NULL CHECK (report_id ~ '^report:[0-9a-f]{64}$'),
    report_content_hash char(64) NOT NULL
        CHECK (report_content_hash ~ '^[0-9a-f]{64}$'),
    validation_hash char(64) NOT NULL
        CHECK (validation_hash ~ '^[0-9a-f]{64}$'),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    validated_at timestamptz NOT NULL,
    PRIMARY KEY (tenant_id, workspace_id, validation_id),
    UNIQUE (tenant_id, workspace_id, report_id),
    FOREIGN KEY (tenant_id, workspace_id, report_id)
        REFERENCES atlas_research.report_drafts(tenant_id, workspace_id, report_id),
    CHECK (validation_id = 'report-numerical-validation:' || validation_hash)
);

CREATE TABLE atlas_research.report_numerical_calculations (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    validation_id text NOT NULL,
    calculation_id text NOT NULL,
    ordinal integer NOT NULL CHECK (ordinal >= 0),
    PRIMARY KEY (tenant_id, workspace_id, validation_id, calculation_id),
    UNIQUE (tenant_id, workspace_id, validation_id, ordinal),
    FOREIGN KEY (tenant_id, workspace_id, validation_id)
        REFERENCES atlas_research.report_numerical_validations(
            tenant_id, workspace_id, validation_id
        ),
    FOREIGN KEY (tenant_id, workspace_id, calculation_id)
        REFERENCES atlas_research.calculation_manifests(
            tenant_id, workspace_id, calculation_id
        )
);

CREATE TRIGGER calculation_manifests_are_append_only
BEFORE UPDATE OR DELETE ON atlas_research.calculation_manifests
FOR EACH ROW EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER calculation_manifests_reject_truncate
BEFORE TRUNCATE ON atlas_research.calculation_manifests
FOR EACH STATEMENT EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER report_numerical_validations_are_append_only
BEFORE UPDATE OR DELETE ON atlas_research.report_numerical_validations
FOR EACH ROW EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER report_numerical_validations_reject_truncate
BEFORE TRUNCATE ON atlas_research.report_numerical_validations
FOR EACH STATEMENT EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER report_numerical_calculations_are_append_only
BEFORE UPDATE OR DELETE ON atlas_research.report_numerical_calculations
FOR EACH ROW EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();

CREATE TRIGGER report_numerical_calculations_reject_truncate
BEFORE TRUNCATE ON atlas_research.report_numerical_calculations
FOR EACH STATEMENT EXECUTE FUNCTION atlas_research.reject_research_artifact_mutation();
