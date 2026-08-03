# RSI Atlas Production Closure ExecPlan

## Goal

- User-visible outcome: RSI Atlas satisfies the approved production specification as a local-first macOS research product, with every applicable Section 33 criterion and Appendix D evidence row proven against the release artifact.
- How to see it working: on a clean supported Mac, install and launch the signed/notarized app; import evidence; prepare and research it; inspect exact citations; survive quit, crash, and restart; record one immutable analyst decision; exercise monitoring, comparison, recovery, evaluation, and governed integrations; verify zero unexpected egress; and reproduce the result from the repository and release provenance.
- Authority boundary: local inspection, code changes, isolated runtimes, builds, tests, scoped branches, and local commits are authorized. Pushes, PRs, public releases, account changes, purchases, external messages, and other external writes require explicit task-specific approval. Apple credentials, owner-sealed corpora, and real-device/account actions remain owner gates; local work continues until one is the first real blocker.

## Current State

- Relevant paths:
  - Normative specification: `docs/superpowers/specs/2026-07-18-rsi-atlas-design.md`, especially Section 33 and Appendix D.
  - Live ledger: `docs/acceptance-matrix.md`.
  - Delivery roadmap: `docs/superpowers/plans/2026-07-18-full-product-delivery-roadmap.md`.
  - Current native workflow plan: `plans/active/2026-07-28-evidence-research-report.md`.
  - Runtime evidence: `docs/verification/2026-07-28-evidence-research-report-e2e.md`.
- Existing behavior:
  - PR #4 is merged at `14ed561`; source is clean on `main` and the production-closure branch starts from that commit.
  - The complete repository gate last passed with 1,327 Python tests, one optional ONNX skip, 70 Swift tests, and a Swift product build.
  - A real authenticated-UDS workflow imported, canonicalized, chunked, indexed, activated, researched, survived restart, rendered three resolved citations, and completed an idempotent review through the engine contract.
  - The literal native Approve interaction, complete accessibility/layout matrix, and zero-egress capture remain open.
  - The 2026-08-03 doctor state is `unsafe`: PostgreSQL is stopped, offline policy is unverified, resource policy is blocked, and the model registry is degraded.
- Constraints:
  - Strict Offline remains the default. No invented remote fallback.
  - Raw evidence, derivations, reviews, and promotion decisions remain immutable and workspace/tenant scoped.
  - Acceptance moves to `Proven` only from current source, automated, runtime, and release-artifact evidence appropriate to the criterion.
  - Disk headroom is about 46 GiB; cold builds, model artifacts, and duplicate packages require an explicit capacity preflight and bounded cleanup.

## Target State

- Desired behavior:
  - All 134 applicable criteria are expanded into an auditable ledger with an owner, implementation location, automated proof, runtime proof, artifact proof, and current verdict.
  - Native evidence, research, reports, monitoring, comparison, evaluation, Codex, recovery, and settings flows are complete, accessible, restart-safe, and truthful.
  - Parser/OCR, chunking, retrieval/reranking, numerical/citation integrity, models/judges, multi-chain/market ingestion, monitoring, observability, backup/recovery, and zero-egress policies are production-qualified using frozen governed evidence.
  - The final app is reproducibly packaged, nested-code signed, notarized, stapled, Gatekeeper-accepted, clean-machine tested, and published only after explicit approval.
- Non-goals:
  - Weakening resource, privacy, licensing, model, evaluation, or release gates to obtain a green label.
  - Treating synthetic fixtures, an unsigned app, loopback-only tests, or local API success as production acceptance.
  - Performing external publication or account mutations without explicit approval.

## Risks and Failure Modes

- The grouped acceptance matrix can hide missing individual requirements; expand it before claiming coverage.
- Host swap/disk pressure can make runtime and cold-package evidence invalid or incomplete.
- A shared local IPC token does not replace tenant/workspace authorization; every query-bearing boundary must validate both.
- Native automation can report API success without clicking the visible control or exercising accessibility focus.
- Deterministic development models, synthetic corpora, and heuristic judges can be mislabeled as production-qualified.
- Live providers can introduce egress, rate-limit, reorg, sequence-gap, timestamp, and licensing failures.
- Packaging can pass while nested binaries, entitlements, embedded Python, PostgreSQL, or pgvector are unsigned or mutable.
- External Apple/account gates can block final distribution even when repository and runtime work are complete.

## Milestones

### M0. Expand the truth ledger and capture a fresh baseline

