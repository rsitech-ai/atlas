# Evidence-to-Research Workflow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Multi-agent execution is intentionally disabled for this task.

**Goal:** Let an analyst discover eligible local evidence, run deterministic research, inspect exact citations, survive restart, and approve or reject a cited report from the native RSI Atlas application without copying internal identifiers.

**Architecture:** Add typed, read-only research projections around the existing ingestion, retrieval, research, and workflow stores. Keep start/resume/review as engine-owned commands; Swift renders the projections and sends only analyst intent. Preserve the existing deterministic offline research path and make the real packaged-app workflow the completion gate.

**Tech Stack:** Python 3.12, Pydantic 2, FastAPI, Psycopg 3, PostgreSQL 17 + pgvector, Swift 6, SwiftUI, Observation, authenticated local IPC, pytest, Swift Testing/XCTest, and the existing local runtime scripts. No new third-party dependencies.

## Global Constraints

1. GitHub Actions, Developer ID, signing, notarization, Gatekeeper, and release publication are out of scope.
2. Strict Offline is mandatory; the complete workflow must open no external network connection.
3. Only evidence reachable through `atlas_ingestion.document_retrieval_active` is eligible for a new research workflow.
4. Quarantined, staging, superseded, or unindexed evidence never appears as selectable research-ready evidence.
5. When exactly one eligible document/chunk-set pair exists, the client may select it automatically; ambiguity requires explicit analyst selection.
6. Existing canonical evidence, retrieval packets, findings, assertions, citations, reports, and review decisions remain immutable.
7. Resume and review use persisted workflow inputs; Swift must not reconstruct authoritative queries or reports.
8. Approve and reject require a trimmed non-empty rationale.
9. An unresolved or hash-mismatched material citation blocks approval, but must not block rejection.
10. Insufficient evidence produces honest abstention and no report.
11. Deterministic development embeddings and the extractive specialist must not be presented as production-qualified models.
12. Every step uses authenticated local IPC; no remote fallback is permitted.
13. A source edit does not close a finding. Focused tests, PostgreSQL integration, and the real native workflow must pass.
14. Do not modify public-release metadata or publication state in this plan.

---

## Goal

- **User-visible outcome:** Research Canvas lists usable published documents and chunk sets, starts a durable investigation, displays retrieval/finding/report/citation lineage, survives quit/relaunch at human review, and records one immutable analyst decision with rationale.
- **How to see it working:** In an isolated local workspace, import and process the bundled PDF fixture, select the discovered evidence, ask a question, inspect a cited assertion, quit and relaunch, then approve the recovered report and see the persisted decision.

## Current State

- `services/engine/src/rsi_atlas_engine/research.py` wires the deterministic retrieval, document specialist, cited report, and PostgreSQL workflow store.
- `services/engine/src/rsi_atlas_engine/api.py` exposes start, resume, list, and get workflow endpoints, but resume accepts a client-reconstructed query/report decision payload.
- `packages/storage/src/rsi_atlas_storage/document_processing_repository.py` stores canonical versions, chunk sets, staged indexes, and the active retrieval pointer.
- `packages/storage/src/rsi_atlas_storage/workflow_repository.py` persists query, packet, finding, and report payloads for restart.
- `packages/storage/src/rsi_atlas_storage/retrieval_research_repository.py` persists runs, reports, and append-only review events, but does not prevent conflicting decisions for one report.
- `apps/macos/Sources/RSIAtlasApp/Views/ResearchSurfaces.swift` requires pasted canonical/chunk-set identifiers and shows only a checkpoint/report identifier.
- `apps/macos/Sources/RSIAtlasCore/Stores/WorkspaceSurfaceStores.swift` retains the last request only in memory, so a relaunched app cannot decide a pending workflow.
- The last exact-main evidence is 1,313 Python tests passed, one optional ONNX test skipped, 55 Swift tests passed, and the packaged runtime passed authenticated UDS, PostgreSQL/pgvector, migration, crash-recovery, and bundle-immutability checks.

## Target State

- `GET /v1/workspaces/{workspace_id}/research-context` returns active eligible documents grouped with active chunk-set/index publications.
- `GET /v1/workspaces/{workspace_id}/research/workflows/{workflow_id}` returns a typed complete detail projection with query, packet or abstention, finding, report, resolved citations, blocking issues, and immutable review.
- Workflow start validates eligibility against the current active pointer.
- Workflow resume and review load the persisted query/title/report using workspace plus workflow identity.
- Exactly one decision is accepted per report; the same completed intent is idempotent and a conflicting intent fails.
- Swift uses focused DTO, client, and store files and an explicit state machine.
- Research Canvas is a native three-pane workspace with bounded minimum-width adaptation and useful accessibility labels.
- PostgreSQL integration and real-app evidence prove discovery, research, citation resolution, restart recovery, decision persistence, and zero external egress.
- **Non-goals:** live collectors, model qualification, rich report editing/export, multi-chain research, monitoring-triggered research, signing, CI, or release work.

## Risks and Failure Modes

