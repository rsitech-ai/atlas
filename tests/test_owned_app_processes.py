"""Behavioral ownership checks for the native launcher cleanup boundary."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_owned_process_ids_include_exact_binary_with_qa_arguments() -> None:
    executable = "/workspace/dist/RSIAtlas.app/Contents/MacOS/RSIAtlas"
    process_rows = (
        f"  101 {executable}",
        f"  102 {executable} --qa-external-engine --qa-protocols-assets",
        f"  103 {executable}-helper --qa-external-engine",
        "  104 /bin/zsh -c launch RSIAtlas",
        "not-a-process-row",
    )

    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "script" / "owned_app_processes.py"),
            "--executable",
            executable,
            "--stdin",
        ],
        input="\n".join(process_rows) + "\n",
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert result.stdout.splitlines() == ["101", "102"]
    assert result.stderr == ""