- Goal: map every Section 33 criterion and Appendix D row to exact current evidence and the next closing action.
- Files / systems: normative spec, `docs/acceptance-matrix.md`, phase plans, runtime doctor, Git state, disk/resource state.
- Changes: create a machine-checkable criterion ledger without promoting any status; reconcile stale pre-merge wording; record current exact-head and runtime state.
- Verification: ledger row-count/schema check; no `Proven` row without required evidence links; `git diff --check`.
- Expected result: an ordered backlog where every unproven criterion has a concrete code/test/runtime/artifact action or an explicit owner gate.

### M1. Close the native evidence-to-review workflow

- Goal: finish the two unchecked steps in the evidence/research plan and remove remaining authorization inconsistencies.
- Files / systems: research API context validation, Swift accessibility identifiers/state, native UI automation, isolated Application Support runtime, PostgreSQL, authenticated UDS.
- Changes: centralize tenant/workspace validation across research endpoints; add an automated native restart/review/idempotency scenario where platform tooling permits; exercise the literal rationale and Approve/Reject controls.
- Verification: focused red-green API tests; Swift tests; native import-to-review run; post-decision relaunch; one decision row; engine/app logs clean.
- Expected result: the native application, not only the API, proves the durable cited-review contract.

### M2. Accessibility, adaptation, and zero-egress closure

- Goal: prove the user workflow at required sizes and assistive settings with no unexpected network destination.
- Files / systems: SwiftUI views/tests, macOS accessibility tooling, socket/process capture, runtime logs.
- Changes: fix any focus, label, contrast, scaling, reduced-motion, clipping, or cancellation defects; add repeatable evidence capture.
- Verification: 860x600 and 1120x760; Light/Dark; increased contrast; reduced motion; keyboard-only; VoiceOver; strict-offline socket capture.
- Expected result: Product/UX and native/zero-egress evidence can advance only for the paths actually exercised.

### M2A. Native visibility presets

- Goal: add the Analyst, Advanced, and Engineering visibility control required by criterion 2
  without exposing placeholder destinations or implying that missing Studio modules exist.
- Files / systems: native navigation models, persisted SwiftUI state, sidebar presentation,
  accessibility identifiers, and focused Swift tests.
- Changes: define closed preset semantics over currently installed destinations; persist the chosen
  preset; normalize a now-hidden selection safely; present an accessible sidebar selector and
  concise scope explanation.
- Verification: red-green preset mapping/fallback tests; complete Swift tests and product build;
  focused visual/accessibility inspection when macOS UI control permission is available.
- Expected result: the preset control is repo-ready and truthful for installed workspaces. Criterion
  2 remains `not_proven` until the complete Engineering Studio visibility surface and release
  artifact interaction evidence exist.

### M2B. Command Center workspace overview

- Goal: make criterion 3's dashboard categories visible from authoritative workspace data rather
  than treating runtime component health as a substitute for workflows, source freshness, alerts,
  and regression state.
- Files / systems: strict contracts, research/collector/monitoring read projections, authenticated
  workspace API, Swift client/store, and native Command Center sections.
- Changes: add a read-only overview with disjoint workflow/source/alert counts and exact latest
  timestamps; report regression qualification as explicitly unavailable until durable governed run
  evidence exists; keep model/resource evidence sourced from the existing runtime status.
- Verification: contract invariants; tenant/workspace API isolation; PostgreSQL-backed aggregation;
  strict Swift decoding/client/store tests; native empty/loaded/unavailable states; complete gates.
- Expected result: Command Center truthfully reports every criterion 3 category, while criterion 3
  remains `not_proven` until source/alert/regression production authorities and release runtime are
  fully qualified.

### M2C. Canonical subjects and Protocols & Assets workspace

- Goal: establish the missing subject-centered authority required by criterion 4 before exposing a
  native Protocols & Assets destination.
- Files / systems: strict domain contracts, append-only PostgreSQL subject/relationship registry,
  workspace-scoped API, existing document/research/observation/monitoring projections, Swift
  client/store, and native dossier navigation.
- Changes: register immutable canonical subjects with type, aliases, external and chain identifiers,
  validity, confidence, resolution decision, and evidence; record typed evidenced relationships;
  reject silent alias merges and cross-workspace identity reuse; then compose subject dossiers from
  authoritative existing stores with explicit unavailable states for missing category authority.
- Verification: contract red-green tests; migration immutability, idempotency/conflict, alias
  collision, relationship, and workspace-isolation tests; exact API identity; strict Swift decode,
  cancellation/latest-wins; real subject registration and dossier reload over authenticated UDS.
- Expected result: Protocols & Assets becomes a real subject/dossier workspace rather than twelve
  decorative tabs. Criterion 4 remains `not_proven` until every named category has production
  authority, native inspection, and signed-artifact evidence.

