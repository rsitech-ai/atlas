# RSI Atlas Evidence-to-Research Workflow Design

**Status:** Approved for implementation
**Date:** 2026-07-28
**Scope:** Local product behavior and local verification only
**Parent specification:** `docs/superpowers/specs/2026-07-18-rsi-atlas-design.md`

## 1. Outcome

An analyst can use the native RSI Atlas application to:

1. discover successfully published local evidence without copying internal identifiers;
2. select one published document and one compatible chunk set;
3. ask a material research question;
4. observe a durable research workflow move through retrieval, specialist analysis, report drafting, and human review;
5. inspect the evidence packet, assertion, citation bindings, and exact source chunks used by the draft;
6. quit and relaunch while review is pending, then resume the same workflow;
7. approve or reject the report with a recorded rationale.

The workflow remains deterministic, Strict Offline, and useful without a production model provider. It closes one bounded part of the first-release success path: imported evidence to an analyst-reviewed cited report.

## 2. Current State

The repository already provides:

- secure document admission, processing, canonical publication, and chunk-set storage;
- dense and lexical retrieval with evidence packets and abstention;
- a deterministic extractive document specialist;
- assertion construction, citation binding, report drafting, and immutable review decisions;
- PostgreSQL-backed workflow checkpoints and payloads;
- authenticated local IPC and a native Research Canvas.

The user workflow is incomplete because the Research Canvas requires manually pasted canonical-document and chunk-set identifiers. It exposes the workflow checkpoint and report identifier, but not the plan, evidence candidates, finding, assertions, citations, exact evidence, or review rationale. The existing backend capabilities are therefore not yet usable as one coherent analyst workflow.

## 3. Scope

### 3.1 Included

- A typed engine projection for published research evidence.
- A typed engine projection for complete workflow details.
- Explicit evidence selection in the native app, with a safe single-option default.
- A native three-pane Research Canvas covering evidence, research state, and report/citation inspection.
- Durable pending-review recovery after app and engine restart.
- Approve and reject actions with a required analyst rationale.
- Honest abstention and citation-resolution failures.
- Unit, boundary, PostgreSQL integration, packaged-app, persistence, accessibility, and zero-egress verification for this slice.

### 3.2 Excluded

- GitHub Actions and hosted CI.
- Developer ID signing, notarization, stapling, Gatekeeper, or release publication.
- Live collectors and monitored-research networking.
- Production model or judge qualification.
- Multi-specialist model synthesis beyond the existing deterministic document specialist.
- Rich-text report editing, export, or publication.
- Changes to the canonical evidence, retrieval, assertion, citation, report, or review domain models unless a missing invariant is proven during implementation.

## 4. Architecture

The implementation adds read projections around the existing command model. Existing workflow commands remain authoritative.

```text
Swift Research Canvas
    |
    | authenticated local IPC
    v
Research context projection ----> canonical documents + published chunk sets
Research workflow commands -----> start / resume / approve / reject
Workflow detail projection ------> plan + packet + finding + report + citations + review
    |
    v
Existing research, retrieval, storage, and ingestion services
```

This avoids duplicating selection policy or lineage reconstruction in Swift while preserving the existing durable workflow implementation.

## 5. Engine Read Projections

### 5.1 Research context

Add a workspace-scoped read endpoint:

```text
GET /v1/workspaces/{workspace_id}/research-context
```

The response contains only evidence eligible for research:

- canonical document version identifier;
- display title and source filename when available;
- publication timestamp;
- processing/publication status;
- compatible published chunk sets;
- chunk strategy, chunk count, and chunk-set identifier;
- whether the source and chunk set remain current;
- an explicit reason when an otherwise visible item is ineligible.

Eligibility is derived by the engine from durable publication state. The UI never infers eligibility from identifier shape or list position.

Selection rules:

1. When exactly one eligible document and one eligible chunk set exist, the UI may select them by default.
2. When several eligible documents or chunk sets exist, the analyst must choose explicitly.
3. Previously selected identifiers may be restored only if they remain eligible.
4. An ineligible or stale selection blocks workflow start and explains the recovery action.
5. The endpoint never exposes quarantined content as research-ready evidence.

