-- A dossier document is one canonical document, independent of chunking strategy.

ALTER TABLE atlas_domain.subject_document_bindings
DROP CONSTRAINT subject_document_bindings_tenant_id_workspace_id_subject_id_key;

ALTER TABLE atlas_domain.subject_document_bindings
ADD CONSTRAINT subject_document_one_binding_per_document
UNIQUE (tenant_id, workspace_id, subject_id, document_version_id);
