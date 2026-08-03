# Evidence-to-Research Runtime Verification — 2026-07-28

## Verdict

The evidence-to-cited-report foundation is repository-green on `main`, and the production-closure
branch adds a fresh 2026-08-03 runtime rerun. The native app imported, processed, chunked, indexed,
and published a bundled three-page PDF over authenticated Unix-domain IPC. A durable research
workflow survived an engine/app restart, and the same review decision completed idempotently with
three resolved citations and zero lineage issues.

This evidence supported the later source merge, but it is **not a production-release verdict**.
The 2026-08-03 run started with the resource policy healthy, then correctly changed to
`Runtime blocked` after the host reached serious thermal pressure. Swap remained below the 16 GiB
ceiling. The production model registry remains honestly degraded, and the final native
rationale/Approve click is still not proven: the UI-control pipe closed whenever Research Canvas
was exposed, while the app and engine remained healthy. The same authenticated local review route
and the Swift decision client/store are covered separately.

## Source and isolation

- Comparison base: `45afd8e7ccf7bd05a30f0b0d7e6c73d720c4f5a0` (`main` and `origin/main`).
- Live runtime implementation commit: `876bef9` on
  `feat/andrzej_evidence_research_report`.
- Final source-review commit: `e54e318`; the final review added a fail-closed tenant-context
  check to workflow start and passed the full repository gate.
- Runtime data root:
  `$HOME/Library/Application Support/ai.rsitech.RSIAtlas-E2E-20260728`
  (owner-private, disposable).
- Fixture:
  `packages/ingestion/benchmarks/pdf/fixtures/crypto_technical_three_page.pdf`.
- Transport: authenticated Unix-domain socket; no loopback TCP fallback.

`/private/tmp/rsi-atlas-research-e2e-20260728` was rejected as a valid release-IPC root because
its shared ancestor violates the owner-private socket/trace boundary. The owner-private
Application Support root above replaced it.

## Automated evidence

```text
./script/codex_full_regression.sh
  Ruff check: passed
  Ruff format: passed
  mypy: passed
  dependency governance: passed
  Python: 1327 passed, 1 optional ONNX test skipped

swift test --package-path apps/macos
  70 tests in 19 suites passed

swift build --package-path apps/macos --product RSIAtlas
  passed

RSI_ATLAS_TEST_DATABASE_URL="$(./infra/local/postgres.sh test-url)" \
  uv run pytest services/engine/tests/test_evidence_research_report_e2e.py -q
  1 passed
```

The PostgreSQL vertical test proves admit → canonicalize → chunk → index → activate →
research-context → awaiting-human cited report → facade restart → approve → same-decision retry
→ exactly one immutable review.

## Live packaged-app scenario

| Step | Result | Evidence |
| --- | --- | --- |
| Authenticated app/engine launch | Passed | `ipc_ready mode=unix_domain status=200`; database, artifact store, offline policy, trace store, engine, and contract components were healthy. |
| Native import | Passed | The three-page crypto fixture was admitted as quarantined evidence with its immutable SHA-256 and conservative safety state visible. |
| Native processing | Passed after fix | `Process PDF` returned `canonicalized`, three pages, parser evidence, and page content. The packaged engine remained responsive. |
| Native research preparation | Passed | `Prepare for Research` called chunking, indexing, and publication; the UI reported `6 chunks are research-ready`. |
| Evidence discovery | Passed | Research Canvas discovered the published document and parent-child chunk set without pasted IDs. |
| Durable research start | Passed through authenticated local contract | Workflow `41acf359-07ec-66ba-d63a-60e28a20504f` reached `awaiting_human` with three resolved citations and zero issues. |
| Restart/reopen | Passed | After engine/app restart, Recent Workflows showed `Protocol evidence review — awaiting human`; opening it fetched the persisted workflow and rendered coverage, stages, finding, report, and citation lineage. |
| Review decision and retry | Passed through authenticated local contract | Approve with rationale reached `completed`; the identical decision retry returned `completed` with the same decision ID. |
| Exact native Approve click | Not proven | A macOS screen-capture permission prompt blocked further Codex UI control. It was not accepted automatically. |

