# RSI Atlas

RSI Atlas is a local-first crypto research workstation for Apple silicon Macs.
It keeps documents, retrieval, and cited report drafts on-device: PostgreSQL
and the research engine run as an owner-only local runtime, not a hosted
service.

Maintained by [RSI Tech](https://rsitech.ai). Licensed under
[Apache-2.0](LICENSE); third-party notes are in [NOTICE](NOTICE).

> Research software. Outputs are not financial advice. Atlas has no wallet,
> signing, or private-key authority.

## Current status

The repository contains a usable unsigned runtime: document admission,
governed PDF parse, chunking, hybrid retrieval, a SwiftUI command center, and
a self-contained app candidate that supervises a bundled engine over
authenticated Unix IPC.

Developer ID signing, notarization, clean-install proof, and sealed embedding
promotion are not claimed.

## Requirements

- Apple silicon Mac, macOS 15 or later
- Xcode command-line tools (Swift 6)
- Python 3.11+ and [uv](https://docs.astral.sh/uv/)
- Homebrew PostgreSQL 17.10 and pgvector 0.8.5 for development and release
  construction; the assembled app does not depend on Homebrew at runtime

## Quick start

```bash
git clone https://github.com/rsitech-ai/atlas.git
cd atlas
uv sync
./infra/local/postgres.sh start
./script/build_and_run.sh --verify
```

This syncs the workspace, starts the project-owned Postgres cluster under
`.local`, launches the engine on `127.0.0.1:8765`, stages `dist/RSIAtlas.app`,
and checks the degraded-only-model component contract.

Unix-domain IPC instead of loopback TCP:

```bash
./script/build_and_run.sh --release-ipc
```

## Verify

```bash
uv lock --check
uv run ruff check packages services infra
uv run ruff format --check packages services infra
uv run mypy packages services infra
RSI_ATLAS_TEST_DATABASE_URL="$(./infra/local/postgres.sh test-url)" uv run pytest -q
uv run atlas doctor --json
swift test --package-path apps/macos
swift build --package-path apps/macos --product RSIAtlas
```

CI runs lint, typecheck, and a database-free unit subset. Full Postgres
integration needs the local Unix-socket URL above.

## Optional OSS embeddings

Default tests use fixture vectors. For the governed offline candidate:

```bash
uv sync --package rsi-atlas-ingestion --extra onnx
uv run python script/install_embedding_model.py --download
export RSI_ATLAS_EMBEDDER=onnx
export RSI_ATLAS_EMBEDDING_ARTIFACT_DIR="/path/to/artifact-dir"
```

Without that, prefer `oss_token_hash_v1` for production-local dense vectors.
Neither path is a sealed production embedding promotion.

## Documentation

- [Acceptance matrix](docs/acceptance-matrix.md)
- [Dependency governance](docs/dependency-governance/)
- [Contributing](CONTRIBUTING.md)
- [Security](SECURITY.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)

Contact: [info@rsitech.ai](mailto:info@rsitech.ai)
