"""Regression contracts for writable runtime-root defaults."""

from __future__ import annotations

import re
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


def test_release_ipc_wait_budget_exceeds_launchd_restart_throttle() -> None:
    script = (ROOT / "script" / "build_and_run.sh").read_text(encoding="utf-8")

    match = re.search(r'ENGINE_START_TIMEOUT_SECONDS="([0-9]+)"', script)
    assert match is not None
    assert int(match.group(1)) >= 15
    assert '--timeout-seconds "$ENGINE_START_TIMEOUT_SECONDS"' in script
