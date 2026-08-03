# Targeted Report Repair Audit — 2026-08-03

## Outcome

RSI Atlas now has content-addressed targeted-repair task and assessment contracts for the seven specified failure classes. A task identifies one or more affected sections, freezes every unaffected section, records authoritative calculation identities, carries the deterministic failure codes, and caps the round number at two.

Candidate assessment rejects changes to frozen sections, report scope, or authoritative calculation values/units/source lineage. A passing structural assessment can only return `requires_full_revalidation`; it explicitly cannot claim that deterministic failures were cleared.

Migration `0021_report_repair_artifacts.sql` persists tasks and candidate assessments append-only. The repository replays exact typed payloads, binds them to stored original/candidate reports and any durable calculation dependencies, rejects immutable identity conflicts, and isolates every lookup and write by tenant/workspace.

## Evidence boundary

- Three focused contract tests cover section freezing, round-three rejection, frozen-section mutation, calculation mutation, full-revalidation disposition, and no further round after round two.
- The PostgreSQL integration suite passes 73 tests, including idempotent repair task/assessment replay, workspace isolation, immutable conflict rejection, and append-only trigger installation.
- This is a contract and pure-validation foundation, not a report-writing model, automatic workflow loop, native editing surface, or production proof.
- Criterion 57 remains `not_proven` until the workflow freezes valid sections across restart, new evidence routes through retrieval, repeated failure requires review, every version is exposed for inspection, and native/signed-artifact behavior is proven.