## Production-closure rerun — 2026-08-03

- `build_and_run.sh --release-ipc` initially failed because its legacy `.local` default violated
  the engine's newer separation between writable runtime data and read-only resources. A RED-first
  script-contract regression now aligns the native launcher, IPC waiter, and recovery harness on
  the per-user Application Support root without weakening the engine check.
- The corrected launcher returned `ipc_ready mode=unix_domain status=200`; Command Center showed
  database, artifact store, offline policy, trace store, engine, and contract components healthy,
  with only the intentionally unavailable production model degraded.
- Native UI actions imported `crypto_technical_three_page.pdf`, displayed its immutable SHA-256,
  canonicalized three pages, and published six chunks to one active local index.
- A fresh workflow (`94c21c5b-5288-95e5-bc34-1d0e740503fe`) reached `awaiting_human` with one
  assertion, three citations resolving to pages 3, 1, and 3, zero lineage issues, and no abstention.
- The owned native app and engine were restarted through the corrected launcher. New app and engine
  processes rehydrated the same waiting workflow and retained one published document/index.
- Approval with decision ID `66666666-6666-4666-8666-666666666666` completed after restart. An
  identical retry returned the same completed checkpoint and preserved the same action, rationale,
  and decision ID.
- The native Research navigation itself issued successful context/list requests, but the
  Computer Use accessibility pipe closed while reading that surface. The app process and engine
  remained running, so this is recorded as an interaction-evidence gap rather than an app crash.
- After restart, the runtime resource gate changed to blocked because the sampler reported
  `ThermalState.SERIOUS`; sampled free-memory and swap values remained within their numeric limits.
  No gate was weakened and no further heavy build was started under that state.

## Defects found and closed

1. The Evidence surface stopped at canonical pages and could not make evidence research-ready.
   Added an explicit native `Prepare for Research` command with typed chunk/index/publication
   calls, deterministic parent-child preference, status UI, exact-route tests, and concurrent
   page-inspection coverage.
2. The document worker temporarily overwrote process-wide descriptors 3/4. Under Uvicorn, that
   closed the asyncio selector and hung native processing with `OSError: [Errno 9] Bad file
   descriptor`. The runner now passes dynamically allocated descriptors in the existing worker
   request and never mutates unrelated process descriptors.
3. The Swift research DTO accepted only invented `dense/lexical/exact` values while the engine
   returns the canonical `dense_document` data plane. Swift now mirrors every
   `RetrievalDataPlane` value; a frozen dense-document fixture prevents recurrence.
4. New publication client routes double-encoded document/chunk identifiers as `%253A`.
   Exact-route tests caught this; the client now passes raw path segments to Foundation once.

## Remaining gates and risks

- Host resource policy remains blocked in the latest run because thermal state is serious. Re-run
  after normal host pressure clears; do not weaken the policy.
- Re-run the last rationale/Approve action through the native UI after the UI-control/accessibility
  pipe can inspect Research Canvas reliably.
- The complete light mode, increased contrast, reduced motion, VoiceOver, keyboard-only, and
  860×600/1120×760 matrix remains open. Dark compact and expanded layouts were inspected.
- Production-qualified models, owner-sealed corpus acceptance, signing, notarization,
  Gatekeeper, CI, and release publication remain explicitly out of scope.
- Desktop screenshots captured during diagnosis included unrelated desktop context and are
  intentionally removed during cleanup rather than committed.

## Readiness boundary

- Repository code/tests: **repo-ready and merged to `main` as `14ed561`**.
- Evidence/research development slice: **runtime-proven with the native final-click caveat**.
- Merge to `main`: **owner-authorized for source integration on 2026-07-29**; the host resource
  gate and remaining native review interaction stay open for verification on the other machine.
- Production/release: **not proven**.
