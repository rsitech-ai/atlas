"""Regression contracts for writable runtime-root defaults."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APPLICATION_SUPPORT_ROOT = "Library/Application Support/ai.rsitech.RSIAtlas"


def test_native_launcher_defaults_outside_read_only_repository() -> None:
    script = (ROOT / "script" / "build_and_run.sh").read_text(encoding="utf-8")

    assert APPLICATION_SUPPORT_ROOT in script
    assert "RSI_ATLAS_DATA_ROOT:-$ROOT_DIR/.local" not in script


def test_recovery_harness_uses_the_same_external_runtime_default() -> None:
    script = (ROOT / "script" / "recovery_harness.sh").read_text(encoding="utf-8")

    assert APPLICATION_SUPPORT_ROOT in script
    assert "RSI_ATLAS_DATA_ROOT:-$ROOT_DIR/.local" not in script


def test_ipc_waiter_defers_to_the_engine_runtime_default() -> None:
    script = (ROOT / "script" / "wait_engine_ipc.py").read_text(encoding="utf-8")

    assert 'os.environ.setdefault("RSI_ATLAS_DATA_ROOT"' not in script