### M3. Production document intelligence and retrieval qualification

- Goal: qualify born-digital and scanned PDF paths, five chunkers, retrieval, reranking, abstention, injection resistance, and citation/numerical integrity.
- Files / systems: Phase 2B-2D and Phase 3 packages, frozen corpora, parser/model governance, evaluation harness.
- Changes: close the two Phase 2B and one Phase 2D open steps; add OCR/interrupt-resume where licensed and offline; create owner-sealed promotion inputs; calibrate thresholds and rollback policies.
- Verification: frozen development/calibration/holdout runs; corrupted/adversarial PDFs; retrieval and citation goldens; resource and zero-egress captures.
- Expected result: document/retrieval components receive versioned production policies or remain explicitly blocked on owner-sealed evidence.

### M4. Models, evaluation, numerical integrity, and citation judges

- Goal: admit production-qualified local components with calibrated deterministic-first evaluation.
- Files / systems: model registry, evaluation datasets, promotion gates, judge calibration, report calculations and revalidation.
- Changes: freeze labelled datasets; evaluate model/resource/license candidates; add exact numerical manifests, units/as-of checks, citation entailment calibration, OOM/load/unload recovery, and rollback.
- Verification: leakage-controlled holdout/shadow runs with confidence intervals and hardware-class evidence.
- Expected result: selected models/judges are production-qualified for explicit tasks, or the product fails closed with an honest unavailable state.

### M5. Live multi-chain, market-data, and monitoring qualification

- Goal: prove governed Bitcoin, EVM, Solana, market, governance, and protocol ingestion plus continuous monitoring/comparison.
- Files / systems: collectors, raw envelopes, bitemporal storage, reorg/gap handling, provider policies, monitoring and native comparison UI.
- Changes: add licensed allowlisted providers; exact raw-first capture; finality/reorg/sequence-gap recovery; bounded retries/timeouts; DuckDB/Parquet durability if retained; calibrated alert lifecycle and useful native comparison cells.
- Verification: provider contract fixtures plus monitored canaries; outage/rate-limit/reorg/gap simulations; zero-egress allowlist proof; no trading authority.
- Expected result: live data and monitoring criteria are proven with raw provenance and operational failure evidence.

### M6. Observability, Codex, recovery, privacy, and operations

- Goal: close end-to-end trace joins, qualified local Codex behavior, encrypted recovery, operator monitoring, rollback, and kill-switch evidence.
- Files / systems: Swift-to-engine traces, Codex App Server qualification, backup/restore/Keychain, Safe Mode, integrity scrub, service logs/metrics.
- Changes: join native actions to publication traces; qualify the real local Codex binary under deny-network; add Keychain-wrapped backup keys; prove restore, corruption, crash, and kill-switch procedures.
- Verification: restart/crash/restore drills, trace correlation, denied-authority tests, clean log review, recovery time and integrity evidence.
- Expected result: unattended local operation is diagnosable, recoverable, bounded, and reversible.

### M7. Package, sign, notarize, and clean-machine proof

- Goal: produce the exact production artifact and prove its provenance and installability.
- Files / systems: build/package scripts, SBOM/inventory, entitlements, Apple identities/profiles, notary service, Gatekeeper, clean supported Mac.
- Changes: build from a clean source copy; sign nested code in dependency order; notarize/staple; verify bundle immutability, SBOM, licenses, privacy metadata, zero egress, update/rollback, and download checksum.
- Verification: `codesign`, `spctl`, `stapler`, notary log, clean-user launch, crash/restart, full native acceptance, artifact hash/provenance.
- Expected result: package-ready, signed/notarized, and release-ready are independently proven before publication approval is requested.

### M8. Final 134/20 audit and release handoff

- Goal: close the ledger without unsupported inference and prepare the explicitly approved release action.
- Files / systems: acceptance matrix, production plan, verification reports, release notes, support/privacy/security docs, final artifact.
- Changes: independently review every criterion and evidence row; archive completed plans; remove stale claims; prepare reproducible operator and rollback handoff.
- Verification: fresh exact-tag regression, complete release-artifact E2E, clean-machine matrix, final diff/provenance review.
- Expected result: every criterion is Proven or explicitly excluded by owner decision; publication is the only remaining approval-gated action.

## Verification

- `uv sync --locked --all-packages`
- `./script/codex_full_regression.sh`
- `RSI_ATLAS_TEST_DATABASE_URL="$(./infra/local/postgres.sh test-url)" uv run pytest services/engine/tests/test_evidence_research_report_e2e.py -q`
- `swift test --package-path apps/macos`
- `swift build --package-path apps/macos --product RSIAtlas`
- `uv run atlas doctor --json`
- `./script/build_and_run.sh --release-ipc`
- Native manual/automated scenario from `plans/active/2026-07-28-evidence-research-report.md` Steps 6-7.
- Release gates from `docs/superpowers/plans/2026-07-19-phase-6-engineering-release.md` and current signing/notarization scripts.
- `git diff --check`

