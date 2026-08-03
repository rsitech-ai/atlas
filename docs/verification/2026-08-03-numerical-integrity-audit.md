# Numerical integrity qualification audit — 2026-08-03

## Proven by automated checks in this slice

- A closed operation registry implements sum, difference, ratio, and percent change with pinned 80-digit `Decimal` execution semantics. It does not evaluate caller-provided expressions or fall back to binary floating point.
- Each calculation manifest freezes formula, implementation version, ordered immutable inputs, source hashes, source timestamps, units, as-of cutoff, output, execution environment, test status, qualification hash, and a deterministic reproducibility hash.
- Execution rejects noncanonical decimal strings, observations after the cutoff, duplicate inputs, incompatible units, invalid arity, and zero denominators. Revalidation recomputes from the frozen inputs and rejects a different active qualification.
- The report validator scans every numeric token in every report section. Each token must have one exact character-span binding to either a direct-support citation/assertion or a revalidated calculation output with the same canonical value and unit.
- Validation binds all section titles, prose, assertion links, and the report identity. A changed displayed value invalidates the prior validation rather than silently inheriting it.
- Migration `0017_numerical_validation_artifacts.sql` stores calculation manifests, numerical validations, and their ordered relationships behind tenant/workspace keys, foreign keys, identity checks, one-validation-per-report uniqueness, and append-only update/delete/truncate triggers.
- PostgreSQL integration proves atomic/idempotent persistence, typed replay, conflict rejection, complete relationship replay, and workspace isolation.
- A durable `numerically_validated` workflow checkpoint now sits between drafting and human review. Database constraints require its exact stored validation ID and payload for `numerically_validated`, `awaiting_human`, and `completed`; legacy pre-gate attempts reopen at `drafted` for revalidation.
- Direct report review replays the stored report content, bindings, calculations, and active development qualification before accepting a rationale. A report without durable numerical validation cannot use the direct review path.
- Python restart E2E completes evidence → cited report → numerical checkpoint → process reconstruction → revalidation → immutable review. Swift decodes and displays the new checkpoint stage without treating it as an unknown contract value.

The complete local gate passed on the mandatory-checkpoint implementation with **1,390 Python tests passed, one optional test skipped, 71 Swift tests passed, and the Swift `RSIAtlas` product built**. After final scope-binding and completed-checkpoint integrity hardening, two full-suite attempts under extreme host load hit unrelated PostgreSQL lifecycle/zero-egress harness failures that passed immediately in isolation. The later exact-head sentence-lineage gate provided the calm-host closure: **1,394 Python tests passed, one optional skip, 72 Swift tests passed, and the Swift product built**, including the numerical hardening.

## Evidence boundary

This is backend automated evidence, not production proof. Criteria 49, 54, and 59 and Appendix D numerical integrity remain `not_proven` because:

- the mandatory workflow uses an explicitly development-only automated qualification hash rather than an owner-approved sealed policy;
- formula coverage and display rules do not yet cover currency conversion, rounding, price time, denominators, signs, percentage-point wording, annualization, or supply definitions;
- calculation requests, manifests, and validation results are not yet exposed through the engine/native workflow;
- restart replay, reference-hardware/resource evidence, strict-offline capture, native accessibility, and signed-artifact evidence are absent;
- exact sentence/assertion/citation/numerical-span lineage is now implemented as a later deterministic gate, while locator/artifact/temporal replay, calibrated semantic judges, randomized pairwise evaluation, and targeted capped repair remain open.

## Next implementation sequence

1. Pin an owner-reviewed calculation policy and qualification fixture; replace the development-only qualification in the production composition root.
2. Add typed rounding, currency, point-in-time price, annualization, percentage-point, and supply-definition policies with frozen golden cases.
3. Extend the implemented exact sentence spans with citation locator/artifact/temporal replay, then calibrate citation/numerical judges without allowing them to override deterministic failures.
4. Exercise create, validate, edit, invalidate, revalidate, quit/relaunch, and inspect in the native app before advancing any acceptance status.
