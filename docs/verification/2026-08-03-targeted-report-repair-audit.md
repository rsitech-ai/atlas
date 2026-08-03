# Targeted Report Repair Audit — 2026-08-03

## Outcome

RSI Atlas now has content-addressed targeted-repair task and assessment contracts for the seven specified failure classes. A task identifies one or more affected sections, freezes every unaffected section, records authoritative calculation identities, carries the deterministic failure codes, and caps the round number at two.

Candidate assessment rejects changes to frozen sections, report scope, or authoritative calculation values/units/source lineage. A passing structural assessment can only return `requires_full_revalidation`; it explicitly cannot claim that deterministic failures were cleared.

Candidate assessment also rejects version-only no-ops, removed/added report sections, and candidates that do not change at least one affected section. Automatic repair rounds therefore cannot be consumed without a material scoped edit.

Migration `0021_report_repair_artifacts.sql` persists tasks and candidate assessments append-only. The repository replays exact typed payloads, binds them to stored original/candidate reports and any durable calculation dependencies, rejects immutable identity conflicts, and isolates every lookup and write by tenant/workspace.

Migration `0022_report_repair_revalidation.sql` adds append-only deterministic revalidation outcomes and a causal predecessor for round two. A round-two task is invalid unless its original report, exact content hash, and failure codes match a failed round-one candidate whose next action is `start_second_repair`. A second failure can only return `review_repeated_failure`; a fully revalidated repair returns `review_repaired_report`, so neither path can publish without analyst review.

The workflow detail API now projects all report versions in version order and each typed task/assessment/revalidation cycle. The macOS contract decodes that history and Report Studio exposes expandable version content plus explicit next-action copy and stable accessibility identifiers. The PostgreSQL evidence-to-report E2E recreates `ResearchServices` and `ResearchFacade` after persisting a repair, then proves both versions and `start_second_repair` survive restart.

## Evidence boundary

- Six focused contract tests cover section freezing, legacy round-one identity replay, round-three rejection, frozen-section and calculation mutation, full-revalidation disposition, round-two causal authority, and mandatory review after passing or repeated failure.
- The PostgreSQL integration suite passes 73 tests, including idempotent task/assessment/revalidation replay, causal round-two persistence, workspace isolation, immutable conflict rejection, and append-only trigger installation.
- Nineteen engine research/API tests pass; the real PostgreSQL evidence-to-report restart E2E passes with repair history; all 73 Swift tests pass.
- This is a contract and pure-validation foundation, not a report-writing model, automatic workflow loop, native editing surface, or production proof.
- Criterion 57 remains `not_proven` until the production workflow itself creates and advances repair cycles, new evidence routes through retrieval, review binds to the intended repaired version, and native interaction/signed-artifact behavior is proven.
