"""Behavioral checks for the public acceptance ledger."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).parents[1]
CHECKER = ROOT / "script/check_acceptance_ledger.py"
LEDGER = ROOT / "docs/acceptance-ledger.json"


def _load_checker():
    specification = importlib.util.spec_from_file_location("check_acceptance_ledger", CHECKER)
    assert specification is not None and specification.loader is not None
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def test_acceptance_ledger_loads() -> None:
    checker = _load_checker()
    ledger = checker.load_ledger(LEDGER)
    assert ledger.schema_version == checker.SCHEMA_VERSION
    assert len(ledger.criteria) > 0


def test_unproven_entries_have_an_action_or_owner_gate() -> None:
    checker = _load_checker()
    ledger = checker.load_ledger(LEDGER)

    incomplete = [
        entry.entry_id
        for entry in (*ledger.criteria, *ledger.verification_rows)
        if entry.status == "not_proven" and not (entry.next_action or entry.owner_gate)
    ]

    assert incomplete == []
