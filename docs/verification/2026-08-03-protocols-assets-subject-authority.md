# Protocols & Assets Subject Authority — Development Evidence

Date: 2026-08-03

## Scope

This slice establishes canonical, workspace-scoped subject identity and a native Protocols &
Assets dossier shell. It is repository and development-runtime evidence for criterion 4. It is
not production-data qualification, signed-artifact evidence, or proof that all twelve dossier
authorities are connected.

## Authoritative behavior

- Canonical subjects have immutable `subject:<uuidhex>` identifiers and one immutable subject
  type. Revisions retain validity, resolution decision, confidence, evidence references, aliases,
  external identifiers, chain identifiers, and a content hash.
- The closed subject taxonomy covers protocols, crypto assets, blockchain networks,
  organizations, governance systems, smart contracts, Solana programs, Bitcoin entities,
  wallets or treasuries, exchanges, repositories, and markets.
- Typed, evidenced subject relationships are append-only. Both endpoints must belong to the exact
  tenant/workspace context, and type/chain compatibility is validated.
- Alias, external-ID, and chain-ID ownership collisions fail closed instead of silently merging
  distinct subjects. Exact inserts are idempotent; conflicting reuse is rejected.
- The authenticated API derives tenant, workspace, actor, and trace identity from the request
  boundary. Unknown fields, JSON coercion, malformed identity, context drift, missing subjects,
  and repository failures have explicit sanitized error boundaries.
- The Swift client uses authenticated local transport, rejects oversized or cross-workspace
  responses, preserves cancellation, and validates subject/relationship uniqueness and bounds.
  The store is latest-request-wins and retains the last successful snapshot as stale evidence on
  refresh failure.
- The native destination shows a canonical subject list, identity evidence, and directional
  relationships. Documents, tokenomics, security, governance, treasury, development, chain,
  market, claims, contradictions, alerts, and research are all present as distinct dossier cards.
  Documents, Alerts, Research, Market, Chain, Claims, Contradictions, Governance, and Development
  now have independent active/empty/unavailable authority; Tokenomics, Security, and Treasury
  remain explicitly `Unavailable` until subject-linked governed stores exist. Identity metadata is
  not promoted into research evidence.
- Research queries may carry immutable canonical `subject:<uuidhex>` scope. Workflow filtering is
  performed before the read limit, the frozen query payload survives restart, and workflow start
  rejects a canonical subject that is absent from the exact workspace registry.
- Monitoring alerts retain their original provider/source subject such as `instrument:btc-usd`.
  An append-only subject-alert binding freezes the separate canonical subject, durable alert,
  source subject, confidence, evidence references, and registration time. Reads verify both exact
  endpoints instead of rewriting the monitoring record or treating provider identity as canonical.
- Dedicated authenticated Research and Alerts routes return bounded, unique, workspace-checked
  projections. The Swift client loads them independently, preserves cancellation and explicit
  unavailable states, and renders active authorities before empty or unavailable dossier cards.
- Market and Chain bindings freeze the separate canonical subject, durable observation, source
  subject, authority category, confidence, evidence references, and registration time. Market may
  bind only `market_tick`; Chain may bind only Bitcoin, EVM, or Solana block/slot observations.
  Registration rejects workspace drift, missing source membership, incompatible observation type,
  conflicting rebinding, and attempts to collapse provider/source identity into canonical identity.
- Reads join the immutable binding to the current append-only observation projection. This retains
  the frozen identity decision while allowing authoritative quality, staleness, finality, reorg,
  and orphan state to remain visible instead of freezing a misleading source-state snapshot.
- Dedicated Market and Chain routes return strict decimal-preserving projections. Swift validates
  category/type/chain-family compatibility, bounds, uniqueness, exact scope, and cancellation, then
  renders populated authorities before empty or unavailable cards.
- Governance and Development reuse the immutable canonical/source observation binding without
  rewriting provider identity. Governance admits only `governance_proposal`; Development admits
  only `github_release`. Strict projections preserve proposal participation, quorum, execution,
  repository, event, cursor, rate-limit, ref, and bot fields instead of synthesizing dossier prose.
- Dedicated authenticated Governance and Development routes reject missing subjects, workspace
  drift, repository failures, wrong authority/type pairs, malformed strict Swift payloads, response
  collisions, and oversized responses. Native cards keep independent active, empty, unavailable,
  stale, and cancellation behavior.

