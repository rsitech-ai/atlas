-- Enforce immutable subject type at the database boundary for every record writer.

ALTER TABLE atlas_domain.subject_entities
ADD CONSTRAINT subject_entities_type_authority
UNIQUE (tenant_id, workspace_id, subject_id, subject_type);

ALTER TABLE atlas_domain.subject_records
ADD CONSTRAINT subject_records_type_authority
FOREIGN KEY (tenant_id, workspace_id, subject_id, subject_type)
REFERENCES atlas_domain.subject_entities (
    tenant_id, workspace_id, subject_id, subject_type
);