- Active-selection queries can accidentally include staging or superseded rows; SQL must start from `document_retrieval_active` and assert the joined index remains `active`.
- Canonical and chunk-set manifests are large JSON payloads; context responses must include bounded metadata only.
- A workflow payload may be partial at an earlier checkpoint; workflow detail must model optional stages explicitly instead of treating them as corruption.
- Citations can refer to a packet item that no longer resolves to the persisted chunk manifest; surface a blocking issue and never silently drop it.
- Changing resume semantics can break existing clients; update the engine protocol, API tests, Swift protocol, and Swift client in one reviewed milestone.
- Concurrent review requests can create two append-only events; add a database uniqueness boundary and map duplicate/conflicting intent deterministically.
- Swift auto-selection can silently switch evidence after refresh; preserve a still-eligible explicit selection and auto-select only when exactly one valid pair exists.
- A failed refresh can erase visible state; retain the last successful projection and expose a recoverable error.
- Large projections can exceed the 2 MiB IPC response bound; cap candidates, previews, issues, and recent workflows at explicit limits.
- Three panes can make the 860-point minimum window unusable; preserve the evidence and primary action and collapse only the trailing inspector.
- UI automation can appear successful while the engine used loopback TCP; the final smoke must use authenticated UDS and inspect zero-egress evidence.

## Milestones

### M1. Active research-context projection

- **Goal:** Return only active, research-eligible document/chunk-set pairs through a typed engine endpoint.
- **Files / systems:**
  - Create: `services/engine/src/rsi_atlas_engine/research_projection.py`
  - Modify: `packages/storage/src/rsi_atlas_storage/document_processing_repository.py`
  - Modify: `services/engine/src/rsi_atlas_engine/research.py`
  - Modify: `services/engine/src/rsi_atlas_engine/api.py`
  - Test: `packages/storage/tests/test_document_processing_repository.py`
  - Test: `services/engine/tests/test_research_api.py`
- **Interfaces:**
  - Produces `DocumentProcessingRepository.list_active_research_evidence(*, context) -> list[dict[str, Any]]`.
  - Produces `ResearchProjectionService.list_context(*, context) -> ResearchContextProjection`.
  - Produces `ResearchProjectionService.assert_eligible(*, context, document_version_id, chunk_set_id) -> ResearchChunkSetOption`.
  - Produces `GET /v1/workspaces/{workspace_id}/research-context`.
- **Changes:** Query from the active pointer, join active index/canonical/chunk-set rows, validate bounded Pydantic projection models, and expose one authenticated read route.
- **Verification:** Storage and API tests prove active-only results, grouping, stable ordering, no large manifest leakage, workspace isolation, and empty context.
- **Expected result:** Swift can discover eligible evidence without internal-ID entry or client-side policy.

#### Task 1 steps

- [x] **Step 1: Write failing storage tests**

Add tests that create one active pair plus staging and superseded index versions, then assert:

```python
rows = repository.list_active_research_evidence(context=context)
assert [(row["document_version_id"], row["chunk_set_id"])] == [
    (active_document_version_id, active_chunk_set_id),
]
assert rows[0]["index_status"] == "active"
assert "manifest" not in rows[0]
```

- [x] **Step 2: Run the storage tests and confirm RED**

```bash
RSI_ATLAS_TEST_DATABASE_URL="$(./infra/local/postgres.sh test-url)" \
  uv run pytest \
  packages/storage/tests/test_document_processing_repository.py \
  -k active_research_evidence -q
```

Expected: failure because `list_active_research_evidence` does not exist.

- [x] **Step 3: Implement the active-only repository query**

Add:

```python
def list_active_research_evidence(
    self,
    *,
    context: ArtifactCommandContext,
) -> list[dict[str, Any]]:
    """List bounded metadata for active retrieval publications only."""
```

The SQL must begin with `atlas_ingestion.document_retrieval_active AS active`, join `retrieval_index_versions AS index_version`, `canonical_document_versions AS canonical`, and `chunk_set_versions AS chunk_set`, require `index_version.status = 'active'`, scope tenant/workspace, and order by canonical `recorded_at DESC`, strategy, then chunk-set id.

- [x] **Step 4: Run storage tests and confirm GREEN**

Run the Step 2 command. Expected: all selected tests pass.

- [x] **Step 5: Write failing projection/API tests**

Define expected JSON:

```python
{
    "documents": [
        {
            "document_version_id": DOCUMENT_VERSION,
            "title": "Protocol whitepaper",
            "source_filename": "whitepaper.pdf",
            "published_at": NOW.isoformat().replace("+00:00", "Z"),
            "chunk_sets": [
                {
                    "chunk_set_id": CHUNK_SET_ID,
                    "strategy_id": "parent_child",
                    "chunk_count": 8,
                    "index_version_id": str(INDEX_VERSION_ID),
                    "publication_id": PUBLICATION_ID,
                    "activated_at": NOW.isoformat().replace("+00:00", "Z"),
                    "is_current": True,
                }
            ],
        }
    ]
}
```

Assert empty results are `{"documents": []}`, wrong workspace returns no rows, and the endpoint requires normal IPC identity headers.

- [x] **Step 6: Implement typed projection models and endpoint**

In `research_projection.py`, add frozen, extra-forbid Pydantic models:

```python
class ResearchChunkSetOption(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    chunk_set_id: str
    strategy_id: str
    chunk_count: int = Field(ge=1, le=1_000_000)
    index_version_id: UUID
    publication_id: str
    activated_at: datetime
    is_current: bool = True


class ResearchEvidenceOption(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    document_version_id: str
    title: str
    source_filename: str | None = None
    published_at: datetime
    chunk_sets: tuple[ResearchChunkSetOption, ...]


class ResearchContextProjection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    documents: tuple[ResearchEvidenceOption, ...]
```

Add `ResearchProjectionService.list_context` and `assert_eligible`, retain the processing repository on `ResearchServices`, add the facade methods, extend `ResearchPort`, and add the authenticated GET route.

- [x] **Step 7: Run focused M1 verification**

