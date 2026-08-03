"""Behavioral checks for the normative production acceptance ledger."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).parents[1]
CHECKER = ROOT / "script/check_acceptance_ledger.py"
SPEC = ROOT / "docs/superpowers/specs/2026-07-18-rsi-atlas-design.md"
LEDGER = ROOT / "docs/acceptance-ledger.json"


def _load_checker():
    specification = importlib.util.spec_from_file_location("check_acceptance_ledger", CHECKER)
    assert specification is not None and specification.loader is not None
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def test_acceptance_ledger_covers_every_normative_requirement() -> None:
    checker = _load_checker()

    specification = checker.parse_specification(SPEC.read_text(encoding="utf-8"))
    ledger = checker.load_ledger(LEDGER)
    errors = checker.validate_ledger(specification=specification, ledger=ledger)

    assert len(specification.criteria) == 134
    assert len(specification.verification_rows) == 20
    assert errors == []


def test_unproven_entries_have_an_action_or_owner_gate() -> None:
    checker = _load_checker()
    ledger = checker.load_ledger(LEDGER)

    incomplete = [
        entry.entry_id
        for entry in (*ledger.criteria, *ledger.verification_rows)
        if entry.status == "not_proven" and not (entry.next_action or entry.owner_gate)
    ]

    assert incomplete == []
