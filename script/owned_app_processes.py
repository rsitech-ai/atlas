#!/usr/bin/env python3
"""List processes whose command is the exact RSI Atlas app binary plus optional arguments."""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path


def owned_process_ids(rows: Iterable[str], *, executable: str) -> list[int]:
    prefix = executable + " "
    process_ids: list[int] = []
    for row in rows:
        pid_text, separator, command = row.strip().partition(" ")
        if not separator or not pid_text.isdecimal():
            continue
        command = command.lstrip()
        if command == executable or command.startswith(prefix):
            process_ids.append(int(pid_text))
    return process_ids


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", required=True)
    parser.add_argument(
        "--stdin",
        action="store_true",
        help="Read a ps-compatible process table from stdin instead of querying the host.",
    )
    args = parser.parse_args(argv)
    executable = args.executable
    if not Path(executable).is_absolute() or any(character in executable for character in "\r\n\0"):
        parser.error("--executable must be a safe absolute path")

    if args.stdin:
        rows = sys.stdin
    else:
        result = subprocess.run(
            ["/bin/ps", "-axo", "pid=,command="],
            check=True,
            capture_output=True,
            text=True,
        )
        rows = result.stdout.splitlines()
    for process_id in owned_process_ids(rows, executable=executable):
        print(process_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