```bash
RSI_ATLAS_TEST_DATABASE_URL="$(./infra/local/postgres.sh test-url)" \
  uv run pytest \
  packages/storage/tests/test_document_processing_repository.py \
  services/engine/tests/test_research_api.py -q
uv run ruff check packages/storage services/engine
uv run ruff format --check packages/storage services/engine
uv run mypy packages/storage services/engine
```

- [x] **Step 8: Commit M1**

```bash
git add \
  packages/storage/src/rsi_atlas_storage/document_processing_repository.py \
  packages/storage/tests/test_document_processing_repository.py \
  services/engine/src/rsi_atlas_engine/research_projection.py \
  services/engine/src/rsi_atlas_engine/research.py \
  services/engine/src/rsi_atlas_engine/api.py \
  services/engine/tests/test_research_api.py
git commit -m "feat(research): expose active evidence context"
```

### M2. Complete workflow detail and citation resolution

- **Goal:** Rehydrate the durable workflow and resolve each report citation to its exact packet/chunk evidence.
- **Files / systems:**
  - Modify: `services/engine/src/rsi_atlas_engine/research_projection.py`
  - Modify: `services/engine/src/rsi_atlas_engine/research.py`
  - Modify: `services/engine/src/rsi_atlas_engine/api.py`
  - Test: `services/engine/tests/test_research_api.py`
  - Test: `packages/storage/tests/test_workflow_repository.py`
- **Interfaces:**
  - Produces `ResearchProjectionService.workflow_detail(*, context, workflow_id) -> ResearchWorkflowDetail | None`.
  - `ResearchWorkflowDetail` contains `WorkflowCheckpoint`, `ResearchQuery | None`, `EvidencePacket | None`, `RetrievalAbstention | None`, `SpecialistFinding | None`, `ReportDraft | None`, resolved citations, issues, and `ReviewDecision | None`.
  - Extends existing GET workflow route to return `{"workflow": <ResearchWorkflowDetail>}`.
- **Changes:** Hydrate all stored payloads, resolve report citations against packet items and persisted chunk-set manifests, return bounded previews/ranks/pages, and parse the immutable review record.
- **Verification:** Tests cover every checkpoint stage, packet and abstention, resolved citation, missing packet item, excerpt-hash mismatch, missing chunk, missing workflow, and response-size bounds.
- **Expected result:** The native app receives one complete, trustworthy read model without reconstructing lineage.

#### Task 2 steps

- [x] **Step 1: Write failing detail-projection tests**

Test a complete attempt and assert:

```python
detail = projection.workflow_detail(context=context, workflow_id=workflow_id)
assert detail is not None
assert detail.query == query
assert detail.packet == packet
assert detail.abstention is None
assert detail.finding == finding
assert detail.report == report
assert detail.citations[0].chunk_id == report.citations[0].chunk_id
assert detail.citations[0].text_preview == packet.items[0].text_preview
assert detail.citations[0].page_numbers == (1,)
assert detail.issues == ()
```

Add separate tests expecting issue codes:

```python
assert {issue.code for issue in detail.issues} == {
    "citation_packet_item_missing",
    "citation_excerpt_hash_mismatch",
    "citation_chunk_missing",
}
```

- [x] **Step 2: Run the focused tests and confirm RED**

```bash
uv run pytest services/engine/tests/test_research_api.py \
  -k "workflow_detail or citation_resolution" -q
```

- [x] **Step 3: Implement detail models and resolution**

Add:

```python
class WorkflowIssue(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    code: Literal[
        "citation_packet_item_missing",
        "citation_excerpt_hash_mismatch",
        "citation_chunk_missing",
    ]
    detail: str = Field(min_length=1, max_length=240)
    citation_id: str | None = None


class ResolvedCitationTarget(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    citation_id: str
    assertion_id: str
    chunk_id: str
    document_version_id: str
    chunk_set_id: str
    publication_id: str
    locator: str
    excerpt_hash: str
    text_preview: str = Field(min_length=1, max_length=500)
    page_numbers: tuple[int, ...] = ()
    component_ranks: tuple[ComponentRank, ...]


class ResearchWorkflowDetail(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    checkpoint: WorkflowCheckpoint
    title: str
    query: ResearchQuery | None = None
    packet: EvidencePacket | None = None
    abstention: RetrievalAbstention | None = None
    finding: SpecialistFinding | None = None
    report: ReportDraft | None = None
    citations: tuple[ResolvedCitationTarget, ...] = ()
    issues: tuple[WorkflowIssue, ...] = ()
    review: ReviewDecision | None = None
```

Limit resolved citations to 256, use the packet preview rather than unbounded source text, and obtain `page_numbers` by finding the exact chunk id in the persisted `ChunkSetManifest`. When the checkpoint has a `run_id`, load the persisted research run and parse its `outcome` into exactly one of `packet` or `abstention`; do not infer abstention from a missing packet.

- [x] **Step 4: Update facade and GET route**

`ResearchFacade.get_workflow_detail` delegates to the projection service. The route returns 404 for a missing workflow and model-dumped JSON for a valid detail.

- [x] **Step 5: Run M2 tests and static checks**

```bash
RSI_ATLAS_TEST_DATABASE_URL="$(./infra/local/postgres.sh test-url)" \
  uv run pytest \
  services/engine/tests/test_research_api.py \
  packages/storage/tests/test_workflow_repository.py -q
uv run ruff check services/engine packages/storage
uv run ruff format --check services/engine packages/storage
uv run mypy services/engine packages/storage
```

- [x] **Step 6: Commit M2**

