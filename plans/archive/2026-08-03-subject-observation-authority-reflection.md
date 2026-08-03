# Subject Observation Authority Reflection

## Task

- **ID / title:** Production closure — canonical Market and Chain dossier authority
- **Date:** 2026-08-03
- **Scope:** Immutable observation bindings, strict read projections, and native dossier evidence.
- **Authority boundary:** Local code, tests, migrations, runtime, and commits only; no push or release.

## Success and Risk

- **Success criteria:** Market and Chain cards show exact durable observations without replacing
  provider/source identity, hiding quality/finality changes, or crossing workspace boundaries.
- **Hypothesis 1:** A canonical subject can query observations directly by its registry identifier.
- **Hypothesis 2:** One generic immutable binding can serve Market and Chain while typed projections
  retain category-specific semantics.
- **Hypothesis 3:** Observation quality and finality must remain live read authority even though the
  canonical-to-source identity decision is immutable.
- **Rollback path:** Remove migration 0031 and the new registration/projection routes before release;
  no external state is mutated.

## Candidate Directions

| Candidate | Expected benefit | Main risk | Evidence before choice | Decision |
|---|---|---|---|---|
| Direct canonical observation query | No registration table | Existing observation subjects are source namespaces such as `instrument:btc-usd` and `asset:btc` | Fixture and repository payloads | Rejected |
| Copy normalized observation into the subject record | Simple dossier read | Duplicates mutable quality, loses raw/source authority, and creates drift | Reorg quality updates preserve observation identity | Rejected |
| Immutable identity binding plus current observation join | Preserves canonical decision and current source truth | Requires explicit binding and integrity checks | Alert binding precedent plus observation lifecycle review | Retained |

## Evidence

- **First meaningful failure signal:** Stored market and chain fixtures use source identifiers rather
  than canonical `subject:<uuid>` identifiers.
- **Commands or runtime checks:** Contract red-green tests; migration-backed PostgreSQL tests; API
  and projection tests across market, Bitcoin, EVM, and Solana; strict Swift decoding/client/store/
  presentation tests; full repository regression.
- **What the evidence ruled in or out:** Direct identifier equality and copied snapshots are unsafe;
  one binding model can safely serve both categories when observation type/category compatibility is
  enforced at contract, repository, and database layers.

## Decision

- **Root cause or remaining unknown:** Registry identity and collector subject identity have
  different namespaces and governance; current quality may change after a reorg without changing
  the observation ID.
- **Retained fix / direction:** Freeze canonical subject, category, observation ID/type, selected
  source subject, confidence, evidence, and registration context; join the current observation on
  reads and fail closed on drift.
- **Why alternatives were rejected:** Name inference would invent identity; copying payloads would
  hide later orphan/stale/conflicted state and create two sources of truth.
- **Residual risk:** A deliberate analyst/governed registration action is still required, and
  production provider/data qualification remains open.
- **Rollback trigger:** Any cross-workspace binding, category/type mismatch, missing source subject,
  mutable binding, or projection that suppresses current quality/finality.

## Reusable Lesson

- **Pattern to retain:** Freeze identity decisions, not mutable source-state projections.
- **Pattern to avoid:** Promoting provider namespaces into canonical identity or duplicating source
  payloads inside dossier records.
- **Where it applies next:** Governance, Development, Claims, Contradictions, Tokenomics, Security,
  and Treasury authorities.