## Automated verification

Exact code commit `c26546f` passed the complete local gate:

- **1,470 Python tests passed** and one optional ONNX artifact/runtime test skipped;
- **105 Swift tests passed**;
- the Swift `RSIAtlas` product built;
- locked dependency resolution, Ruff check and format, strict mypy across 184 source files, and
  parser dependency governance passed.

Focused coverage includes strict subject and relationship contracts; both append-only migrations;
idempotency, collision, revision, endpoint, and workspace-isolation storage behavior; exact API
identity and sanitized errors; strict Swift decoding, route, response-size, cancellation,
latest-request, and stale-state behavior; all twelve dossier categories; and directional
relationship copy.

The first governed dossier authority then closed at exact code commit `2c487cd`. The complete gate
passed with **1,476 Python tests**, one optional ONNX skip, all **107 Swift tests**, the Swift
product build, lock validation, Ruff/format, strict mypy, and parser dependency governance.
Migrations 0028–0029 add one immutable subject binding per canonical document. Registration
freezes the exact currently active document, chunk set, index version, publication, activation
time, filename/title, chunk count, role, confidence, and evidence references. Missing or inactive
endpoints and conflicting rebinding fail closed; reads return the binding only while that exact
publication remains active.

The next two governed authorities closed at exact domain commit `6cc8143`. The complete gate passed
with **1,486 Python tests**, one optional ONNX skip, all **109 Swift tests**, the Swift product build,
lock validation, Ruff/format, strict mypy across 185 source files, and parser dependency governance.
Focused PostgreSQL tests prove subject filtering with a frozen research query and the immutable
canonical/source alert join. Strict contract, API, storage, projection, decoding, client, store,
and presentation tests cover malformed scope, missing endpoints, conflicts, bounds, uniqueness,
cancellation, and honest empty/unavailable behavior. Native ordering refinements through
`adbf06c` then passed all **109 Swift tests** and rebuilt the product.

Market and Chain authority closed at exact domain commit `c83870f`; native populated-authority
ordering was refined in `afaec06`. After lifecycle hardening in `5881fbe`, the complete exact-head
gate passed with **1,497 Python tests**, one optional ONNX skip, all **112 Swift tests**, the Swift
product build, lock validation, Ruff/format, strict mypy across 185 source files, and parser
dependency governance. Migration 0031, strict contract/storage/projection/API tests, and Swift
decode/client/store/presentation tests cover Market plus Bitcoin, EVM, and Solana Chain records;
wrong category/type pairs, source drift, cross-workspace endpoints, conflicting bindings, malformed
decimals, inconsistent chain pins, bounds, cancellation, and stale-state behavior all fail closed.

The managed-lifecycle regression also covers Uvicorn 0.51's SIGTERM re-raise boundary. The engine
temporarily maps SIGTERM to Python interrupt semantics around Uvicorn, restores the prior handler,
and allows the outer UDS and embedded-database contexts to finish. Focused tests and a real
`launchctl` start/readiness/remove run proved graceful shutdown with no remaining job, process, or
socket.

Governance and Development closed at exact code commit `a5148a2`. The complete gate passed with
**1,510 Python tests**, one optional ONNX skip, all **114 Swift tests**, the Swift product build,
lock validation, Ruff/format, strict mypy across 185 source files, and parser dependency governance.
Migration 0032 and focused contract/storage/projection/API/Swift tests cover strict authority/type
compatibility, source/canonical separation, field preservation, workspace isolation, uniqueness,
sanitized 404/503 boundaries, cancellation, and honest native active/empty/unavailable states. The
same slice fixes launcher ownership for QA processes with arguments and extends authenticated IPC
restart readiness beyond launchd's restart throttle; both failures have behavioral regressions.

## Runtime observation

A release-configured engine used a disposable Application Support data root and a read-only copied
resource root. Its Unix-domain socket and bearer token were both mode `0600`. The actual debug app
identity registered Ethereum as a blockchain network and Uniswap as a protocol, then registered
the evidenced relationship `Uniswap operates_on Ethereum`. Engine logs recorded two subject POSTs
and one relationship POST returning HTTP 201, followed by subject and relationship GETs returning
HTTP 200.

