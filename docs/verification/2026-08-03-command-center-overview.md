# Command Center Workspace Overview — Development Evidence

Date: 2026-08-03

## Scope

This slice adds the bounded backend projection and native workspace-activity dashboard for the
Command Center. It is development runtime evidence for criterion 3, not proof that the final signed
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
- The native client sends exact tenant, workspace, actor, and per-request trace identity over the
  authenticated local transport and rejects response identity drift.
- The native store preserves the last successful evidence on refresh failure, treats cancellation
  as cancellation, and prevents an older request from overwriting newer state.
- Adaptive cards expose workflows, source health and freshness, alerts, and regression state.
  Models and resources remain sourced from the existing real runtime status instead of being
  duplicated or fabricated.
- Stable accessibility identifiers cover the section, cards, timestamp, loading, stale, failure,
  and retry states. Combined card labels include bounded-count semantics, breakdown, and freshness.

## Verification

The Python focused cluster passed 51 tests, covering strict contracts, bounded aggregation, sanitized API
failure, authenticated workspace identity, real PostgreSQL observation and alert reads, workspace
isolation, monitoring APIs, collector APIs, and research APIs.

All 95 Swift tests and the Swift product build passed. The new focused Swift tests cover strict
decoding, exact route and identity headers, response binding, response bounds, transport
cancellation, latest-request-wins refresh, stale-state preservation, truthful count copy, and
accessible card semantics.

Static checks passed for the changed Python source:

- Ruff check
- Ruff format
- strict mypy across contracts, research, storage, and engine
- `git diff --check`

Exact commit `7fac72d` passed the complete local gate: **1,450 Python tests passed**, one
optional ONNX runtime test skipped, all **95 Swift tests passed**, the Swift product built, and
locked dependency resolution, Ruff, formatting, strict mypy, and parser dependency governance all
passed.

## Runtime observation

A fresh debug executable connected to a release-configured engine over its authenticated Unix
domain socket. The socket and token were both mode `0600`. The endpoint returned HTTP 200 for the
app's persisted workspace identity, and engine logs recorded the exact workspace overview and
system-status requests.

At the compact dark-mode window, the app rendered four unclipped cards: empty workflows, empty
sources, empty alerts, and an explicitly unavailable regression authority. Source and alert cards
retained their complete zero-state breakdowns, the generated timestamp was visible, and existing
runtime rows remained independently truthful; the host resource policy was visibly blocked rather
than hidden by the successful overview request. Engine shutdown was clean and removed the socket.

Literal click, keyboard-focus traversal, and VoiceOver speech were not exercised because macOS
Computer Use accessibility permission remains unavailable to this task. The inspection screenshot
contained unrelated private desktop context and was moved to Trash after review.

## Remaining boundary

Criterion 3 remains `not_proven`. A durable governed production regression-run source, populated
and stale/error runtime scenarios, literal keyboard and VoiceOver interaction, the complete
appearance/size matrix, restart evidence, and signed release-artifact proof remain open. Regression
status must remain unavailable until its production authority exists.
