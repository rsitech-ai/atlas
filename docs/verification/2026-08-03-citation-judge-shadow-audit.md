# Citation Judge Shadow Calibration Audit — 2026-08-03

## Outcome

RSI Atlas now has a frozen, typed, offline calibration harness for citation-entailment judge predictions. It accepts only owner-seal-referenced examples with at least two human labelers and explicit adjudication, freezes model/prompt versions and repeated predictions, and reports exact agreement, false-acceptance, false-rejection, repeat stability, Wilson confidence intervals, per-label precision/recall, and paired position/verbosity/citation-count/source-authority bias disagreement.

The harness is shadow-only. It cannot promote a judge or participate in report review, and the existing operational judge entry point remains blocked as uncalibrated.

## Safety properties

- Deterministic failures return `deterministic_block` before any judge prediction is counted.
- Missing owner seal, missing predictions, unknown examples, repeated example/repetition keys, or mixed model/prompt identities fail closed.
- Any false-acceptance rate above the shadow policy, agreement below policy, or repeat stability below policy rejects the candidate.
- A perfect small fixture still returns `continue_shadow_evaluation` with `insufficient_owner_sealed_breadth`; it never becomes production evidence.
- Dataset and result identities bind the full labelled inputs, owner-seal reference, predictions, metrics, outcome, and reasons.
- Read-only bounded loaders validate the exact JSON wire contracts and reject missing owner seals, malformed data, empty prediction sets, and oversized inputs.
- The read-only `rsi-atlas-citation-judge-calibration` command emits a content-addressed JSON result without changing dataset or prediction files.

## Current evidence

- Ten focused tests cover dataset tampering, exact metrics and confidence intervals, per-label precision/recall, weak-candidate rejection, insufficient-breadth shadow behavior, deterministic precedence, missing owner seal/predictions, complete label-preserving bias pairs, paired-bias rejection, bounded file loading, and read-only command execution.
- The complete contracts/evaluation cluster passes 38 tests with Ruff and mypy clean.

## Evidence boundary and owner gate

- No owner-sealed calibration/adversarial/holdout corpus has been supplied or run.
- No qualified local judge model, prompt, hardware/resource profile, real owner-labelled bias slice, or zero-egress runtime evidence has been admitted.
- Criteria 51, 55, and 95 remain `not_proven`. The local harness is ready for frozen inputs; actual model qualification now requires owner-sealed labels and a governed local model artifact.
