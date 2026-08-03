# Citation Dependency Replay Audit — 2026-08-03

## Outcome

RSI Atlas now requires a durable `citations_validated` checkpoint between numerical validation and sentence-lineage validation. Each document citation is replayed against the exact stored retrieval snapshot, immutable chunk-set artifact, published index identity, locator, excerpt hash, query subject scope, and document cutoff before a report can reach analyst review.

This is repository- and runtime-proven for the document-citation path. It is not production or release-artifact proof, and it does not claim semantic entailment or non-document citation families.

## Fail-closed behavior

- The validator rejects a missing or changed chunk, excerpt hash, locator, document/chunk-set/publication/index identity, subject scope, retrieval snapshot, or cutoff dependency.
- PostgreSQL stores the validation and ordered citation dependencies append-only with workspace-scoped foreign keys and immutable conflict detection.
- `awaiting_human` and `completed` database rows require exact numerical, citation, and sentence-lineage validation payloads and identities.
- Legacy post-numerical workflows reopen at `numerically_validated`; prior reports and review records are not mutated.
- Direct review reloads the report, frozen retrieval snapshot, current immutable source manifests, numerical validation, citation validation, and sentence lineage and reproduces them exactly.
- The macOS contract exposes the `Sources` stage and decodes its durable validation identity.

## Verification evidence

- Citation validator tests cover exact replay, content/hash drift, temporal cutoff drift, locator drift, subject-scope drift, and revalidation.
- Workflow tests prove citation failure cannot advance beyond `numerically_validated` and lineage failure cannot advance beyond `citations_validated`.
- PostgreSQL integration proves idempotent replay, immutable conflict rejection, append-only triggers, and workspace isolation.
- The real PostgreSQL restart E2E passes ingestion, publication, retrieval, numerical validation, citation dependency validation, sentence lineage, process restart, and one immutable analyst decision.
- Swift tests and the `RSIAtlas` product build pass with the new state.

## Evidence boundary and remaining work

- Criterion 53 remains `not_proven`: only document citations are covered; chain, market, code, and calculation citation resolution still require explicit contracts and runtime evidence.
- Criteria 51, 52, 59, and 60 remain `not_proven`: semantic support calibration, contradiction and supersession dependencies, native edit/inspection behavior, strict-offline/zero-egress evidence, owner-sealed qualification, and signed-artifact evidence remain open.
- A deterministic source failure must never be overridden by a probabilistic judge or repair path.