```bash
git add \
  services/engine/src/rsi_atlas_engine/research_projection.py \
  services/engine/src/rsi_atlas_engine/research.py \
  services/engine/src/rsi_atlas_engine/api.py \
  services/engine/tests/test_research_api.py \
  packages/storage/tests/test_workflow_repository.py
git commit -m "feat(research): project workflow evidence lineage"
```

### M3. Persisted resume and immutable decision command boundary

- **Goal:** Make resume/review independent of client-reconstructed payloads and allow only one immutable decision per report.
- **Files / systems:**
  - Create: `migrations/0013_immutable_report_review.sql`
  - Modify: `packages/storage/src/rsi_atlas_storage/retrieval_research_repository.py`
  - Modify: `packages/research/src/rsi_atlas_research/reports.py`
  - Modify: `packages/research/src/rsi_atlas_research/service.py`
  - Modify: `packages/research/src/rsi_atlas_research/workflow.py`
  - Modify: `services/engine/src/rsi_atlas_engine/research.py`
  - Modify: `services/engine/src/rsi_atlas_engine/api.py`
  - Test: `packages/storage/tests/test_postgres_integration.py`
  - Test: `packages/research/tests/test_workflow.py`
  - Test: `services/engine/tests/test_research_api.py`
- **Interfaces:**
  - Produces `RetrievalResearchRepository.get_review(*, context, report_id) -> ReviewDecision | None`.
  - Changes facade resume to `resume_workflow(*, context, workflow_id, action=None, rationale=None, decision_id=None, now=None)`.
  - Resume API body becomes `{}` for non-review resume or `{"action": "approve|reject", "rationale": "...", "decision_id": "<uuid>"}` for review.
- **Changes:** Load persisted query/title/report, validate the active checkpoint, trim rationale, block approval on workflow issues, enforce one review per report, and preserve idempotent completed retries.
- **Verification:** Tests cover restart resume without query payload, empty rationale, report mismatch, same retry, conflicting retry, concurrent decisions, unresolved-citation approval block, and unresolved-citation rejection.
- **Expected result:** A relaunched client can safely resume or decide using only workflow identity and analyst intent.

#### Task 3 steps

- [x] **Step 1: Write RED workflow/API tests**

Use a new facade instance over the same PostgreSQL database and assert:

```python
response = facade.resume_workflow(
    context=context,
    workflow_id=workflow_id,
    action=ReviewAction.APPROVE,
    rationale="Evidence and citation verified.",
    decision_id=decision_id,
    now=NOW,
)
assert response["checkpoint"]["step"] == "completed"
```

Then repeat the same call and assert the same completed checkpoint and one stored review. A call with `REJECT` must raise `ReviewDecisionConflictError`.

- [x] **Step 2: Run RED**

```bash
RSI_ATLAS_TEST_DATABASE_URL="$(./infra/local/postgres.sh test-url)" \
  uv run pytest \
  packages/research/tests/test_workflow.py \
  packages/storage/tests/test_postgres_integration.py \
  services/engine/tests/test_research_api.py \
  -k "persisted_resume or review_decision or review_conflict or rationale" -q
```

- [x] **Step 3: Add the database invariant**

`migrations/0013_immutable_report_review.sql` must fail closed if duplicate report decisions already exist, then add:

```sql
CREATE UNIQUE INDEX review_decisions_one_per_report
ON atlas_research.review_decisions (tenant_id, workspace_id, report_id);
```

Do not delete or rewrite an existing decision.

- [x] **Step 4: Implement repository review lookup/conflict mapping**

Add:

```python
class ReviewDecisionConflictError(RuntimeError):
    """A report already has a different immutable review decision."""


def get_review(
    self,
    *,
    context: ArtifactCommandContext,
    report_id: str,
) -> ReviewDecision | None:
    ...
```

Map the unique violation to `ReviewDecisionConflictError`; do not swallow other database failures.

- [x] **Step 5: Implement server-owned resume/review**

The facade loads the `WorkflowAttempt`, requires its stored query and title, validates workflow/context identity, and builds `ReviewDecision` from stored report plus analyst intent. Approval calls `workflow_detail` first and rejects nonempty citation issues. Rejection remains available so an analyst can reject a broken draft.

- [x] **Step 6: Narrow the API payload**

Reject unknown keys and require both `action` and nonblank `rationale` together. Convert domain conflicts to HTTP 409, invalid intent to 422, missing workflow to 404, and unavailable storage to 503.

- [x] **Step 7: Run M3 verification**

Run the Step 2 command without `-k`, then:

```bash
uv run ruff check packages/research packages/storage services/engine
uv run ruff format --check packages/research packages/storage services/engine
uv run mypy packages/research packages/storage services/engine
```

- [x] **Step 8: Commit M3**

```bash
git add \
  migrations/0013_immutable_report_review.sql \
  packages/storage/src/rsi_atlas_storage/retrieval_research_repository.py \
  packages/storage/tests/test_postgres_integration.py \
  packages/research/src/rsi_atlas_research/workflow.py \
  packages/research/tests/test_workflow.py \
  services/engine/src/rsi_atlas_engine/research.py \
  services/engine/src/rsi_atlas_engine/api.py \
  services/engine/tests/test_research_api.py
git commit -m "fix(research): resume from durable analyst state"
```

### M4. Typed Swift research client

