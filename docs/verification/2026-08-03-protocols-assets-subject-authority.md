# Protocols & Assets Subject Authority — Development Evidence

Date: 2026-08-03

## Scope

This slice establishes canonical, workspace-scoped subject identity and a native Protocols &
Assets dossier shell. It is repository and development-runtime evidence for criterion 4. It is
not production-data qualification, signed-artifact evidence, or proof that the twelve dossier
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
  Documents, Alerts, and Research now have independent active/empty/unavailable authority; the
  other nine remain explicitly `Unavailable` until subject-linked governed stores exist. Identity
  metadata is not promoted into research evidence.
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

## Remaining boundary

Criterion 4 remains `not_proven`:

- canonical identity, relationships, and Documents, Alerts, and Research authority are real, but
  the remaining nine subject-linked dossier authorities are not yet composed from governed stores;
- the observed Research record was deliberately only `planned`; it did not claim evidence
  retrieval, a completed report, citation integrity, or analyst approval;
- no production-qualified protocol/asset dataset or owner-sealed subject-resolution corpus was
  exercised;
- literal keyboard navigation, VoiceOver speech/order, scrolling through every card, the complete
  size/appearance/accessibility matrix, and multi-window behavior remain open because macOS
  Computer Use accessibility permission was unavailable to this task;
- current resource admission is blocked and the production model registry remains degraded;
- the runtime used an unsigned debug executable, not the exact signed distribution artifact.

The next slice should connect the Market and Chain dossier authorities to immutable observations
without collapsing source identity into canonical identity, then extend the same pattern to the
remaining categories. The native accessibility/appearance matrix, production data/model
qualification, and signed-artifact proof remain independent gates.
