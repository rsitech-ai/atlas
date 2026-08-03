# Subject Alert Authority Reflection

## Task

- **ID / title:** Production closure — canonical subject Research and Alerts dossier
- **Date:** 2026-08-03
- **Scope:** Workspace-scoped subject projections, durable filtering, and native dossier evidence.
- **Authority boundary:** Local code, tests, migrations, runtime, and commits only; no push or release.

## Success and Risk

- **Success criteria:** Research and Alerts display only exact, durable, workspace-scoped authority; missing or failed authority stays explicit.
- **Hypothesis 1:** Research workflows already freeze canonical `subject:<uuid>` identifiers and can be filtered directly.
- **Hypothesis 2:** Monitoring alerts use the same canonical identifier and can be filtered directly.
- **Hypothesis 3:** A dedicated immutable binding is required where source identity and canonical identity differ.
- **Rollback path:** Remove the new projection endpoints and migration before release; no external state is mutated.

## Candidate Directions

| Candidate | Expected benefit | Main risk | Evidence before choice | Decision |
|---|---|---|---|---|
| Direct alert filter | Minimal code and no new table | Conflates source and canonical identity | Contract names appeared aligned; test stubs used canonical IDs | Rejected after PostgreSQL proof |
| Immutable subject-alert binding | Preserves both authorities without inference | Additional registration workflow and migration | Durable alert contained `instrument:btc-usd` while registry requires `subject:<uuid>` | Retained |

## Evidence

- **First meaningful failure signal:** The focused PostgreSQL repository test rejected `instrument:btc-usd` as a canonical registry ID.
- **Commands or runtime checks:** Focused contract, engine, research, Swift, and PostgreSQL repository tests; strict Ruff and mypy checks.
- **What the evidence ruled in or out:** Direct monitoring-to-registry filtering is invalid; research queries remain directly canonical.

## Decision

- **Root cause or remaining unknown:** Monitoring subject IDs identify source instruments/entities and are not canonical registry records.
- **Retained fix / direction:** Keep direct canonical filtering for research; require an immutable, evidenced binding from a canonical subject to an existing durable alert.
- **Why alternatives were rejected:** Name inference and silent conversion would erase source authority; rejecting source IDs would break real monitoring.
- **Residual risk:** Operators still need a deliberate binding action before an alert appears in a canonical dossier.
- **Rollback trigger:** Any evidence that the binding can cross tenant/workspace boundaries, drift from its alert, or mutate after creation.

## Reusable Lesson

- **Pattern to retain:** Verify stored values and production repository projections before equating similarly named identity fields.
- **Pattern to avoid:** Treating syntactic `subject_id` fields as one authority without checking their namespace and lifecycle.
- **Where it applies next:** Observations, claims, market data, governance, and comparison dossier authorities.
