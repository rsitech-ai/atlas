# Subject Claim Authority Reflection

## Task

- **ID / title:** Production closure — canonical Claims and Contradictions dossier authority
- **Date:** 2026-08-03
- **Scope:** Durable report-graph projections, strict API/Swift contracts, and native dossier cards.
- **Authority boundary:** Local code, tests, runtime evidence, and commits only; no push or release.

## Success and Risk

- **Success criteria:** Claims preserve exact workflow, report, assertion, citation, conflict, and
  review authority; Contradictions appears only for explicit contradictory evidence.
- **Hypothesis 1:** A separate mutable fact store is required for dossier claims.
- **Hypothesis 2:** The current persisted workflow report graph is the authoritative claim source.
- **Hypothesis 3:** Assertion identity alone is sufficient for native list identity.
- **Rollback path:** Remove the two read projections/routes and native cards; existing research
  workflow/report persistence remains unchanged.

## Candidate Directions

| Candidate | Expected benefit | Main risk | Evidence before choice | Decision |
|---|---|---|---|---|
| New claim/fact table | Direct dossier query | Duplicates report truth and creates review/citation drift | Existing append-only report, citation, workflow, and review stores | Rejected |
| Infer claims and contradictions from prose | Minimal persistence work | Invents structure and conflict classification | Report contracts already carry atomic assertions and explicit contradictory chunk IDs | Rejected |
| Project the current subject-scoped report graph | Reuses governed evidence and review authority | Requires strict cross-object validation | Restart E2E and repository schema | Retained |

## Evidence

- **First meaningful failure signal:** A post-gate review showed that the same content-addressed
  assertion may legitimately occur in two distinct workflow/report graphs, so assertion ID alone
  would make the native authority unavailable.
- **Commands or runtime checks:** Focused red-green projection, API, PostgreSQL repository, Swift
  decoder/client/store/presentation tests; real ingest-to-approved-report facade-restart E2E; two
  complete exact-tree repository gates.
- **What the evidence ruled in or out:** No second fact store or prose inference is needed; native
  record identity must bind workflow, report, and assertion while preserving the assertion ID.

## Decision

- **Root cause or remaining unknown:** Claims already exist as typed report assertions, but their
  authority is report-specific because workflow state and immutable review decisions can differ.
- **Retained fix / direction:** Query current subject-scoped workflow reports, validate every
  context/report/assertion/citation/review edge, project Claims from all subject assertions, and
  project Contradictions only when `contradictory_chunk_ids` is non-empty.
- **Why alternatives were rejected:** A second store would drift; prose classification would invent
  facts; assertion-only UI identity would collapse distinct reviewed report graphs.
- **Residual risk:** Production data/model qualification and literal native accessibility/appearance
  evidence remain open; an empty Contradictions result proves absence of explicit stored conflict,
  not universal agreement.
- **Rollback trigger:** Any cross-workspace graph, unmatched citation/chunk, inferred contradiction,
  lost review state, or collision between distinct report graphs.

## Reusable Lesson

- **Pattern to retain:** Derive dossier views from the narrowest existing governed authority and
  preserve its full provenance rather than creating a convenience source of truth.
- **Pattern to avoid:** Treating content identity as presentation identity when lifecycle/review
  context changes the meaning of the record.
- **Where it applies next:** Tokenomics, Security, Governance, Treasury, and Development dossiers.