- **Goal:** Give Swift complete typed context/detail models and command methods without mixing them into unrelated workspace surfaces.
- **Files / systems:**
  - Create: `apps/macos/Sources/RSIAtlasCore/Models/ResearchWorkspaceModels.swift`
  - Create: `apps/macos/Sources/RSIAtlasCore/Services/ResearchWorkflowClient.swift`
  - Modify: `apps/macos/Sources/RSIAtlasCore/Models/WorkspaceSurfaceModels.swift`
  - Modify: `apps/macos/Sources/RSIAtlasCore/Services/WorkspaceSurfaceClients.swift`
  - Create: `apps/macos/Tests/RSIAtlasCoreTests/Fixtures/research_context_v1.json`
  - Create: `apps/macos/Tests/RSIAtlasCoreTests/Fixtures/research_workflow_detail_v1.json`
  - Create: `apps/macos/Tests/RSIAtlasCoreTests/ResearchWorkspaceDecodingTests.swift`
  - Create: `apps/macos/Tests/RSIAtlasCoreTests/ResearchWorkflowClientTests.swift`
- **Interfaces:**
  - `ResearchWorkflowing.context()`, `detail(workflowID:)`, `start(_:)`, `resume(workflowID:)`, `decide(workflowID:action:rationale:decisionID:)`, and `list()`.
  - Typed models mirror every projection field and use enums for workflow step, review action, issue code, coverage status, and UI state inputs.
- **Changes:** Move existing research-only DTO/client code into focused files, add complete decoding, use the narrowed command payload, and preserve existing IPC size/authentication behavior.
- **Verification:** Fixture decoding and URLProtocol-backed client tests prove routes, headers, body shape, unknown/malformed contracts, 404/409/422 mapping, and the 2 MiB response limit.
- **Expected result:** The store receives trustworthy, typed research state and sends no reconstructed domain payload.

#### Task 4 steps

- [x] **Step 1: Add frozen JSON fixtures and failing decoding tests**

Assert:

```swift
let context = try decoder.decode(ResearchContextProjection.self, from: data)
#expect(context.documents.count == 1)
#expect(context.documents[0].chunkSets[0].isCurrent)

let detail = try decoder.decode(ResearchWorkflowDetail.self, from: detailData)
#expect(detail.checkpoint.step == .awaitingHuman)
#expect(detail.report?.assertions.count == 1)
#expect(detail.citations[0].pageNumbers == [1])
#expect(detail.issues.isEmpty)
```

- [x] **Step 2: Run RED Swift tests**

```bash
swift test --package-path apps/macos \
  --filter ResearchWorkspaceDecodingTests
```

- [x] **Step 3: Implement research DTOs**

Use `Codable`, `Sendable`, `Equatable`, and `Identifiable` where applicable. Define coding keys explicitly. Do not decode arbitrary report/citation payloads as `[String: JSONValue]`.

- [x] **Step 4: Add failing client request tests**

Assert the exact paths:

```text
GET  /v1/workspaces/{id}/research-context
GET  /v1/workspaces/{id}/research/workflows/{workflow_id}
POST /v1/workspaces/{id}/research/workflows:start
POST /v1/workspaces/{id}/research/workflows/{workflow_id}:resume
```

Review JSON contains only `action`, `rationale`, and `decision_id`.

- [x] **Step 5: Implement focused client and protocol**

```swift
public protocol ResearchWorkflowing: Sendable {
    func context() async throws -> ResearchContextProjection
    func detail(workflowID: UUID) async throws -> ResearchWorkflowDetail
    func start(_ request: ResearchStartRequest) async throws -> ResearchWorkflowResponse
    func resume(workflowID: UUID) async throws -> ResearchWorkflowResponse
    func decide(
        workflowID: UUID,
        action: ResearchReviewAction,
        rationale: String,
        decisionID: UUID
    ) async throws -> ResearchWorkflowResponse
    func list() async throws -> [ResearchWorkflowAttempt]
}
```

- [x] **Step 6: Run M4 verification**

```bash
swift test --package-path apps/macos \
  --filter ResearchWorkspaceDecodingTests
swift test --package-path apps/macos \
  --filter ResearchWorkflowClientTests
swift build --package-path apps/macos --product RSIAtlas
```

- [x] **Step 7: Commit M4**

```bash
git add apps/macos/Sources/RSIAtlasCore apps/macos/Tests/RSIAtlasCoreTests
git commit -m "feat(macos): add typed research workspace client"
```

### M5. Explicit Research Canvas state machine

- **Goal:** Safely select evidence, restore durable workflows, retain recoverable state, and require analyst rationale.
- **Files / systems:**
  - Create: `apps/macos/Sources/RSIAtlasCore/Stores/ResearchCanvasStore.swift`
  - Modify: `apps/macos/Sources/RSIAtlasCore/Stores/WorkspaceSurfaceStores.swift`
  - Create: `apps/macos/Tests/RSIAtlasCoreTests/ResearchCanvasStoreTests.swift`
- **Interfaces:**
  - Produces `ResearchCanvasPhase`.
  - Produces `load()`, `selectDocument(_:)`, `selectChunkSet(_:)`, `start()`, `openWorkflow(_:)`, `resume()`, `selectCitation(_:)`, and `decide(_:)`.
- **Changes:** Replace pasted ids and `lastRequest` with typed selections and durable detail, preserve last successful data on read errors, implement safe auto-selection, and retain a decision UUID across retries.
- **Verification:** Store tests cover empty/single/ambiguous context, selection preservation, stale selection, start guard, abstention, interrupted resume, rationale validation, retry identity, completed/conflicting decision, and refresh failure.
- **Expected result:** UI rendering becomes a pure function of explicit, testable store state.

