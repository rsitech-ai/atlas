# Targeted Report Repair Audit — 2026-08-03

## Outcome

RSI Atlas now has content-addressed targeted-repair task and assessment contracts for the seven specified failure classes. A task identifies one or more affected sections, freezes every unaffected section, records authoritative calculation identities, carries the deterministic failure codes, and caps the round number at two.

Candidate assessment rejects changes to frozen sections, report scope, or authoritative calculation values/units/source lineage. A passing structural assessment can only return `requires_full_revalidation`; it explicitly cannot claim that deterministic failures were cleared.

Candidate assessment also rejects version-only no-ops, removed/added report sections, and candidates that do not change at least one affected section. Automatic repair rounds therefore cannot be consumed without a material scoped edit.

Migration `0021_report_repair_artifacts.sql` persists tasks and candidate assessments append-only. The repository replays exact typed payloads, binds them to stored original/candidate reports and any durable calculation dependencies, rejects immutable identity conflicts, and isolates every lookup and write by tenant/workspace.

Migration `0022_report_repair_revalidation.sql` adds append-only deterministic revalidation outcomes and a causal predecessor for round two. A round-two task is invalid unless its original report, exact content hash, and failure codes match a failed round-one candidate whose next action is `start_second_repair`. A second failure can only return `review_repeated_failure`; a fully revalidated repair returns `review_repaired_report`, so neither path can publish without analyst review.

The workflow detail API now projects all report versions in version order and each typed task/assessment/revalidation cycle. The macOS contract decodes that history and Report Studio exposes expandable version content plus explicit next-action copy and stable accessibility identifiers.

Typed repair start/submit commands now derive their authority from the persisted workflow, report, prior task, and revalidation. Candidate submission cannot provide validation IDs or a pass result: the coordinator runs numerical, citation, and lineage validators in order, persists partial failure evidence, rejects same-ID/different-content retries, and rebinds a fully validated repaired version as the workflow review target. Approval is blocked from the moment a repair task exists until the exact repaired target passes all deterministic gates.

The real PostgreSQL/API E2E now exercises both automatic rounds. Round one deliberately corrupts citation lineage and returns `start_second_repair`; premature approval is rejected; the server immediately creates round two from the exact failed candidate, original task scope, and deterministic revalidation codes without a caller-authored start command. Version 3 then passes, survives service/facade restart, and receives exactly one immutable approval.

Migration `0023_failed_repair_review_checkpoint.sql` closes the alternate terminal path. When round two also fails, the workflow clears validator IDs from the previously reviewable report and binds the exact failed candidate, repair task, and revalidation to `repair_review_required`. Approval is unavailable; only reject or mark-unresolved dispositions can end the workflow. The decision is append-only, idempotent, and attached to the failed candidate. The macOS canvas decodes this state and presents only non-publishing controls with explicit failure copy and stable accessibility identifiers.

The PostgreSQL/API E2E now also creates a second workflow whose two repairs both fail citation validation. It recreates `ResearchServices` and `ResearchFacade`, replays the failed version 3 checkpoint with empty validator bindings, rejects approval, records `mark_unresolved`, and proves the same decision retry is idempotent.

Migrations `0024_report_repair_retrieval_expansion.sql` and `0025_report_repair_retrieval_variants.sql` add the required new-evidence path. Each evidence-changing failure maps to one typed strategy, retains the original subject and evidence scope, and stores up to four immutable query/run/snapshot variants. An abstention is inspectable but cannot authorize a candidate. Only an exact stored packet run can back a repaired report, and the workflow follows the repair graph across the changed run after restart.

The scoped text-edit command accepts only section identifier, title, and prose. The server derives the original report, next version, frozen sections, assertion/citation bindings, publication outcome, and timestamps from durable state. Unknown, duplicate, unaffected, empty, and no-op edits fail closed.

Evidence-changing repairs use a separate regeneration command. Before any specialist or report generation, the server requires the exact authorized persisted packet run and reloads its frozen snapshot. The generated report remains transient until a scoped candidate is derived: only affected sections and their generated assertion/citation lineage replace the original, while frozen sections retain their exact original lineage and the original report context remains authoritative. The candidate then enters the same numerical, citation-dependency, and sentence-lineage revalidation path.

The macOS Research Canvas decodes retrieval variants and original report identity, exposes text editors only for non-evidence failures, retains the original subject and one-to-four evidence pairs for expansion, and blocks evidence regeneration until a packet exists. For evidence failures it shows the affected text read-only, explains server-owned regeneration, and sends only the selected packet-run identity. Stable accessibility identifiers cover the repair surface, query, expansion, and submission controls.

Initial numerical, citation, and sentence-lineage validator exceptions now pass through a typed stage classifier that derives the repair kind and affected section identifiers from report structure, never error-message parsing or caller input. Workflow start/resume persists the resulting round-one task idempotently and returns the durable interrupted checkpoint. The public `repairs:start` route was removed, so neither macOS nor another API client can author failure kind, scope, or deterministic codes.

## Evidence boundary

- Fourteen focused domain tests cover section freezing, strict scoped-edit derivation, generated affected-lineage replacement, legacy round-one identity replay, round-three rejection, frozen-section and calculation mutation, full-revalidation disposition, round-two causal authority, packet-run authorization, and mandatory review after passing or repeated failure.
- The PostgreSQL integration suite passes 73 tests, including idempotent task/assessment/revalidation replay, causal round-two persistence, workspace isolation, immutable conflict rejection, and append-only trigger installation.
- Forty-eight focused workflow/domain/API tests pass. The real PostgreSQL evidence-to-report E2E automatically creates initial unsupported-claim, missing-citation, and repeated-failure tasks; it also proves pre-expansion rejection, abstention and idempotence, exact packet authorization, the four-variant cap, affected-lineage replacement, full revalidation, clean version history, cross-run restart, citation resolution, both terminal review paths, and immutable decisions. Ruff, Ruff format, and strict mypy pass. All 78 Swift tests and the Swift product build pass.
- This does not supply a qualified report-writing model, literal native click/restart evidence for both repair paths, calibrated semantic judge, zero-egress capture, or signed-artifact proof.
- Criterion 57 remains `not_proven` at the production level: the targeted/capped workflow is repo-ready and runtime-proven at the PostgreSQL/API layer, but literal native runtime, qualified-model, and release-artifact evidence remain open.