## Decision Log

- 2026-08-03: Production readiness means all applicable 134 criteria and 20 evidence rows, not only the merged evidence/research slice.
- 2026-08-03: Keep hosted CI optional for now, but retain a reproducible full local gate and do not ignore ordinary local failures.
- 2026-08-03: Work from small vertical slices on `feat/andrzej_production_closure`; external GitHub/release actions remain separately approved.
- 2026-08-03: Do not lower the 16 GiB swap ceiling or use a shared `/private/tmp` ancestor for release IPC evidence.

## Progress Log

- 2026-08-03: Completed: active goal created; `main` and PR #4 state refreshed; repository clean at `14ed561`; current doctor and 46 GiB disk headroom recorded; legacy phase/open-step inventory reviewed.
- 2026-08-03: Completed M0 baseline: added a machine-checkable ledger covering all 134 criteria and 20 Appendix D rows, a validator bound to normative requirement text, red-green tests, and reconciled stale pre-merge wording. Every ledger entry starts `not_proven`; no production status was inferred from grouped development evidence.
- 2026-08-03: Completed M1 backend/runtime slices: centralized tenant/workspace authorization, separated writable runtime data, bound parser qualification evidence, preserved lexical/exact retrieval degradation, added multichain exact identifiers, and implemented workspace-scoped immutable exact-result replay. Exact-head Python regression passed with 1,361 tests and one optional skip; the native literal-control proof remains open.
- 2026-08-03: Completed M3 criterion 39 backend slice: new runs atomically persist a strict content-addressed query/plan/replay/candidate/result snapshot; exact and recomputed replay are read-only and workspace-scoped; recomputation uses no active index; bounded comparative replay returns deterministic rank/score changes for a governed no-rerank policy. Focused contracts/retrieval/research/storage/API/ledger regression passed with 126 tests; the full local gate passed with 1,372 Python tests, one optional skip, 70 Swift tests, and the Swift product build. Criterion 39 remains `not_proven` pending candidate-retriever inputs, native inspection, runtime zero-egress, and signed-artifact evidence.
- 2026-08-03: Completed M3 criterion 40 backend slice: a content-addressed frozen labelled retrieval fixture now drives the real fusion/rerank code under a versioned MRR/recall/abstention/critical-failure/latency/RSS/regression policy. The current policy is shadow-only; the harmful no-rerank candidate is rejected with rollback. The full local gate passed with 1,375 Python tests, one optional skip, 70 Swift tests, and the Swift product build. Criterion 40 remains `not_proven` pending owner-sealed breadth, statistical/reference-hardware calibration, native operation, and signed-artifact evidence.
- 2026-08-03: Completed M4 numerical-integrity foundation: a closed exact-Decimal formula registry now emits complete self-verifying calculation manifests; every report numeric token can be bound to direct citation or revalidated calculation lineage; report edits invalidate the content-bound validation; and migration 0017 persists exact validations/calculations append-only with conflict and workspace-isolation checks. A fresh-interpreter regression also removed an undeclared retrieval-to-evaluation import cycle exposed by this slice. The full local gate passed with 1,388 Python tests, one optional skip, 70 Swift tests, and the Swift product build. Criteria 49, 54, and 59 remain `not_proven` until the gate is mandatory in workflow/native runtime and production display policies are qualified.
- 2026-08-03: Completed M4 mandatory numerical checkpoint: `numerically_validated` is now a durable database-constrained step before human review; direct review replays exact stored validation; legacy pre-gate workflows reopen for revalidation; restart E2E passes; and Swift has contract/UI parity for the stage. The initial complete gate passed with 1,390 Python tests, one optional skip, 71 Swift tests, and the Swift product build. Two load-affected reruns then hit unrelated harness failures that passed in isolation; the later calm-host sentence-lineage exact-head gate closed this evidence gap with 1,394 Python tests, one optional skip, 72 Swift tests, and the Swift build. Criteria remain `not_proven` pending production display policies, owner-sealed qualification, native inspection, and signed-artifact proof.
- 2026-08-03: Completed M4 mandatory deterministic sentence-lineage checkpoint: exact approved assertion spans now bind direct-support citations and contained numerical spans; the validation is append-only, workspace-scoped, database-constrained before review, replayed on direct review/restart, and represented by the native `Support` stage. The focused research/API/PostgreSQL cluster passed 112 tests. The complete exact-head gate passed with 1,394 Python tests, one optional skip, 72 Swift tests, and the Swift product build. Criteria 51, 59, and 60 remain `not_proven` because exact extractive realization is only the fail-closed foundation; locator/artifact/temporal validation, calibrated semantic support, capped repair, native edit/inspection, zero-egress, and signed-artifact evidence remain open.
- 2026-08-03: Completed M4 deterministic document-citation dependency checkpoint: every report citation now replays its frozen retrieval snapshot, exact immutable chunk/artifact, publication/index identity, locator, excerpt hash, query subject scope, and cutoff before sentence lineage or human review. PostgreSQL stores ordered dependencies append-only and constrains later workflow states; legacy attempts reopen at the numerical checkpoint and reuse any exact immutable prior decision after revalidation; direct review re-resolves and reproduces source state after restart; and macOS exposes the durable `Sources` stage. Focused citation/workflow/numerical tests passed 16 tests, PostgreSQL integration passed 72 tests, the real ingest-to-review restart E2E passed, and the complete exact-head gate passed with 1,400 Python tests, one optional skip, 73 Swift tests, and the Swift product build. Criteria 51, 52, 53, 59, and 60 remain `not_proven` within the evidence boundary recorded in `docs/verification/2026-08-03-citation-dependency-audit.md`.
- 2026-08-03: Completed M4 shadow-only citation-judge calibration foundation: frozen adjudicated-label and prediction contracts bind owner-seal reference, model/prompt identity, repetitions, metrics, and outcomes; deterministic failures prevent judge execution; weak candidates reject; and even perfect small fixtures remain shadow-only. Wilson intervals, per-label precision/recall, paired position/verbosity/citation-count/source-authority bias metrics, bounded read-only loaders, and a non-mutating command runner are included; the contracts/evaluation cluster passes 38 tests. The complete exact-head gate passes 1,410 Python tests with one optional skip, 73 Swift tests, and the Swift product build. Criteria 51, 55, and 95 remain `not_proven`; no owner-sealed corpus or governed local judge artifact has been supplied, and the operational judge remains blocked.
- 2026-08-03: Completed M4 targeted-repair contract, persistence, and revalidation foundation: content-addressed tasks cover the seven specified failure types, cap automatic rounds at two, freeze unaffected sections and authoritative calculations, and only allow structurally safe candidates to request complete deterministic revalidation. Migrations 0021-0022 and repository methods persist tasks, candidate assessments, and validation outcomes append-only with exact replay, report/calculation/validation dependency checks, immutable conflict rejection, workspace isolation, and backward-compatible round-one identities. Only a failed round-one revalidation authorizes round two; passing repair and repeated-failure paths both require analyst review. Six focused contract tests and all 73 PostgreSQL integration tests pass. Criterion 57 remains `not_proven` pending workflow/API/native version integration, restart proof, and signed-artifact evidence.
- 2026-08-03: Completed M4 repair read-side and restart integration: workflow detail projects every ordered report version and repair cycle; macOS decodes and exposes expandable versions and explicit repair next actions; stable accessibility identifiers cover both history groups. The PostgreSQL evidence-to-report E2E persists a repair, recreates services/facade, and replays two versions plus `start_second_repair`; 19 engine research/API tests and all 73 Swift tests pass. Criterion 57 remains `not_proven` because the production workflow does not yet create/advance repairs, reroute new evidence through retrieval, or bind review to a repaired version.
- 2026-08-03: Hardened repair candidates against empty rounds: assessment now requires the exact section set and a real change to at least one affected section while retaining frozen-section and calculation invariants. Focused repair, engine API, PostgreSQL, and restart E2E tests pass.
- 2026-08-03: Completed M4 server-authoritative repair commands and passing-version review binding: durable start/submit commands derive state from the workflow and prior revalidation, validators run server-side, partial failures persist, approval cannot bypass pending/failed repair, and an exact passing candidate becomes the review target. The PostgreSQL/API E2E fails citation validation in round one, derives round two, passes version 3, restarts services, and records one immutable approval. Twenty engine API tests, eight repair tests, and the restart E2E pass.
- 2026-08-03: Completed M4 repeated-failure review binding: migration 0023 adds a durable `repair_review_required` checkpoint tied to the exact failed candidate/task/revalidation and clears stale validator state. Approval is fail-closed; reject and mark-unresolved decisions are immutable and idempotent against the failed candidate. Request-more-evidence remains unavailable until retrieval expansion is implemented. A real PostgreSQL/API workflow fails both repair rounds, reconstructs services, rejects approval, and records the candidate-specific disposition. The macOS canvas decodes this terminal state and exposes only non-publishing controls. Fifty-one focused tests, 75 Swift tests, and the product build pass.
- 2026-08-03: Completed M4 frozen retrieval expansion backend for evidence-changing repairs. Missing-citation, missing-contradiction, stale-evidence, and entity-mismatch tasks now map to explicit strategies and can execute up to four immutable, content-addressed query variants. Every variant binds the original report/run/snapshot to an expanded query/run/snapshot; expanded scope must retain the original evidence, abstentions remain non-authorizing, and only the exact persisted packet run can back a candidate. Migrations 0024-0025 persist the variants append-only with workspace isolation and a serialized four-variant cap. The real PostgreSQL/API E2E proves pre-expansion rejection, abstention plus idempotent retry, a later packet variant, fifth-variant rejection, candidate revalidation, cross-run version history, service reconstruction, citation resolution, and immutable approval. The focused repair/API/PostgreSQL cluster passes 107 tests. Criterion 57 remains `not_proven` pending native scoped editing/submission and signed-artifact evidence.
- 2026-08-03: Completed M4 native scoped report-repair editing and submission. A strict section-edit command now derives report identity, version, run, frozen sections, assertions, citations, and calculation scope from durable server state. Evidence-changing edits require an exact persisted packet expansion. The macOS canvas projects up to four variants, preserves original subject and one-to-four evidence pairs, exposes only affected sections, and submits them for complete deterministic revalidation. Focused Python repair/API tests pass 37 tests; the PostgreSQL/API restart E2E passes through `:submit-edits`; all 78 Swift tests and the Swift product build pass.
- 2026-08-03: Completed automatic round-two advancement. A failed round-one revalidation now creates the second task from the exact failed candidate while preserving the server-owned failure kind and affected scope and replacing caller input with deterministic failure codes. The PostgreSQL/API E2E proves automatic advancement through both passing and repeated-failure branches across restart.
- 2026-08-03: Completed evidence-backed server regeneration. An evidence-changing repair must authorize its exact stored packet run before model work; the transient generated report does not enter version history; only affected sections and their generated assertion/citation lineage replace the original; frozen sections retain exact original lineage; and the candidate enters complete deterministic revalidation. The macOS repair surface is read-only for evidence failures and issues a distinct regeneration command. Fourteen domain tests, 38 focused repair/API tests, the real PostgreSQL/API restart E2E, Ruff/format, strict mypy, all 78 Swift tests, and the product build pass.
- 2026-08-03: Completed automatic initial repair-task binding. Numerical, citation, and lineage failures are classified by typed validator stage and report topology into a server-owned failure kind, affected-section set, and stable deterministic code. Start/resume creates round one idempotently and returns the durable interrupted checkpoint. The caller-authored repair-start API is removed. Forty-eight focused tests and the real PostgreSQL/API E2E prove automatic ordinary, evidence-changing, passing, and repeated-failure paths; Ruff/format, strict mypy, all 78 Swift tests, and the product build pass.
- 2026-08-03: Completed the development-component zero-egress slice. A real attempt exposed
  Uvicorn's permissive `0666` socket creation; Atlas now pre-binds and verifies the release UDS at
  `0600`, passes it by descriptor, and cleans it by socket identity. The exact debug app passed the
  offline sandbox with external TCP/mDNS denied and only the exact UDS allowed. Exact commit
  `b2b7342` passed 1,437 Python tests with one optional skip, all 78 Swift tests, and the Swift build.
  Signed-artifact zero-egress and literal native interaction/accessibility remain open.