#### Task 5 steps

- [x] **Step 1: Write failing store tests with a recording fake**

Cover:

```swift
await store.load()
#expect(store.selectedDocument?.documentVersionID == onlyDocumentID)
#expect(store.selectedChunkSet?.chunkSetID == onlyChunkSetID)

await ambiguousStore.load()
#expect(ambiguousStore.selectedDocument == nil)
#expect(ambiguousStore.canStart == false)

store.updateRationale("   ")
#expect(store.canDecide == false)
```

For retry, assert two failed/successive `decide(.approve)` calls use the same `decisionID`.

- [x] **Step 2: Run RED**

```bash
swift test --package-path apps/macos --filter ResearchCanvasStoreTests
```

- [x] **Step 3: Implement the phase model**

```swift
public enum ResearchCanvasPhase: Sendable, Equatable {
    case loadingContext
    case contextUnavailable(message: String)
    case ready
    case starting
    case running
    case interrupted
    case awaitingReview
    case deciding
    case completed
    case abstained(reason: String)
    case failedRecoverably(message: String)
}
```

Preserve `context`, `detail`, selections, and draft inputs independently from the phase so a retryable error does not blank the workspace.

- [x] **Step 4: Implement safe selection and durable operations**

Auto-select only one valid pair, preserve an explicit eligible selection across refresh, fetch detail after every command, and restore the newest recent workflow without automatically resuming or deciding.

- [x] **Step 5: Run M5 verification**

```bash
swift test --package-path apps/macos --filter ResearchCanvasStoreTests
swift test --package-path apps/macos
```

- [x] **Step 6: Commit M5**

```bash
git add \
  apps/macos/Sources/RSIAtlasCore/Stores/ResearchCanvasStore.swift \
  apps/macos/Sources/RSIAtlasCore/Stores/WorkspaceSurfaceStores.swift \
  apps/macos/Tests/RSIAtlasCoreTests/ResearchCanvasStoreTests.swift
git commit -m "feat(macos): model durable research canvas state"
```

### M6. Native three-pane Research Canvas

- **Goal:** Make the complete deterministic research workflow usable and inspectable at 860-point minimum and typical window widths.
- **Files / systems:**
  - Create: `apps/macos/Sources/RSIAtlasApp/Views/ResearchCanvasView.swift`
  - Modify: `apps/macos/Sources/RSIAtlasApp/Views/ResearchSurfaces.swift`
  - Modify: `apps/macos/Sources/RSIAtlasApp/Views/ContentView.swift`
  - Create: `apps/macos/Tests/RSIAtlasAppTests/ResearchCanvasPresentationTests.swift`
- **Interfaces:**
  - `ResearchCanvasView(store:onOpenEvidence:onOpenChunks:)`.
  - Stable accessibility identifiers under `research.evidence.*`, `research.workflow.*`, `research.report.*`, and `research.citation.*`.
- **Changes:** Implement evidence list, research form/stages/finding, report/assertion/citation inspector, rationale review controls, recent workflow reopening, inspector collapse, empty/error/retry states, and navigation callbacks.
- **Verification:** Presentation tests plus a built app at compact/typical size, light/dark, increased contrast, and reduced motion.
- **Expected result:** The analyst can operate the slice without seeing or copying opaque IDs.

#### Task 6 steps

- [x] **Step 1: Write failing presentation tests**

Test pure helpers/presentation models for:

```swift
#expect(ResearchCanvasCopy.startDisabledReason(
    query: "Question",
    selectedDocument: nil,
    selectedChunkSet: nil
) == "Select published evidence before starting.")

#expect(ResearchCanvasCopy.reviewStatus(detail) == "Awaiting analyst review")
#expect(ResearchCanvasCopy.issueLabel(.citationChunkMissing) ==
    "The cited source chunk is unavailable. Approval is blocked.")
```

- [x] **Step 2: Run RED**

```bash
swift test --package-path apps/macos \
  --filter ResearchCanvasPresentationTests
```

- [x] **Step 3: Implement the view**

Use `HSplitView` for the leading and center panes and an inspector or conditional trailing pane. The minimum-width layout must keep:

- selected evidence summary;
- query/title;
- primary workflow action;
- status/error text.

Do not use color as the sole status indicator. Add labels and identifiers to every actionable or selectable item.

- [x] **Step 4: Wire navigation callbacks**

`ContentView` changes the existing `WorkspaceDestination` to Evidence Import or Chunk Inspector when the corresponding empty-state action is chosen. No new navigation architecture is introduced.

- [x] **Step 5: Run M6 tests/build**

```bash
swift test --package-path apps/macos
swift build --package-path apps/macos --product RSIAtlas
git diff --check
```

- [x] **Step 6: Commit M6**

```bash
git add \
  apps/macos/Sources/RSIAtlasApp/Views/ResearchCanvasView.swift \
  apps/macos/Sources/RSIAtlasApp/Views/ResearchSurfaces.swift \
  apps/macos/Sources/RSIAtlasApp/Views/ContentView.swift \
  apps/macos/Tests/RSIAtlasAppTests/ResearchCanvasPresentationTests.swift
git commit -m "feat(macos): build cited research workspace"
```

### M7. PostgreSQL integration, real-app E2E, and truthful evidence

- **Goal:** Prove the complete slice locally from processed PDF to persisted analyst decision through the real native app.
- **Files / systems:**
  - Create: `services/engine/tests/test_evidence_research_report_e2e.py`
  - Create after execution: `docs/verification/2026-07-28-evidence-research-report-e2e.md`
  - Modify after evidence: `docs/acceptance-matrix.md`
  - Modify after evidence: `docs/production-plan.md`
  - Modify: `plans/active/2026-07-28-evidence-research-report.md`
