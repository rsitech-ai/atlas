# Numerical integrity qualification audit — 2026-08-03

## Proven by automated checks in this slice

- A closed operation registry implements sum, difference, ratio, and percent change with pinned 80-digit `Decimal` execution semantics. It does not evaluate caller-provided expressions or fall back to binary floating point.
- Each calculation manifest freezes formula, implementation version, ordered immutable inputs, source hashes, source timestamps, units, as-of cutoff, output, execution environment, test status, qualification hash, and a deterministic reproducibility hash.
- Execution rejects noncanonical decimal strings, observations after the cutoff, duplicate inputs, incompatible units, invalid arity, and zero denominators. Revalidation recomputes from the frozen inputs and rejects a different active qualification.
- The report validator scans every numeric token in every report section. Each token must have one exact character-span binding to either a direct-support citation/assertion or a revalidated calculation output with the same canonical value and unit.
- Validation binds all section titles, prose, assertion links, and the report identity. A changed displayed value invalidates the prior validation rather than silently inheriting it.
- Migration `0017_numerical_validation_artifacts.sql` stores calculation manifests, numerical validations, and their ordered relationships behind tenant/workspace keys, foreign keys, identity checks, one-validation-per-report uniqueness, and append-only update/delete/truncate triggers.
- PostgreSQL integration proves atomic/idempotent persistence, typed replay, conflict rejection, complete relationship replay, and workspace isolation.

The full exact-working-content local gate passed after these changes: **1,388 Python tests passed, one optional test skipped, 70 Swift tests passed, and the Swift `RSIAtlas` product built**. Lock validation, Ruff check/format, strict mypy, parser dependency governance, and migration-backed PostgreSQL tests were green.

## Evidence boundary

This is backend automated evidence, not production proof. Criteria 49, 54, and 59 and Appendix D numerical integrity remain `not_proven` because:

- the research workflow does not yet require numerical validation before analyst review or publication;
- the active calculation qualification hash is injected by the caller rather than loaded from an owner-approved sealed policy;
- formula coverage and display rules do not yet cover currency conversion, rounding, price time, denominators, signs, percentage-point wording, annualization, or supply definitions;
- calculation requests, manifests, and validation results are not yet exposed through the engine/native workflow;
- restart replay, reference-hardware/resource evidence, strict-offline capture, native accessibility, and signed-artifact evidence are absent;
- sentence-level claim/citation lineage, calibrated semantic judges, randomized pairwise evaluation, and targeted capped repair remain separate open gates.

## Next implementation sequence

1. Make numerical validation a mandatory workflow checkpoint before `await_analyst_review`, with explicit unavailable/failed states and durable replay.
2. Pin an owner-reviewed calculation policy and qualification fixture; prevent arbitrary qualification hashes in the production composition root.
3. Add typed rounding, currency, point-in-time price, annualization, percentage-point, and supply-definition policies with frozen golden cases.
4. Add sentence-level report spans and dependency invalidation, then calibrate citation/numerical judges without allowing them to override deterministic failures.
5. Exercise create, validate, edit, invalidate, revalidate, quit/relaunch, and inspect in the native app before advancing any acceptance status.