- 2026-08-03: Completed M2A native visibility preset foundation. Analyst, Advanced, and Engineering
  scopes are persisted and limited to installed workspaces; invalid persistence and hidden
  selections fail safe; explicit chunk inspection promotes to the minimum visible scope. Four
  focused red-green tests, all 82 Swift tests, and the product build pass. A compact debug launch
  showed the Analyst selector with exactly four unclipped destinations. Criterion 2 remains
  `not_proven` pending complete Studio modules and literal release accessibility/persistence proof.
- 2026-08-03: Exact visibility-preset commit `ea379a6` passed the complete gate with 1,437 Python
  tests, one optional ONNX skip, all 82 Swift tests, the Swift product build, lock validation,
  Ruff/format, strict mypy, and parser dependency governance.
- 2026-08-03: Current: M2B Command Center workspace overview. The audit confirmed the existing
  screen reports runtime/model/resource components only; research workflows and observations have
  authoritative read paths, monitoring alerts lack a list projection, and regression run history
  has no durable production authority.
- 2026-08-03: Completed the M2B backend half. A strict workspace-scoped projection now aggregates
  the latest 200 workflows, observations, and alerts from authoritative reads, requests only a
  201st sentinel record, and reports `visible_count` plus `has_more` instead of misrepresenting a
  bounded window as a total. Unknown fields, inconsistent counts/states, non-UTC timestamps, and
  cross-workspace reads fail closed. Regression history remains explicitly `unavailable` because
  Atlas has no durable production regression authority. The focused cluster passes 51 tests,
  including real PostgreSQL storage; Ruff, format, strict mypy, and diff checks pass.