- **Interfaces:** No new production interface. This milestone consumes the exact APIs and UI from M1–M6.
- **Changes:** Add one PostgreSQL-backed vertical test, run full local regression, build/launch the app with isolated data and authenticated UDS, execute the user path, capture evidence, and update only proven acceptance claims.
- **Verification:** Full commands and manual scenario below.
- **Expected result:** Either the complete workflow passes with captured evidence or the plan records the exact first blocker without overstating readiness.

#### Task 7 steps

- [x] **Step 1: Write the failing PostgreSQL vertical test**

The test must:

```text
admit whitepaper_single_column.pdf
→ process canonical pages
→ create and publish one chunk set/index
→ GET research-context and select returned ids
→ start workflow
→ assert awaiting_human with resolved citation and zero issues
→ construct a new facade over the same database
→ approve using only context/workflow/action/rationale/decision id
→ assert completed plus one persisted review
```

- [x] **Step 2: Run RED then implement only missing integration glue**

```bash
RSI_ATLAS_TEST_DATABASE_URL="$(./infra/local/postgres.sh test-url)" \
  uv run pytest \
  services/engine/tests/test_evidence_research_report_e2e.py -q
```

Expected initial failure must identify missing integration glue, not external signing/CI.

- [x] **Step 3: Run focused product suites**

```bash
RSI_ATLAS_TEST_DATABASE_URL="$(./infra/local/postgres.sh test-url)" \
  uv run pytest \
  packages/storage/tests \
  packages/research/tests \
  packages/retrieval/tests \
  services/engine/tests/test_research_api.py \
  services/engine/tests/test_evidence_research_report_e2e.py -q
swift test --package-path apps/macos
swift build --package-path apps/macos --product RSIAtlas
```

- [x] **Step 4: Run full local regression**

```bash
./script/codex_full_regression.sh
git diff --check
```

Passing means local repository evidence only. Hosted CI is intentionally ignored.

- [x] **Step 5: Build and launch an isolated real app**

Use an isolated data root, authenticated UDS, and the latest local tree:

```bash
RSI_ATLAS_DATA_ROOT="$HOME/Library/Application Support/ai.rsitech.RSIAtlas-E2E-20260728" \
  ./script/build_and_run.sh --release-ipc
```

Do not reuse personal research data. The root and its ancestors must be owner-private; `/private/tmp`
is invalid for the release-IPC boundary. Confirm the visible RSI Atlas window and authenticated
engine readiness.

- [ ] **Step 6: Complete the native scenario**

With the bounded fixture:

1. import and process `services/engine/tests/fixtures/minimal.pdf`;
2. open Research Canvas;
3. verify the published evidence is discoverable without pasted ids;
4. enter a material question and start;
5. inspect the plan, coverage, finding, assertion, and exact citation;
6. quit while awaiting review;
7. relaunch with the same isolated data root;
8. reopen the workflow and verify its persisted detail;
9. enter rationale and approve;
10. relaunch and verify the completed immutable review;
11. repeat the same decision attempt and verify it returns the accepted decision idempotently without a second record.

- [ ] **Step 7: Verify accessibility/layout and zero egress**

Exercise:

- [ ] 860×600 and 1120×760 windows;
- [ ] light, dark, increased contrast, and reduced motion;
- [ ] keyboard traversal through evidence, question, start, citations, rationale, and decision;
- [ ] VoiceOver labels for every pane/action;
- [ ] engine/app logs after import, research, restart, and decision;
- [x] development-component zero-egress verifier: external TCP/mDNS denied, exact authenticated
  owner-private UDS allowed, and the real debug SwiftUI app exited normally. Signed-artifact proof
  remains a separate release gate.

- [x] **Step 8: Record evidence and update truth docs**

The verification report records exact commit, commands, fixture, workspace isolation, scenario matrix, screenshots/log locations, failures/fixes, and readiness boundary. Update `docs/acceptance-matrix.md` only for criteria directly proven. Do not close model, multi-chain, monitoring, signing, release, or complete-production criteria.

- [x] **Step 9: Commit M7**

```bash
git add \
  services/engine/tests/test_evidence_research_report_e2e.py \
  docs/verification/2026-07-28-evidence-research-report-e2e.md \
  docs/acceptance-matrix.md \
  docs/production-plan.md \
  plans/active/2026-07-28-evidence-research-report.md
git commit -m "test(research): prove native cited workflow"
```

## Verification

- `RSI_ATLAS_TEST_DATABASE_URL="$(./infra/local/postgres.sh test-url)" uv run pytest services/engine/tests/test_evidence_research_report_e2e.py -q`
- `RSI_ATLAS_TEST_DATABASE_URL="$(./infra/local/postgres.sh test-url)" uv run pytest packages/storage/tests packages/research/tests packages/retrieval/tests services/engine/tests/test_research_api.py -q`
- `swift test --package-path apps/macos`
- `swift build --package-path apps/macos --product RSIAtlas`
- `./script/codex_full_regression.sh`
- `git diff --check`
- Manual smoke: isolated fixture import → context discovery → research → exact citation inspection → quit/relaunch → approve with rationale → relaunch → immutable decision.
- Runtime evidence: authenticated UDS, PostgreSQL persistence, bounded IPC responses, clean shutdown, no external network destination, and no personal workspace data.

## Decision Log

