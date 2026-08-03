# Owner-private UDS zero-egress reflection

## Task

- **ID / title:** RSI Atlas development app zero-egress closure
- **Date:** 2026-08-03
- **Scope:** Authenticated release-mode Unix socket ownership and exact debug-app network denial.
- **Authority boundary:** Local code, tests, runtime verification, documentation, and commit only; no signing, notarization, release publication, PR, or push.

## Success and Risk

- **Success criteria:** The engine exposes one authenticated owner-private UDS, no loopback-TCP flag is needed by the app probe, external TCP/mDNS are denied, exact UDS access succeeds, the app exits normally, and the socket is cleaned safely.
- **Hypothesis 1:** The zero-egress verifier was rejecting a valid owner-private UDS incorrectly.
- **Hypothesis 2:** The engine's Uvicorn UDS creation was more permissive than Atlas policy.
- **Hypothesis 3:** Running against an external QA engine required changing release transport semantics.
- **Rollback path:** Restore the prior `uds=` launch and retain zero-egress as failed development evidence; never weaken the owner-private socket policy or claim signed-artifact proof.

## Candidate Directions

| Candidate | Expected benefit | Main risk | Evidence before choice | Decision |
|---|---|---|---|---|
| Relax the verifier or chmod after Uvicorn startup | Small change | Race exposes an unauthorized socket and weakens the release boundary | Direct stat showed mode `0666`; policy correctly rejected it before app launch | Rejected |
| Pre-bind, verify, and pass the open UDS descriptor | Owner-only mode exists before listening; cleanup can be identity-bound | Requires explicit lifecycle coverage | Uvicorn source hard-coded `0o666`; its runner accepts a pre-opened `fd` | Retained |
| Reuse `RSI_ATLAS_ALLOW_LOOPBACK_TCP=1` only to suppress the embedded engine | No Swift change | QA intent is conflated with a transport permission | Release configuration still chose UDS, but the flag's meaning was misleading | Rejected |
| Add debug-only external-engine and timed-exit arguments | Exact app process can run deterministically without release behavior changes | Debug seam must remain inert in release | Existing QA options are compile-time disabled in release | Retained |

## Evidence

- **First meaningful failure signal:** `verify_zero_egress.py` raised `Unix socket boundary must be owner-private`; `stat` showed the live `engine.sock` was mode `0666`.
- **Commands or runtime checks:** Focused IPC/server/verifier tests; Ruff/format/strict mypy; all Swift tests and product build; authenticated UDS readiness; socket/token stat; exact debug-app zero-egress run; post-shutdown path check.
- **What the evidence ruled in or out:** The verifier and Atlas policy were correct. The permissive mode originated in Uvicorn's own UDS bind. Prebinding at `0600` worked with both the real server and test runner; the app needed only a debug lifecycle seam, not a transport-policy exception.

## Decision

- **Root cause or remaining unknown:** Uvicorn's UDS path creates sockets at mode `0666`, which violates Atlas's owner-private release boundary. Signed-distribution behavior remains unverified.
- **Retained fix / direction:** Bind the exact `AF_UNIX` listener in Atlas, chmod and verify it at `0600`, pass the descriptor to Uvicorn, and unlink only the same socket identity. Use debug-only QA arguments for external-engine attachment and deterministic exit.
- **Why alternatives were rejected:** Post-bind chmod leaves a race; relaxing policy violates the spec; overloading the loopback flag gives the QA harness misleading authority.
- **Residual risk:** The verifier is development-component evidence and documents path-execution and descendant-observation limitations. The final signed nested runtime can still differ.
- **Rollback trigger:** Any mode drift, descriptor-launch incompatibility, stale/replaced socket removal, external-network canary success, app timeout, or signed-artifact mismatch.

## Reusable Lesson

- **Pattern to retain:** Enforce filesystem capability permissions before a server begins listening, then hand the already-authorized descriptor to the framework.
- **Pattern to avoid:** Assuming framework defaults meet a stricter local IPC policy or applying permissions only after the listener is public.
- **Where it applies next:** Any local-only macOS service using framework-managed Unix sockets, especially signed apps with process/network isolation gates.