The rebuilt debug app connected through that authenticated UDS and opened Protocols & Assets at a
compact dark-mode window. It rendered both canonical subjects, selected Ethereum, showed its
analyst-confirmed identity, alias and external ID, and reported one evidenced relationship. The
first observation exposed a perspective bug: the Ethereum dossier displayed the stored forward
label as if Ethereum operated on Uniswap. Commit `c26546f` added direction-aware presentation and
a regression test. The repeated live observation correctly rendered `Operated on by — Uniswap`.
The visible dossier rows remained explicitly unavailable and the inspected surface was unclipped.

The app and engine then shut down cleanly; the socket no longer existed. The disposable data and
resource roots and both inspection screenshots were moved to Trash and remain recoverable.

A second isolated run exercised the Documents authority end to end. The real ingestion services
admitted `whitepaper_single_column.pdf` as `Uniswap protocol evidence.pdf`, canonicalized it,
created its chunk set, built the fixture-qualified local indexes, and activated publication
`publication:ecdf683ee3d180b99b4f7e5c14e2c9a8a0d41fe1199f0b5585f78d00593d16c2`.
Authenticated UDS API calls then registered Uniswap and bound canonical document
`canonical:f14a324a8dd51f7d95196589fba6f03e47d46406d1ea278bb622812f09f9af44`; both POSTs
returned HTTP 201 and the exact document GET returned HTTP 200. The compact dark-mode app showed
`1 active document`, the complete canonical identifier, primary role, one chunk, 100% confidence,
and the exact title. Tokenomics and the other unconnected authorities remained `Unavailable`.
The first layout placed Documents in a half-width adaptive card and cramped its exact identifier;
the repeated observation after `2c487cd` showed a full-width panel with the identifier visible.

A third runtime used the existing project-owned PostgreSQL socket and a minimal external read-only
resource copy so the committed release-IPC engine could run without duplicating the database
cluster under low disk headroom. Socket and token were both owner-only mode `0600`. The target
development workspace started empty. It registered canonical subject
`subject:55555555555545558555555555555555`, persisted a deterministic fixture-derived monitoring
alert whose durable source remained `instrument:btc-usd`, and persisted one workflow at the honest
`planned` step with no report ID. The alert was bound through the authenticated public POST route;
the binding and both list routes returned exact canonical/source identities and one alert/workflow.

The rebuilt debug app rendered Bitcoin spot market as analyst-confirmed with 100% confidence and
showed `1 alert`, `Validated`, the source identity, and the exact rule. Available authorities were
moved above empty/unavailable cards after the first observation showed useful records below the
fold. The app and engine then shut down cleanly. After a fresh engine and app launch, authenticated
GETs reproduced the same alert binding and planned workflow, and the app rendered the persisted
subject and alert again. This proves development restart persistence for this slice. Literal
scrolling and VoiceOver inspection were not claimed because macOS Accessibility/Computer Use was
unavailable.

The restarted status endpoint remained honestly `blocked`: PostgreSQL, artifact integrity,
offline policy, trace storage, and contract API were healthy, while current host resource pressure
blocked admission and the model registry was degraded because no governed production model is
active. Those states were not bypassed to create the subject projection.

A fourth run exercised Market and Chain authority against the existing project-owned PostgreSQL
cluster and a minimal external read-only resource root to avoid duplicating native data under low
disk headroom. It registered Bitcoin as canonical subject
`subject:66666666666646668666666666666666`, persisted fixture-derived market observation
`observation:48a187e662a0d8c17d79008b8e08ae0d3fbcae495bb78bf3b452e302804b878a`
with source `instrument:btc-usd`, and persisted Bitcoin block observation
`observation:05a1bddedb07953b96b24d38babcfa3d406dcde5535a40ac868096b764766a95`
with source `asset:btc`. Both bindings were created through authenticated public POST routes.
Exact GETs returned one BTC-USD Market record with last `64000.50` USD and valid quality, plus one
regtest Chain record at height 100 with fee measurement `12.5` and valid finality.

The rebuilt compact dark-mode app rendered the persisted Bitcoin subject and moved populated Market
and Chain authority ahead of empty Alerts and Research after the first observation exposed the
ordering problem. The repeated view visibly showed the complete Market values and source identity;
the Chain header was visible, while the exact Chain contents were verified through the strict API
rather than claimed as a full visual inspection below the viewport. After engine/app shutdown and
fresh restart, both exact observation IDs and values remained and Market rendered first again.

