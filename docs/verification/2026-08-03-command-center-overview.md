# Command Center Workspace Overview — Development Evidence

Date: 2026-08-03

## Scope

This slice adds the backend read projection for the native Command Center. It is development
component evidence for criterion 3, not proof that the complete native Command Center or the final
release artifact satisfies the criterion.

## Behavior

- `GET /v1/workspaces/{workspace_id}/command-center` derives tenant, workspace, actor, and trace
  identity from the authenticated request boundary.
- Workflow, observation, and alert reads are workspace scoped and newest first.
- Each source returns at most 201 records. The projection classifies the first 200 and exposes
  `visible_count` plus `has_more`; it never labels a bounded window as a global total.
- Workflow, source-health, and alert categories are disjoint and contract-validated against their
  visible counts.
- Empty data has an explicit `empty` state and no fabricated timestamp.
- Regression results are explicitly `unavailable` with the reason that no durable production
  regression authority is configured.
- Dependency or validation failures return a sanitized 503 response instead of partial or invented
  dashboard evidence.

## Verification

The focused cluster passed 50 tests, covering strict contracts, bounded aggregation, sanitized API
failure, authenticated workspace identity, real PostgreSQL observation and alert reads, workspace
isolation, monitoring APIs, collector APIs, and research APIs.

Static checks passed for the changed Python source:

- Ruff check
- Ruff format
- strict mypy across contracts, research, storage, and engine
- `git diff --check`

## Remaining boundary

Criterion 3 remains `not_proven`. The native Swift client, refresh lifecycle, accessible dashboard
presentation, real authenticated-UDS runtime exercise, restart behavior, and signed release-artifact
proof are not part of this backend slice. Regression status must remain unavailable until a durable
production regression-run source exists.