### 5.2 Workflow detail

Add a workspace-scoped read endpoint:

```text
GET /v1/workspaces/{workspace_id}/research-workflows/{workflow_id}
```

The response contains:

- workflow checkpoint and interruption state;
- validated research query and typed retrieval plan;
- evidence packet metadata and candidate list;
- candidate scores, component ranks, source references, and provenance;
- specialist finding, including support, contradiction, uncertainty, and missing evidence;
- report draft, assertions, and citation bindings;
- resolved citation targets with bounded source previews;
- immutable review decision when one exists.

The projection is assembled from stored workflow payloads and durable research records. It does not recalculate, rewrite, or silently repair the workflow.

Citation targets are resolved server-side because the engine owns artifact, document, page, chunk, and observation lineage. Missing or mismatched targets are returned as explicit blocking issues rather than omitted.

## 6. Command Behavior

The existing start, resume, and decision commands remain the write boundary.

Required changes:

- Start accepts only an eligible canonical-document/chunk-set pair.
- Resume uses the persisted query and title; the client does not need to reconstruct them from editable fields.
- Approve and reject require a trimmed non-empty rationale.
- A decision must match the current report identifier and pending-review checkpoint.
- Repeating the same accepted decision is idempotent.
- A conflicting second decision fails visibly and never replaces immutable history.
- A workflow with insufficient evidence ends in honest abstention and produces no report.
- A report with unresolved material citations cannot be approved.

## 7. Native Product Design

The existing RSI Atlas visual language and navigation remain unchanged. Research Canvas becomes a focused three-pane workspace.

### 7.1 Evidence pane

The leading pane shows published documents and their compatible chunk sets.

Each document row shows:

- title or safe filename fallback;
- publication state and timestamp;
- available chunk strategies;
- current or stale state.

Selecting a document reveals its chunk sets. The selected evidence pair remains visible above the research question. Internal identifiers are available in secondary detail and copy actions, not as the primary input.

Empty and blocked states provide one concrete next action:

- no imported documents: open Evidence Import;
- processing incomplete: open the processing status;
- no published chunk set: open Chunk Inspector;
- stale or ineligible evidence: reprocess or select another published source.

### 7.2 Research pane

The center pane contains:

- research question and report title before start;
- start action;
- durable workflow stages after start;
- typed plan summary;
- retrieval coverage and abstention state;
- specialist finding with separate support, contradiction, uncertainty, and missing-evidence sections;
- resume action when interrupted before review.

Once a workflow starts, its evidence selection and query become immutable inputs. Starting a different investigation creates a new workflow.

### 7.3 Report and citation pane

The trailing pane contains:

- draft title and prose;
- assertions before prose;
- citation markers bound to assertions and rendered text;
- validation and blocking issues;
- exact evidence preview for the selected citation;
- source title, page/chunk reference, provenance, and retrieval ranks;
- approve and reject controls when review is pending;
- required rationale editor;
- immutable completed review record.

Selecting a citation updates the evidence preview without changing workflow state. The UI does not describe a report as approved until the engine returns the completed checkpoint and matching decision.

### 7.4 Window adaptation and accessibility

- Typical and large windows use three resizable panes.
- At the supported minimum width, the trailing inspector collapses behind an explicit inspector toggle; the evidence selection and primary research action remain visible.
- Every pane, stage, candidate, citation, validation issue, and review control receives a useful accessibility label or value.
- Status is conveyed with text and semantic symbols, never color alone.
- Keyboard focus follows evidence selection, question entry, start, citation navigation, rationale, and review actions.
- Reduce Motion disables nonessential stage and selection animations.

## 8. State and Recovery

The Swift store has explicit states:

```text
loadingContext
contextUnavailable
ready
starting
running
interrupted
awaitingReview
deciding
completed
abstained
failedRecoverably
```

On launch or Research Canvas activation:

1. load eligible research context;
2. load recent durable workflows;
3. restore the most recent selected workflow when present;
4. fetch its workflow detail;
5. show the persisted state without automatically resuming or deciding.

User-entered draft text may remain local before start. After start, durable engine state is authoritative. A failed read preserves the current visible data and offers retry; it does not reset the workflow or selection.

## 9. Error Handling and Trust

Errors are typed at the local IPC boundary and mapped to analyst actions:

| Condition | Product behavior |
| --- | --- |
| No eligible evidence | Block start and route to import or processing |
| Ambiguous evidence | Require explicit selection |
| Evidence became stale | Keep selection visible, mark stale, require reselect/reprocess |
| Insufficient evidence | Show abstention reason and missing coverage; no draft |
| Citation unresolved | Mark exact citation and block approval |
| Workflow interrupted | Show checkpoint and explicit resume |
| Engine unavailable | Preserve entered text and visible durable state; offer retry |
| Conflicting decision | Show immutable prior decision; do not overwrite |
| Malformed response | Treat as an engine contract failure; never silently omit fields |

No UI path claims that deterministic development embeddings or an extractive specialist are production-qualified models.

## 10. Security and Privacy

- All traffic uses the existing authenticated local IPC boundary.
- The workflow uses no external network access.
- Source previews are bounded and drawn only from locally admitted evidence.
- Quarantined evidence is never promoted into research context.
- Untrusted source text remains data and cannot select tools, alter workflow authority, or approve a report.
- Logs and errors contain identifiers and bounded metadata, not full private document text.
- Review rationale is stored as analyst-authored durable research data.

## 11. Verification Strategy

### 11.1 Python

- Contract tests for both projections, including unknown fields, missing payloads, and invalid lineage.
- API tests for context eligibility, workflow detail, abstention, citation resolution, and review conflicts.
- Storage tests for complete attempt hydration and immutable decisions.
- Retrieval/research tests proving assertion-first drafting and complete citation binding.
- PostgreSQL-backed integration:

```text
admit fixture PDF
→ process and publish canonical document
→ publish chunk set/index
→ discover it through research context
→ start question
→ retrieve evidence
→ draft cited report
→ restart workflow service
→ restore pending review
→ approve with rationale
→ verify immutable decision and lineage
```

### 11.2 Swift

- Decoding tests for research context and workflow detail.
- Store tests for safe auto-selection, ambiguous selection, stale evidence, abstention, retry, resume, citation selection, rationale validation, and conflicting decisions.
- Presentation/accessibility tests for all visible workflow states.
- Client tests for authenticated routes and typed error mapping.

### 11.3 Real application

Using a bounded local PDF fixture and an isolated workspace:

1. build and launch the latest local app;
2. import and process the fixture;
3. open Research Canvas and confirm evidence is discoverable without copied identifiers;
4. ask a question and inspect the workflow stages;
5. inspect at least one assertion and its exact citation target;
6. quit while awaiting review;
7. relaunch and confirm durable recovery;
8. approve with rationale;
9. relaunch and confirm the decision and lineage remain visible;
10. inspect logs and verify no external network access occurred.

The slice is complete only when the real user path passes. Passing source tests alone is insufficient.

## 12. Acceptance Criteria

1. An analyst can start research without typing or pasting canonical/chunk-set identifiers.
2. Only eligible published evidence can be selected.
3. Ambiguity never causes a silent source choice.
4. The validated plan, evidence candidates, finding, assertions, report, and citations are visible in the native app.
5. Every displayed citation resolves to an exact local source target or blocks approval with an explicit error.
6. Insufficient evidence produces abstention and no report.
7. Pending review survives app and engine restart.
8. Approve/reject requires rationale and creates an immutable decision.
9. A conflicting later decision cannot replace the original.
10. The complete fixture workflow passes through authenticated local IPC with zero external network access.
11. Relevant Python and Swift tests pass locally.
12. The acceptance matrix records only the criteria directly proven by this slice; broader production, model, monitoring, signing, and release criteria remain open.
