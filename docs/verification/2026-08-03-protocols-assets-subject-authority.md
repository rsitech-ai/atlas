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
  market, claims, contradictions, alerts, and research are all present as distinct dossier cards,
  but each remains explicitly `Unavailable` until subject-linked production authority exists.
  Identity metadata is not promoted into research evidence.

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

## Remaining boundary

Criterion 4 remains `not_proven`:

- canonical identity, relationships, and active Documents authority are real, but the remaining
  eleven subject-linked dossier authorities are not yet composed from observations, monitoring,
  research, and other governed stores;
- no production-qualified protocol/asset dataset or owner-sealed subject-resolution corpus was
  exercised;
- literal keyboard navigation, VoiceOver speech/order, scrolling through every card, the complete
  size/appearance/accessibility matrix, restart persistence, and multi-window behavior remain
  open because macOS Computer Use accessibility permission was unavailable to this task;
- the runtime used an unsigned debug executable, not the exact signed distribution artifact.

The next slice should connect subject-scoped Research and Alerts projections without weakening
missing-category states, then repeat the native restart/accessibility matrix. Signed-artifact proof
remains a later, independent release gate.
