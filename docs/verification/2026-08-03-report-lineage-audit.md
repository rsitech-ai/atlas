# Report sentence-lineage audit — 2026-08-03

## Proven by automated checks in this slice

- Each rendered report span has a content-addressed binding to its exact character range, text hash, approved assertion IDs, direct-support citation IDs, and every numerical binding contained in that span.
- The deterministic writer baseline is lossless and fail-closed: only exact approved assertion text plus insignificant whitespace can enter review. Added prose-only claims, gaps, stale spans, missing citations, unresolved assertions, or incomplete numerical links are rejected.
- A lineage validation binds the report content hash, report identity, exact numerical-validation identity, ordered sentence bindings, validator version, and UTC validation time. Revalidation must reproduce the stored artifact exactly.
- Migration `0019_report_lineage_checkpoint.sql` stores validations and ordered sentence bindings behind tenant/workspace keys, report/numerical foreign keys, one-validation-per-report uniqueness, and append-only update/delete/truncate triggers.
- PostgreSQL integration proves idempotent persistence, conflict rejection, exact typed replay, relationship ordering, and workspace isolation.
- A durable `lineage_validated` checkpoint now sits between numerical validation and human review. Database constraints require the exact lineage validation and its numerical dependency in `lineage_validated`, `awaiting_human`, and `completed` states.
- Legacy workflows that reached review before this gate reopen at `numerically_validated` with explicit revalidation detail; prior immutable reports and review decisions are not rewritten.
- Direct review reloads and reproduces both stored numerical and sentence-lineage validations before accepting a rationale. The restart E2E exercises the real PostgreSQL migration, facade reconstruction, validation replay, and one immutable review.
- Swift decodes the durable checkpoint and shows a plain-language `Support` stage rather than silently treating the backend state as unknown.

Focused verification passed with **112 Python research/API/PostgreSQL integration tests** and the focused Swift decoding and presentation suites. The complete exact-head local gate then passed with **1,394 Python tests, one optional skip, 72 Swift tests, and a successful `RSIAtlas` product build**. Locked dependency resolution, Ruff check/format, strict mypy, parser governance, migrations, and PostgreSQL integration were included.

## Evidence boundary

Criteria 51, 59, and 60 remain `not_proven`. This slice provides a strict deterministic foundation, not complete production citation qualification:

- exact assertion realization intentionally rejects paraphrase and transition prose; a later semantic path must extract any new material claims and keep them unsupported until validated;
- citation locator resolution, artifact/excerpt replay, subject/time compatibility, supersession, contradiction, independence, and entailment calibration remain separate gates;
- no calibrated local semantic judge, human-labelled holdout, randomized pairwise evaluation, or capped targeted repair loop has been qualified;
- the native report surface does not yet inspect sentence dependencies or visibly invalidate/revalidate edited prose;
- strict-offline socket capture, accessibility/runtime interaction, owner-sealed policy, and signed-artifact evidence remain absent.

The deterministic gate cannot be overridden by a later model judge. A semantic validator may qualify supported paraphrase, but it may not make missing identities, stale hashes, unresolved citations, or incomplete numerical lineage pass.

## Next implementation sequence

1. Add deterministic locator/artifact/excerpt replay and subject/time compatibility to citation validation.
2. Freeze a human-labelled citation-entailment calibration set and qualify an offline judge with explicit abstention and deterministic-failure precedence.
3. Add typed, capped repair tasks for unsupported claim, missing citation, stale evidence, and numerical mismatch while preserving all report versions.
4. Expose sentence dependencies and invalidation in the native editor, then exercise edit → invalidate → repair/revalidate → quit/relaunch → review.
