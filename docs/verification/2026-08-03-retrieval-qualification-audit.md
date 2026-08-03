# Retrieval qualification audit — 2026-08-03

## Verdict

The active-publication development path supports local dense, PostgreSQL lexical, and protocol-
validated EVM, Solana, and Bitcoin exact
candidate generation, inspectable intent-weighted RRF, deterministic lexical post-reranking,
minimal coverage, honest abstention, and explicit dense-unavailable degradation. It is not the
production retrieval system described by Section 16 or acceptance criteria 25–40.

## Acceptance boundary

| Criteria | Current evidence | Remaining production gate |
| --- | --- | --- |
| 25–26 — identity | A shared indexing/query recognizer canonicalizes EVM addresses and Bitcoin transaction IDs, validates Solana 32-byte Base58 account keys, and validates Bitcoin Base58Check plus Bech32/Bech32m addresses. Exact hits participate in coverage. | Add canonical entity/alias resolution, ambiguity state, material-query blocking, runtime proof, and signed-artifact proof. |
| 27 — as-of | A deterministic cutoff manifest records query time and active publication/index IDs; complete retrieval executions are now frozen for replay. | Enforce historical source-time filtering and prove cutoff behavior in runtime and the release artifact. |
| 28–29 — planes and routing | Dense document, lexical, and EVM/Solana/Bitcoin exact planes run over active publications; query-family weights affect fusion. | Structured, edge, time-series, chain, development, and calculation planes plus validated intent routing are absent. |
| 30 — expansion | None in the current retrieval package. | Implement typed parent, table, figure, definition, footnote, governance, chain, and calculation expansion. |
| 31 — inspectability | Every fused item retains component data plane, raw score, and component rank. | Surface complete filters, weights, exclusions, version choice, and score traces in native and replay views. |
| 32–33 — reranking | Deterministic lexical overlap reorders RRF results and unexpected failures remain visible. | Qualify a local cross-encoder; constrain and evaluate any optional LLM reranker. |
| 34–35 — sufficiency/repair | Minimal primary-document and exact-hit coverage exists. | Add full requirement/contradiction/freshness coverage and bounded repair rounds. |
| 36 — abstention | Empty active evidence and exact lookup without an exact component deterministically abstain. | Qualify abstention precision/recall on labelled sealed cases and inspect it in the release artifact. |
| 37 — injection | A deterministic injection-probe suite exists. | Prove source instructions cannot influence tool/system authority end to end. |
| 38 — degradation | Expected dense embedding/model unavailability now skips only the dense plane, records partial coverage and missing evidence, and continues lexical/exact retrieval. Unexpected errors still fail visibly. | Prove missing vector index, reranker, large model, stale structured data, and missing chain snapshot scenarios in runtime and the signed artifact. |
| 39 — replay | Stored results and complete content-addressed run snapshots are database-immutable, strict-schema validated, workspace-scoped, and available through exact and recomputed read-only APIs. Snapshots atomically bind the query, plan, cutoff, replay metadata, unavailable planes, raw pre-fusion candidates, result, fusion/rerank/context policy, component versions, and relational row. A comparative API deterministically reports rank/score changes for a governed no-rerank policy using only the frozen candidates. | Freeze source/index inputs sufficient to rerun candidate retrievers, add broader governed policy comparisons and native inspection, then prove restart, zero-egress, and signed-artifact behavior. |
| 40 — promotion | A content-addressed frozen labelled fixture now runs the real RRF/lexical-rerank code under a versioned policy with MRR, recall, abstention, critical-failure, p95 latency, peak-RSS, regression-drop, and rollback gates. The current reranker remains shadow-only; the harmful no-rerank candidate is rejected with rollback. | Replace the small repository fixture with owner-sealed labelled outputs spanning the complete retrieval roster, calibrate statistical/resource thresholds on reference hardware, and prove native plus signed-artifact promotion/rollback. |

## Defect closed in this slice

`HybridRetrievalService` previously embedded the query before running any candidate plane. A missing
or Safe-Mode-disabled embedding model therefore aborted lexical and exact retrieval, contradicting
the specified degraded mode.

The engine HTTP route and `ResearchFacade` also previously required the model capability before
calling retrieval, so Safe Mode could not reach the degraded path even after the retrieval-layer
fix. Those two premature gates are removed. Retrieval may now continue to deterministic
lexical/exact evidence, while model-dependent specialist/report operations and workflow resumption
remain explicitly blocked in Safe Mode. The Safe Mode path also disables research-run persistence,
so the degraded request remains read-only instead of mutating recovery-state data.

The corrected boundary introduces one explicit `DenseQueryUnavailable` signal. The engine translates
only expected Safe Mode and governed embedding errors into that signal. Retrieval then:

