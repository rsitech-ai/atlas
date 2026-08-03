# Ingestion qualification audit — 2026-08-03

## Verdict

The ingestion foundation is development-qualified for bounded born-digital PDF processing and five
deterministic chunking families. It is not production-qualified. Scanned-document OCR, Docling,
measured parser fallback at runtime, sealed holdout promotion, and signed-artifact zero-egress
evidence remain open.

## Current evidence and gaps

| Criterion | Current evidence | Remaining production gate |
| --- | --- | --- |
| 10 — duplicates and versions | Admission and PostgreSQL persistence tests cover immutable acquisitions and duplicate identities. | Prove explicit new-version/supersession behavior in the native runtime and release artifact. |
| 11 — born-digital and scanned PDFs | The frozen born-digital corpus and 2026-08-03 native three-page import passed. | OCR is an unintegrated system-Tesseract helper; `image_only.pdf` is not processed through the ingestion graph. |
| 12 — measured parser fallback | The frozen corpus compares `pypdf`, `pdfminer.six`, and the blocked Docling candidate. The development policy selects `pypdf` because `pdfminer.six` loses rotated-crop content. | Runtime parser planning/fallback and governed Tier 1/Tier 2 promotion are absent. |
| 13 — canonical provenance | Canonical persistence, page reconstruction, parser evidence, hashes, and source elements are tested and were visible in the native run. | Qualify spatial/layout and OCR provenance across the sealed corpus. |
| 14 — five chunking families | Fixed-token, recursive, page-based, parent-child, and table-aware implementations have frozen deterministic goldens. | The full strategy registry and production selection policy remain incomplete. |
| 15 — parent-child/table-aware | Both families preserve source-element lineage in the synthetic development benchmark. | Add labelled retrieval outcomes, real tables, sealed holdouts, resource limits, and rollback evidence. |
| 16 — dense/lexical index | Index/publication and retrieval suites cover local deterministic embedding and PostgreSQL lexical paths; the native run published six chunks. | Prove both planes and degraded-mode behavior in a recorded production-shaped run. |
| 18 — atomic publication | PostgreSQL publication tests cover activation and the live run retained one active index across restart. | Prove rollback and failure injection without exposing staged content. |
| 19 — worker termination | Worker-supervision tests cover timeout, output bounds, process-group termination, and cleanup. | Prove checkpointed mid-ingestion restart without losing completed immutable outputs. |
| 22 — benchmarks | Frozen PDF and chunking manifests, fixtures, goldens, hashes, and deterministic tests exist. | Add OCR/layout, labelled retrieval, latency, memory, thermal, and sealed holdout results. |
| 23 — historical lineage | Canonical/chunk/index persistence tests use immutable identities and idempotent records. | Add an explicit reprocessing/supersession scenario and inspect history in the native artifact. |
| 24 — offline ingestion | Network-policy tests and authenticated UDS native ingestion exist. | Record network denial against the exact signed distribution artifact. |

## Defect closed in this slice

The parser service previously trusted any existing qualification JSON that named `pypdf`, bypassing
the qualification validator. The validator also accepted legacy records and ignored parser-version
or corpus drift. The corrected boundary always uses the validator and accepts a cached development
decision only when it is bound to:

- the v2 qualification schema;
- the current frozen benchmark manifest hash;
- the current qualification-policy source hash;
- the selected parser version and adapter source hash;
- a complete score set for every selected corpus fixture, with every accepted fixture passing.

Legacy, incomplete, forged-version, stale-manifest, stale-policy, and stale-adapter records fail
closed and trigger requalification rather than authorizing parsing.

## Readiness boundary

- Born-digital Tier 0 and five-family chunking: **development-qualified**.
- Parser cache authorization: **fail-closed and regression-tested**.
- Scanned/OCR and structure-aware parsing: **not implemented end to end**.
- Parser/chunker production policy: **not proven**.
- Signed release artifact: **not yet evaluated**.
