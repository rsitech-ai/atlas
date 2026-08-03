# Development App Zero-Egress Verification — 2026-08-03

## Verdict

The exact debug `RSIAtlas` executable passed the repository's fail-closed offline sandbox while
using authenticated Unix-domain IPC. The verifier denied external TCP and the mDNS responder,
allowed only the exact engine socket, and observed a normal app exit. This is
`development_component_evidence`; it is not signed-distribution, notarization, Gatekeeper, or
clean-user proof.

## Defect found and retained fix

The first real run stopped before launching the app because Uvicorn created its Unix socket with
mode `0666`. Atlas correctly rejected that socket as non-owner-private. Uvicorn's UDS binding path
hard-codes that mode, so the release engine now pre-binds the exact `AF_UNIX` listener, changes it
to `0600`, verifies that it is a socket, and passes the open descriptor to Uvicorn. Cleanup removes
the path only when its device and inode still match the socket created by this process.

The debug app also gained two opt-in QA arguments: `--qa-external-engine` prevents an embedded
engine launch, and `--qa-exit-after-launch` terminates after three seconds. Both are inert in
release builds. This lets the verifier run the real SwiftUI executable against a separately
supervised authenticated UDS without enabling the loopback-TCP development flag.

## Automated and runtime evidence

The complete repository gate passed at exact code/evidence commit
`b2b734201ef55f333fdfa770247b6ad5a69c165b`: **1,437 Python tests passed**, one optional ONNX
test skipped, all **78 Swift tests passed**, and the Swift product built. Lock validation, Ruff,
Ruff formatting, strict mypy, and parser dependency governance also passed.

```text
uv run pytest -q packages/security/tests/test_ipc.py \
  services/engine/tests/test_server.py \
  packages/security/tests/test_zero_egress_verifier.py \
  tests/test_wait_engine_ipc.py
  44 passed

uv run ruff check <changed Python files>
uv run ruff format --check <changed Python files>
uv run mypy --strict packages/security/src services/engine/src
  passed

swift test --package-path apps/macos
  78 tests passed

swift build --package-path apps/macos --product RSIAtlas
  passed
```

The separately supervised engine reported `ipc_ready mode=unix_domain status=200`. Before app
launch, both `engine.sock` and `engine.token` were owned by the current user with mode `0600`.
After shutdown, the socket path no longer existed.

The retained exact verifier command was:

```text
RSI_ATLAS_DATA_ROOT=<isolated-cache-root> RSI_ATLAS_RELEASE_IPC=1 \
  uv run python infra/security/verify_zero_egress.py \
  --allow-unix-socket <isolated-cache-root>/ipc/engine.sock \
  --timeout-seconds 12 -- \
  apps/macos/.build/arm64-apple-macosx/debug/RSIAtlas \
  --qa-external-engine --qa-exit-after-launch
```

The verifier returned:

- `result=passed`, `profile=offline`, `evidence_label=development_component_evidence`;
- `external_tcp_denied=true`;
- `mdns_responder_socket_denied=true`;
- `local_unix_socket_allowed=true`;
- `target.exit_status=0`, `target.timed_out=false`;
- executable SHA-256 `6d149613f6edd4fa5f54f8cefa865ada7f63b95aca0c8adfe794804f6ae8ccf5`;
- sandbox-profile SHA-256 `5f6b106a3a98d2ee217ed1ec04f602eef660f10a9963be09043d75e2385bbd02`.

## Remaining boundary

- Criterion 114 has stronger development runtime evidence: release configuration selected only
  authenticated, owner-private UDS and exposed no TCP API in this run.
- Criterion 115 remains `not_proven` because the normative requirement is the exact production
  distribution artifact. Repeat the verifier against the final signed app and its nested runtime.
- The verifier binds execution by an opened-descriptor hash with path revalidation, not a
  kernel-bound path execution primitive. Its descendant cleanup uses polled process identity, so a
  very short-lived descendant could escape observation. Keep these limitations in signed-artifact
  acceptance.
- This run proves process network isolation and successful local status access. It does not replace
  the pending native interaction, appearance, keyboard, or VoiceOver acceptance matrix.