Cleanup then exposed a separate managed-lifecycle issue: interrupting a launchd keepalive job caused
an expected restart, and removing the job after Uvicorn's graceful SIGTERM log left the socket inode
behind. Process-tree evidence ruled out the initially suspected parent/child leak. Commit `5881fbe`
adapts Uvicorn's final SIGTERM re-raise so enclosing cleanup runs; the exact managed repetition ended
with the job, process, and socket all absent. Disposable resources, logs, and inspection screenshots
were moved to Trash.

A sixth isolated run registered RSI Atlas and imported one fixture-derived governance proposal plus
one fixture-derived GitHub release through the real authenticated engine. Both immutable bindings
were created through public subject-observation routes. Exact owner-private UDS GETs returned
proposal `prop-42` as executed with on-chain identity and repository `rsi/atlas` at ref `v0.1.0`.
After an engine restart, the exact observation IDs and fields returned again with HTTP 200. The
compact debug app opened directly to Protocols & Assets and visibly rendered the persisted subject
and Governance record. Development content was verified through the strict authenticated API and
native decoding/presentation tests rather than claimed as a below-viewport visual inspection.

That repetition also found two launcher defects. The first left an argument-bearing QA app alive
because ownership required exact command equality; the replacement parser accepts only the exact
app binary with optional arguments and rejects helpers or shell text. The second used an 8-second
readiness budget even though launchd can throttle a same-label restart for about 10 seconds. Red-green
regressions now require a safe budget, and the exact repetition became ready within the 20-second
probe budget, completed the full launcher path in 21 seconds, terminated the previous app/engine
PIDs, launched one replacement app, and retained both authority records. The temporary runtime
status remained `unsafe`, so this is development read/restart/UI evidence rather than production
runtime readiness.

## Remaining boundary

Criterion 4 remains `not_proven`:

- canonical identity, relationships, Documents, Alerts, Research, Market, Chain, Claims,
  Contradictions, Governance, and Development authority are real, but Tokenomics, Security, and
  Treasury are not yet composed from governed subject-scoped stores;
- the observed Research record was deliberately only `planned`; it did not claim evidence
  retrieval, a completed report, citation integrity, or analyst approval;
- no production-qualified protocol/asset dataset or owner-sealed subject-resolution corpus was
  exercised;
- literal keyboard navigation, VoiceOver speech/order, scrolling through every card, the complete
  size/appearance/accessibility matrix, and multi-window behavior remain open because macOS
  Computer Use accessibility permission was unavailable to this task;
- current resource admission is blocked and the production model registry remains degraded;
- the runtime used an unsigned debug executable, not the exact signed distribution artifact.

Claims and Contradictions closed at exact code commit `afec86a`. The current subject-scoped workflow
report graph is the source of truth: each projection retains exact workflow/report/assertion IDs,
support and contradiction chunks/citations, workflow state, report outcome/version, confidence,
interpretation state, and the optional immutable review action. Contradictions is populated only
when an assertion carries explicit `contradictory_chunk_ids`; prose is never classified as conflict.
Distinct workflow/report graphs may retain the same content-addressed assertion without colliding in
the native list.

The exact commit passed lock validation, Ruff/format, strict mypy across 185 source files, parser
governance, **1,501 Python tests** with one optional ONNX skip, all **113 Swift tests**, and the Swift
product build. The PostgreSQL evidence-to-report E2E created a canonical RSI Network subject,
survived a real facade restart, and returned one approved subject Claim with direct citation IDs and
an honestly empty Contradictions result. A separate isolated authenticated `0600` UDS run returned
three persisted Claims (two completed/approved and one aborted/mark-unresolved), returned an empty
Contradictions list, reproduced all three Claims after engine restart, removed both socket instances
on shutdown, stopped PostgreSQL, and moved the bounded runtime root to Trash. That runtime status was
`unsafe` because its temporary artifact/offline sentinel was not a packaged runtime; it proves the
subject read/restart path, not production runtime readiness.

The next slice should connect Tokenomics, Security, and Treasury to governed subject-scoped
authorities without deriving invented dossier facts from identity metadata.
The native accessibility/appearance matrix, production data/model qualification, and signed-artifact
proof remain independent gates.