- 2026-08-03: Completed the M2B native/runtime half. Swift mirrors the strict bounded contract,
  binds each response to exact tenant/workspace/actor/trace identity, preserves last-good evidence
  on refresh failure, and prevents stale requests from winning. Adaptive cards report workflow,
  source, alert, and honest regression state with stable accessibility semantics; existing runtime
  rows remain the authority for models and resources. All 95 Swift tests and the product build pass.
  A real debug app used authenticated `0600` UDS IPC, received overview HTTP 200, and rendered four
  unclipped compact dark-mode cards; clean shutdown removed the socket. Criterion 3 remains
  `not_proven` within the boundary in `docs/verification/2026-08-03-command-center-overview.md`.
- 2026-08-03: Exact M2B commit `7fac72d` passed the complete local gate with 1,450 Python tests,
  one optional ONNX skip, all 95 Swift tests, the Swift product build, lock validation, Ruff/format,
  strict mypy, and parser dependency governance.
- 2026-08-03: Completed the M2C canonical-subject foundation. Strict Python contracts and
  migrations define immutable typed subjects, revisions, collision authority, and evidenced
  relationships; a workspace-scoped API and strict Swift client/store drive a native Protocols &
  Assets identity dossier. All twelve criterion-4 categories are present but intentionally report
  `Unavailable` until governed subject-linked authority exists. A real authenticated-UDS run loaded
  Ethereum, Uniswap, and their relationship. Runtime inspection found a reversed perspective label;
  commit `c26546f` fixed it and the repeated observation showed `Operated on by — Uniswap`.