1. skips dense generation;
2. keeps lexical and exact planes active;
3. records `dense_document_retrieval` as partially satisfied;
4. records `dense_query_embedding_unavailable` in packet missing evidence;
5. still abstains when the remaining evidence is insufficient;
6. propagates every unexpected exception rather than silently falling back.

The exact-index and query paths also previously used separate EVM-only regular expressions. They now
share one deterministic protocol-aware recognizer. The recognizer preserves source order, removes
canonical duplicates, verifies Bitcoin Base58Check checksums, enforces the BIP 173/BIP 350 witness
version/checksum pairing, and accepts Solana account keys only when Base58 decoding yields exactly 32
bytes. Invalid checksums and wrong SegWit encodings are rejected rather than indexed as evidence.

Protocol constraints were checked against [BIP 173](https://bips.dev/173/),
[BIP 350](https://bips.dev/350/), the
[Bitcoin Base58Check reference](https://en.bitcoin.it/wiki/Base58Check), and Solana's
[account structure documentation](https://solana.com/docs/core/accounts/account-structure).

## Frozen replay foundation

Migration `0014_immutable_research_artifacts.sql` makes research runs, report drafts, and review
decisions append-only at the database boundary. `RetrievalResearchRepository.replay_exact` loads a
stored packet or abstention through its strict contract, rejects invalid or identity-mismatched
payloads, binds the payload back to the relational run metadata, and preserves tenant/workspace
isolation. The engine exposes that stored result through a read-only replay route and returns the
original typed identity unchanged. Migrations `0015_frozen_retrieval_snapshots.sql` and
`0016_require_complete_retrieval_snapshot.sql` add an atomic snapshot payload and deterministic
snapshot hash to each new run and reject partial column pairs. The snapshot includes the full
query and plan, replay metadata, unavailable planes, raw pre-fusion candidates, and stored result;
strict validation binds those values to each other, the frozen cutoff, and the relational row.
Re-saving the same snapshot is idempotent; reusing a deterministic run ID for any divergent
snapshot fails visibly.

Recomputed replay now runs RRF, the pinned reranker, coverage, and abstention exclusively from the
stored candidates, then rejects any result that differs from the immutable baseline. Comparative
replay applies the governed no-rerank candidate policy to those same candidates and returns a
content-addressed, inspectable rank/score diff. Neither path reads the active publication pointer or
current search index.

This is still not full criterion 39. The frozen boundary starts at pre-fusion candidates, so it can
recompute fusion/reranking/coverage but cannot yet rerun an alternative candidate retriever from
immutable source/index inputs. Native inspection, restart/zero-egress runtime proof, and signed-
artifact proof also remain absent.

## Harmful-promotion gate

`fixtures/evaluation/retrieval_promotion_v1.json` is a strict frozen labelled development fixture;
its declared source snapshot hash binds the canonical case payloads. The cases exercise a ranking
decision that requires lexical reranking, exact-identifier retention, and empty-evidence
abstention through the real fusion and rerank functions. The versioned policy in
`config/retrieval/promotion_policy_v1.json` pins the active configuration hashes, quality floors,
critical-failure ceiling, p95 latency and peak-RSS ceilings, allowed baseline drops, and rollback
target.

The current lexical-overlap reranker clears this small gate but returns only
`continue_shadow_evaluation`; the report contract hard-codes `authorizes_production=false`. A
no-rerank candidate lowers MRR, creates a critical top-rank failure, is deterministically rejected,
and requires rollback to the pinned lexical policy. This proves the gate machinery catches that
specific harmful regression. It does not qualify the component on owner-sealed cases, establish
confidence intervals, calibrate the resource ceilings on reference hardware, or prove the native
and signed-artifact promotion path.

The exact working content passed the complete local regression: 1,375 Python tests passed with one
optional ONNX artifact/runtime skip, 70 Swift tests passed, the `RSIAtlas` Swift product built, and
lock, Ruff check/format, strict mypy, and parser dependency governance passed. This is repository
and development-build evidence, not native replay operation or release-artifact proof.

## Readiness boundary

- Three-plane active-publication retrieval, including EVM/Solana/Bitcoin exact identifiers:
  **development-qualified**.
- Dense-unavailable lexical/exact degradation: **automated behavior proven**.
- Immutable exact, recomputed, and bounded comparative replay: **automated behavior proven**.
- Harmful no-rerank promotion rejection and rollback: **automated development behavior proven**.
- Production multi-plane retrieval and expansion: **not implemented**.
- Cross-encoder, full sufficiency/repair, labelled evaluation, candidate-retriever replay, and native replay inspection: **not proven**.
- Signed release artifact: **not yet evaluated**.
