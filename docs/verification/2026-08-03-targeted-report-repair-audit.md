# Targeted Report Repair Audit — 2026-08-03

## Outcome

RSI Atlas now has content-addressed targeted-repair task and assessment contracts for the seven specified failure classes. A task identifies one or more affected sections, freezes every unaffected section, records authoritative calculation identities, carries the deterministic failure codes, and caps the round number at two.

Candidate assessment rejects changes to frozen sections, report scope, or authoritative calculation values/units/source lineage. A passing structural assessment can only return `requires_full_revalidation`; it explicitly cannot claim that deterministic failures were cleared.

Candidate assessment also rejects version-only no-ops, removed/added report sections, and candidates that do not change at least one affected section. Automatic repair rounds therefore cannot be consumed without a material scoped edit.

Migration `0021_report_repair_artifacts.sql` persists tasks and candidate assessments append-only. The repository replays exact typed payloads, binds them to stored original/candidate reports and any durable calculation dependencies, rejects immutable identity conflicts, and isolates every lookup and write by tenant/workspace.

Migration `0022_report_repair_revalidation.sql` adds append-only deterministic revalidation outcomes and a causal predecessor for round two. A round-two task is invalid unless its original report, exact content hash, and failure codes match a failed round-one candidate whose next action is `start_second_repair`. A second failure can only return `review_repeated_failure`; a fully revalidated repair returns `review_repaired_report`, so neither path can publish without analyst review.

The workflow detail API now projects all report versions in version order and each typed task/assessment/revalidation cycle. The macOS contract decodes that history and Report Studio exposes expandable version content plus explicit next-action copy and stable accessibility identifiers.

Typed repair start/submit commands now derive their authority from the persisted workflow, report, prior task, and revalidation. Candidate submission cannot provide validation IDs or a pass result: the coordinator runs numerical, citation, and lineage validators in order, persists partial failure evidence, rejects same-ID/different-content retries, and rebinds a fully validated repaired version as the workflow review target. Approval is blocked from the moment a repair task exists until the exact repaired target passes all deterministic gates.

The real PostgreSQL/API E2E now exercises both automatic rounds. Round one deliberately corrupts citation lineage and returns `start_second_repair`; premature approval is rejected; round two is derived from the stored failure despite caller-supplied failure codes, passes with version 3, survives service/facade restart, and receives exactly one immutable approval.

Migration `0023_failed_repair_review_checkpoint.sql` closes the alternate terminal path. When round two also fails, the workflow clears validator IDs from the previously reviewable report and binds the exact failed candidate, repair task, and revalidation to `repair_review_required`. Approval is unavailable; only reject or mark-unresolved dispositions can end the workflow. The decision is append-only, idempotent, and attached to the failed candidate. The macOS canvas decodes this state and presents only non-publishing controls with explicit failure copy and stable accessibility identifiers. Request-more-evidence remains unavailable here until the frozen retrieval-expansion path exists.

The PostgreSQL/API E2E now also creates a second workflow whose two repairs both fail citation validation. It recreates `ResearchServices` and `ResearchFacade`, replays the failed version 3 checkpoint with empty validator bindings, rejects approval, records `mark_unresolved`, and proves the same decision retry is idempotent.

## Evidence boundary

- Six focused contract tests cover section freezing, legacy round-one identity replay, round-three rejection, frozen-section and calculation mutation, full-revalidation disposition, round-two causal authority, and mandatory review after passing or repeated failure.
- The PostgreSQL integration suite passes 73 tests, including idempotent task/assessment/revalidation replay, causal round-two persistence, workspace isolation, immutable conflict rejection, and append-only trigger installation.
- Fifty-one focused domain/workflow/storage/API/E2E tests pass; the real PostgreSQL evidence-to-report E2E proves both passing-repair and repeated-failure paths across service reconstruction; all 75 Swift tests and the macOS product build pass.
- This does not supply a report-writing model, automatic failure-to-task detector, retrieval expansion, native editing/submission surface, or production proof.
- Criterion 57 remains `not_proven`: evidence-changing failure kinds correctly stop with `retrieval_required` but do not yet run a frozen retrieval expansion; native scoped editing/submission and signed-artifact interaction remain open.