- 2026-07-28: Exclude GitHub Actions, Developer ID, signing, notarization, and publication so this slice measures product behavior only.
- 2026-07-28: Choose a backend read projection plus existing commands instead of Swift endpoint stitching or a workflow rewrite; policy and lineage remain engine-owned.
- 2026-07-28: Auto-select evidence only when one eligible document/chunk-set pair exists; ambiguity requires analyst intent.
- 2026-07-28: Resume and review load persisted workflow payloads; client-reconstructed query/report payloads are removed from the command boundary.
- 2026-07-28: Approval is blocked by unresolved citation lineage; rejection remains available.
- 2026-07-28: Use inline execution because multi-agent delegation is not authorized in the current runtime policy.
- 2026-07-28: Use an owner-private Application Support runtime root. A `/private/tmp` root fails the exact release-IPC ancestor policy even when its child directory is mode `0700`.
- 2026-07-28: Keep main integration conditional. Repository-green evidence does not override a visibly blocked resource policy or an unexercised final native review interaction.

## Progress Log

- 2026-07-28: Approved design committed at `d52556d617a841abb71ecf4dc4940bfb5fe32d1a`.
- 2026-07-28: Implementation plan self-reviewed against the approved design; corrected abstention projection, SQL lint scope, and decision-retry acceptance wording.
- 2026-07-28: M1 implemented test-first. Active evidence discovery, typed context projection, workspace identity enforcement, eligibility validation, focused tests, Ruff, formatting, and mypy pass.
- 2026-07-28: M2 implemented test-first. Workflow payloads, persisted packet/abstention outcomes, report lineage, page-level citation targets, explicit blocking issues, typed GET/404 behavior, PostgreSQL workflow regression, Ruff, formatting, and mypy pass.
- 2026-07-28: M3 implemented test-first. Resume/review now use persisted inputs, client decision identities flow end to end, approval fails closed on citation issues, rejection remains available, one review per report is database-enforced, same retries are idempotent, conflicting and concurrent decisions are rejected, and 79 focused tests plus static checks pass.
- 2026-07-28: M4 native decoding slice started test-first. Frozen context/detail fixtures and typed Swift projections pass; workflow state is now an enum instead of an unchecked string. Client request tests and focused client extraction remain pending.
- 2026-07-28: M4 completed. The focused native client now covers context, workflow detail, start, durable resume, review intent, and list routes; request tests prove identity headers, exact JSON boundaries, typed error mapping, and the 2 MiB response limit. The obsolete reconstructed query/report decision payload is no longer sent.
- 2026-07-28: M5 completed. Research Canvas now has an explicit durable state machine, active-evidence selection with safe single-pair auto-selection, refresh preservation, workflow reopening, citation selection, rationale validation, approval issue blocking, and stable decision identity across retries. The complete Swift package passes 64 tests across 16 suites.
- 2026-07-28: M6 completed. The native Research Canvas now uses a published-evidence sidebar, workflow/finding canvas, and cited-report inspector with compact-width adaptation, rationale-gated review, exact citation actions, recent workflow reopening, navigation callbacks, semantic styling, keyboard start, and stable accessibility namespaces. The complete Swift package passes 67 tests across 17 suites.
- 2026-07-28: M7 automated and packaged-runtime work completed except for the final native review click and full accessibility/appearance matrix. PostgreSQL vertical proof passes; the full local gate passes with 1326 Python tests plus 1 optional skip and 70 Swift tests. Native import, processing, explicit research preparation, discovery, restart, and persisted report rendering passed over authenticated UDS. The review contract completed idempotently with three citations and zero issues.
- 2026-07-28: Runtime verification found and closed four defects: Evidence lacked a native chunk/index/publish bridge; the sandbox runner clobbered Uvicorn descriptor 3; Swift rejected canonical `dense_document`; and new publication paths were double-encoded. The Command Center still correctly blocks because host swap exceeds policy, and Codex Computer Use raised an unapproved macOS screen-capture permission prompt before the final native Approve click.
- 2026-07-28: M7 implementation and regression evidence committed at `876bef9`; Steps 6–7 remain intentionally open until the native final-click and full accessibility/appearance/zero-egress runtime matrix are exercised under a healthy resource policy.
- 2026-08-03: The real zero-egress attempt exposed Uvicorn's `0666` socket creation. Atlas now
  pre-binds and verifies a `0600` release UDS before passing its descriptor to Uvicorn. The exact
  debug app passed the offline sandbox using debug-only external-engine and timed-exit arguments;
  external TCP and mDNS were denied and only the exact UDS was allowed. Step 7 remains open for
  literal UI/accessibility/appearance and signed-artifact evidence.
- 2026-08-03: Exact commit `b2b7342` passed the complete repository gate with 1,437 Python tests,
  one optional ONNX skip, all 78 Swift tests, the Swift product build, lock validation, Ruff/format,
  strict mypy, and parser dependency governance.

## Rollback / Recovery

- **If M1–M2 fail:** revert only projection commits; existing workflow commands and Research Canvas remain operational.
- **If M3 migration fails:** stop before applying it to non-disposable data, preserve existing review rows, and repair the uniqueness preflight. Never delete or rewrite review history.
- **If Swift M4–M6 fail:** revert the native commits; backend projections remain harmless authenticated read endpoints.
- **If real-app verification exposes a defect:** record the exact failed interaction, fix the smallest owning milestone, rerun that interaction and its parent workflow, then rerun full local regression.
- **Safe fallback:** retain canonical `main` plus the committed design/plan and make no public-release claim. Do not discard user work or personal research data.