- 2026-08-03: Exact M2C code commit `c26546f` passed the complete local gate with 1,470 Python
  tests, one optional ONNX skip, all 105 Swift tests, the Swift product build, lock validation,
  Ruff/format, strict mypy, and parser dependency governance. Criterion 4 remains `not_proven`
  within `docs/verification/2026-08-03-protocols-assets-subject-authority.md`.
- 2026-08-03: Next: connect the Documents dossier category to canonical subjects and active
  evidence using existing immutable authorities, then add subject-scoped alerts/research without
  weakening unavailable states. Literal keyboard/VoiceOver, restart/appearance, production data,
  and signed-artifact gates remain separate.
- 2026-08-03: Completed the first real M2C dossier authority. Migrations 0028–0029 bind exactly one
  immutable active publication snapshot per subject/canonical document and reject inactive,
  cross-workspace, or conflicting endpoints. Strict API and Swift layers preserve active, empty,
  and unavailable states. An isolated real runtime admitted, canonicalized, chunked, indexed,
  published, registered, and rendered one Uniswap PDF over authenticated owner-private UDS IPC.
  Runtime inspection widened the Documents panel so its complete canonical identifier remains
  visible. Exact code commit `2c487cd` passed 1,476 Python tests with one optional skip, all 107
  Swift tests, the product build, lock, Ruff/format, strict mypy, and parser governance.
- 2026-08-03: Completed subject-scoped Alerts and Research projections. Research freezes canonical
  subject scope in the durable query and filters before bounds. Alerts retain their original source
  subject and join to canonical identity only through an append-only evidenced binding. Exact
  domain commit `6cc8143` passed the complete gate with 1,486 Python tests, one optional skip, all
  109 Swift tests, the product build, lock, Ruff/format, strict mypy, and parser governance. Native
  ordering through `adbf06c` passed all 109 Swift tests and rebuilt the product.
- 2026-08-03: A real authenticated owner-private UDS run registered one canonical market subject,
  API-bound one fixture-derived validated alert with source identity `instrument:btc-usd`, and
  projected one honestly planned workflow with no report. Clean app/engine shutdown and restart
  reproduced both exact records and the app rendered the persisted subject/alert. Resource policy
  remained blocked and the production model registry degraded; neither gate was bypassed.
- 2026-08-03: Next: connect immutable Market and Chain observation authority, then the remaining
  seven dossier categories. Criterion 4 remains `not_proven` until all categories, production
  data/models, accessibility/appearance, and exact signed-artifact gates close.
