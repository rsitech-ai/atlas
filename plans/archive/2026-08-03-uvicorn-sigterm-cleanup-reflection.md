# Reflection: Uvicorn SIGTERM cleanup boundary

## Task

- **ID / title:** Production closure — managed engine shutdown
- **Date:** 2026-08-03
- **Scope:** Authenticated UDS engine lifecycle under direct execution and `launchctl` supervision.
- **Authority boundary:** Local diagnosis, code, tests, runtime verification, and commits only; no external publication.

## Success and Risk

- **Success criteria:** Managed shutdown leaves no service, process, or Unix socket while retaining graceful application shutdown.
- **Hypothesis 1:** `run_engine.py` spawned an unreaped Uvicorn child.
- **Hypothesis 2:** A second independently launched engine was mistaken for a child.
- **Hypothesis 3:** Uvicorn's SIGTERM handling bypassed the outer socket context after graceful ASGI shutdown.
- **Rollback path:** Revert the signal-boundary helper and its two call sites if it changes normal signal semantics or prevents termination.

## Candidate Directions

| Candidate | Expected benefit | Main risk | Evidence before choice | Decision |
|---|---|---|---|---|
| Add subprocess reaping to `run_engine.py` | Would address a real parent/child leak | Invents a process boundary that does not exist | `uvicorn.run()` executes in the same PID; live process had `PPID 1` and a keepalive launchd job | Rejected |
| Delete the socket from the shell after job removal | Removes the visible residue | Races a replacement process and hides the lifecycle defect | Exact managed SIGTERM left a refused stale socket | Rejected |
| Adapt SIGTERM to Python interrupt semantics around Uvicorn | Preserves graceful shutdown and lets outer contexts finish | Must restore the prior handler and run on the main thread | Uvicorn 0.51 restores and re-raises captured SIGTERM with the OS default action | Retained |

## Evidence

- **First meaningful failure signal:** Uvicorn logged complete shutdown, yet a keepalive launchd job restarted the same command; removing that job left its UDS inode behind.
- **Commands or runtime checks:** Exact `launchctl print`, PID/PPID/PGID inspection, Uvicorn `Server.capture_signals` source inspection, direct SIGINT comparison, focused pytest, and managed start/readiness/remove verification.
- **What the evidence ruled in or out:** There was no Uvicorn subprocess or unreaped parent. Direct SIGINT already cleaned up. Managed SIGTERM was the distinct failing path.

## Decision

- **Root cause or remaining unknown:** Uvicorn 0.51 re-raises captured SIGTERM after restoring `SIG_DFL`; that immediate process action can occur before the enclosing UDS context unlinks its socket.
- **Retained fix / direction:** Temporarily map SIGTERM to Python's interrupt handler at the Uvicorn boundary, catch the resulting `KeyboardInterrupt`, and always restore the previous handler.
- **Why alternatives were rejected:** Process reaping targeted a nonexistent child; shell deletion was weaker, racy cleanup.
- **Residual risk:** Future Uvicorn signal changes could make the adapter redundant; exact managed lifecycle verification must remain in the release gate.
- **Rollback trigger:** Any non-terminating SIGTERM, handler restoration failure, or engine that remains after the configured shutdown deadline.

## Reusable Lesson

- **Pattern to retain:** Distinguish service-manager restart policy, process identity, ASGI shutdown, and outer resource cleanup with separate evidence.
- **Pattern to avoid:** Inferring parent/child topology from sequential PIDs in a shared log.
- **Where it applies next:** App-supervised fallback termination, launchd development jobs, embedded PostgreSQL cleanup, and packaged release smoke tests.