- 2026-08-03: Completed immutable subject Market and Chain observation authority. Migration 0031
  freezes canonical subject, durable observation, source subject, category, confidence, and
  evidence while reads retain current quality/finality/reorg state. Strict projections cover Market
  plus Bitcoin, EVM, and Solana Chain observations without rewriting provider identity. Domain
  commit `c83870f` and native ordering `afaec06` introduced the slice.
- 2026-08-03: Authenticated owner-private UDS POST/GETs bound one fixture-derived BTC-USD tick and
  one regtest Bitcoin block to canonical Bitcoin. Exact IDs/decimals survived engine/app restart;
  the compact app rendered populated Market first and showed the Chain authority header. Complete
  Chain contents were API-verified below the visual viewport rather than claimed as a literal click
  or scroll because Computer Use accessibility permission remained unavailable.
- 2026-08-03: Cleanup exposed Uvicorn 0.51 re-raising SIGTERM with the OS default action before an
  enclosing listener context could unlink its socket. Process evidence ruled out the initial
  parent/child-leak hypothesis. Commit `5881fbe` adapts SIGTERM to Python interrupt semantics only
  around Uvicorn and restores the prior handler; focused tests and exact launchctl removal ended with
  no job, process, or socket.
- 2026-08-03: Exact code head `5881fbe` passed the complete gate with 1,497 Python tests, one
  optional ONNX skip, all 112 Swift tests, the Swift product build, lock validation, Ruff/format,
  strict mypy across 185 source files, and parser dependency governance.
- 2026-08-03: Completed Claims and Contradictions authority at exact commit `afec86a`. The current
  subject-scoped workflow report graph projects exact workflow/report/assertion, support/conflict,
  citation, outcome/version, and immutable review state; Contradictions requires explicit conflict
  chunks and never infers from prose. Collision-safe native identity preserves the same assertion
  across distinct reviewed report graphs.
- 2026-08-03: Exact commit `afec86a` passed the complete gate with 1,501 Python tests, one optional
  ONNX skip, all 113 Swift tests, the Swift product build, lock validation, Ruff/format, strict mypy
  across 185 source files, and parser governance. PostgreSQL facade restart returned an approved
  cited Claim and empty Contradictions. A separate authenticated `0600` UDS run returned three
  Claims, reproduced them after engine restart, removed both sockets, stopped PostgreSQL, and
  trashed its bounded runtime root. Its temporary runtime status was unsafe, so this is read/restart
  evidence rather than production-runtime proof.
- 2026-08-03: Next: compose Tokenomics, Security, Governance, Treasury, and Development from
  governed subject-scoped stores. Production data/models, literal native accessibility/appearance,
  and exact signed-artifact gates remain separate; criterion 4 stays `not_proven`.
- 2026-08-03: Completed Governance and Development authority at exact commit `a5148a2`. Migration
  0032 extends the immutable canonical/source observation binding only to `governance_proposal`
  and `github_release`; strict API and Swift projections retain proposal/execution and
  repository/event/cursor/rate-limit/ref/bot evidence with independent native states. The complete
  gate passed with 1,510 Python tests, one optional ONNX skip, all 114 Swift tests, Swift build,
  lock, Ruff/format, strict mypy across 185 source files, and parser governance.
- 2026-08-03: The isolated authenticated UDS runtime imported and bound one fixture-derived
  proposal and release, returned the exact records after engine restart, and rendered the
  persisted subject plus Governance card in the compact app. The repetition exposed two launcher
  races: QA arguments escaped exact-command ownership, and the 8-second readiness budget was
  shorter than launchd's same-label restart throttle. Behavioral regressions now cover exact-binary
  ownership with optional arguments and require a safe restart budget; the exact fixed repetition
  became ready within the 20-second probe budget, completed the full path in 21 seconds, and
  replaced both old PIDs.
- 2026-08-03: Next: connect Tokenomics, Security, and Treasury. Production data/model qualification,
  literal Development/keyboard/VoiceOver/appearance inspection, and exact signed-artifact gates
  remain separate; criterion 4 stays `not_proven`.

## Rollback / Recovery

- If a slice fails: stop its runtime, preserve logs and isolated data root, revert only the slice's intentional commit, and keep earlier verified evidence intact.
- Safe fallback: leave the app in Strict Offline/Safe Mode with the affected capability unavailable; never substitute an unqualified parser, model, provider, transport, or signature.
- If disk/resource pressure blocks work: stop bounded services, remove only verified rebuildable outputs, recheck headroom/policy, and resume from the last green commit.
- If an external gate blocks: record the exact credential/account/device/artifact requirement and continue independent local milestones; do not mark the goal complete.
