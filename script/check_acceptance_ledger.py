#!/usr/bin/env python3
"""Validate the production acceptance ledger against the normative specification."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, NamedTuple

ROOT = Path(__file__).parents[1]
DEFAULT_SPEC = ROOT / "docs/superpowers/specs/2026-07-18-rsi-atlas-design.md"
DEFAULT_LEDGER = ROOT / "docs/acceptance-ledger.json"
SCHEMA_VERSION = "rsi-atlas.acceptance-ledger.v1"
_CRITERION_RE = re.compile(r"^(\d+)\. (.+)$")
_SECTION_RE = re.compile(r"^### 33\.\d+ (.+)$")
_STATUS_VALUES = {"not_proven", "proven", "excluded_by_owner"}


class SpecCriterion(NamedTuple):
    entry_id: str
    section: str
    requirement: str


class SpecVerificationRow(NamedTuple):
    entry_id: str
    capability: str
    requirement: str


class Specification(NamedTuple):
    criteria: tuple[SpecCriterion, ...]
    verification_rows: tuple[SpecVerificationRow, ...]


class LedgerEntry(NamedTuple):
    entry_id: str
    requirement: str
    status: str
    evidence_refs: tuple[str, ...]
    automated_evidence: tuple[str, ...]
    runtime_evidence: tuple[str, ...]
    artifact_evidence: tuple[str, ...]
    next_action: str | None
    owner_gate: str | None


class Ledger(NamedTuple):
    schema_version: str
    source_spec: str
    source_commit: str
    criteria: tuple[LedgerEntry, ...]
    verification_rows: tuple[LedgerEntry, ...]


def _section(text: str, *, start: str, end: str) -> str:
    try:
        return text.split(start, 1)[1].split(end, 1)[0]
    except IndexError as error:
        raise ValueError(f"specification section is missing: {start}") from error


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    if not slug:
        raise ValueError("verification capability has no stable identifier")
    return slug


def parse_specification(text: str) -> Specification:
    criteria_text = _section(
        text,
        start="## 33. Acceptance criteria",
        end="## 34. Delivery decomposition",
    )
    criteria: list[SpecCriterion] = []
    current_section = ""
    for raw_line in criteria_text.splitlines():
        line = raw_line.strip()
        section_match = _SECTION_RE.fullmatch(line)
        if section_match:
            current_section = section_match.group(1)
            continue
        criterion_match = _CRITERION_RE.fullmatch(line)
        if criterion_match:
            if not current_section:
                raise ValueError("criterion appears before a Section 33 group")
            criteria.append(
                SpecCriterion(
                    entry_id=criterion_match.group(1),
                    section=current_section,
                    requirement=criterion_match.group(2),
                )
            )

    appendix_text = _section(
        text,
        start="## Appendix D. System-wide verification matrix",
        end="## Appendix E. Implementation-plan inputs",
    )
    verification_rows: list[SpecVerificationRow] = []
    for raw_line in appendix_text.splitlines():
        line = raw_line.strip()
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) != 2 or cells[0] in {"Capability", "---"} or set(cells[0]) == {"-"}:
            continue
        verification_rows.append(
            SpecVerificationRow(
                entry_id=_slug(cells[0]),
                capability=cells[0],
                requirement=cells[1],
            )
        )

    expected_ids = tuple(str(value) for value in range(1, 135))
    observed_ids = tuple(item.entry_id for item in criteria)
    if observed_ids != expected_ids:
        raise ValueError("Section 33 criteria must be the complete ordered range 1..134")
    if len(verification_rows) != 20:
        raise ValueError("Appendix D must contain exactly 20 capability rows")
    return Specification(criteria=tuple(criteria), verification_rows=tuple(verification_rows))


def _optional_text(value: object, *, field: str, entry_id: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{entry_id}: {field} must be null or non-empty text")
    return value.strip()


def _string_tuple(value: object, *, field: str, entry_id: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise ValueError(f"{entry_id}: {field} must be a list of non-empty strings")
    return tuple(value)


def _ledger_entry(payload: object) -> LedgerEntry:
    if not isinstance(payload, dict):
        raise ValueError("ledger entries must be objects")
    entry_id = str(payload.get("id", ""))
    requirement = payload.get("requirement")
    status = payload.get("status")
    if not entry_id or not isinstance(requirement, str) or not requirement:
        raise ValueError("ledger entry id and requirement are required")
    if status not in _STATUS_VALUES:
        raise ValueError(f"{entry_id}: unsupported status {status!r}")
    return LedgerEntry(
        entry_id=entry_id,
        requirement=requirement,
        status=status,
        evidence_refs=_string_tuple(
            payload.get("evidence_refs"), field="evidence_refs", entry_id=entry_id
        ),
        automated_evidence=_string_tuple(
            payload.get("automated_evidence"), field="automated_evidence", entry_id=entry_id
        ),
        runtime_evidence=_string_tuple(
            payload.get("runtime_evidence"), field="runtime_evidence", entry_id=entry_id
        ),
        artifact_evidence=_string_tuple(
            payload.get("artifact_evidence"), field="artifact_evidence", entry_id=entry_id
        ),
        next_action=_optional_text(
            payload.get("next_action"), field="next_action", entry_id=entry_id
        ),
        owner_gate=_optional_text(payload.get("owner_gate"), field="owner_gate", entry_id=entry_id),
    )


def load_ledger(path: Path) -> Ledger:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("acceptance ledger must be a JSON object")
    criteria = payload.get("criteria")
    verification_rows = payload.get("verification_rows")
    if not isinstance(criteria, list) or not isinstance(verification_rows, list):
        raise ValueError("acceptance ledger criteria and verification_rows must be arrays")
    return Ledger(
        schema_version=str(payload.get("schema_version", "")),
        source_spec=str(payload.get("source_spec", "")),
        source_commit=str(payload.get("source_commit", "")),
        criteria=tuple(_ledger_entry(item) for item in criteria),
        verification_rows=tuple(_ledger_entry(item) for item in verification_rows),
    )


def _validate_entries(
    *,
    expected: tuple[SpecCriterion, ...] | tuple[SpecVerificationRow, ...],
    observed: tuple[LedgerEntry, ...],
    kind: str,
) -> list[str]:
    errors: list[str] = []
    expected_by_id = {item.entry_id: item for item in expected}
    observed_by_id = {item.entry_id: item for item in observed}
    if len(observed_by_id) != len(observed):
        errors.append(f"{kind}: duplicate ids")
    missing = sorted(set(expected_by_id) - set(observed_by_id))
    extra = sorted(set(observed_by_id) - set(expected_by_id))
    if missing:
        errors.append(f"{kind}: missing ids {', '.join(missing)}")
    if extra:
        errors.append(f"{kind}: unexpected ids {', '.join(extra)}")
    for entry_id in sorted(set(expected_by_id) & set(observed_by_id)):
        expected_requirement = expected_by_id[entry_id].requirement
        entry = observed_by_id[entry_id]
        if entry.requirement != expected_requirement:
            errors.append(f"{kind} {entry_id}: requirement drift")
        if entry.status == "not_proven" and not (entry.next_action or entry.owner_gate):
            errors.append(f"{kind} {entry_id}: unproven entry lacks next action or owner gate")
        if entry.status == "proven" and not (
            entry.automated_evidence and entry.runtime_evidence and entry.artifact_evidence
        ):
            errors.append(f"{kind} {entry_id}: proven entry lacks complete evidence")
        if entry.status == "excluded_by_owner" and not entry.owner_gate:
            errors.append(f"{kind} {entry_id}: owner exclusion lacks decision evidence")
    return errors


def validate_ledger(*, specification: Specification, ledger: Ledger) -> list[str]:
    errors: list[str] = []
    if ledger.schema_version != SCHEMA_VERSION:
        errors.append(f"unsupported ledger schema {ledger.schema_version!r}")
    if ledger.source_spec != "docs/superpowers/specs/2026-07-18-rsi-atlas-design.md":
        errors.append("ledger source_spec does not name the normative specification")
    if not re.fullmatch(r"[0-9a-f]{40}", ledger.source_commit):
        errors.append("ledger source_commit must be a full Git SHA")
    errors.extend(
        _validate_entries(
            expected=specification.criteria,
            observed=ledger.criteria,
            kind="criterion",
        )
    )
    errors.extend(
        _validate_entries(
            expected=specification.verification_rows,
            observed=ledger.verification_rows,
            kind="verification row",
        )
    )
    return errors


def _initial_entry(entry_id: str, requirement: str, *, label: str) -> dict[str, Any]:
    return {
        "id": entry_id,
        "requirement": requirement,
        "status": "not_proven",
        "evidence_refs": ["docs/acceptance-matrix.md"],
        "automated_evidence": [],
        "runtime_evidence": [],
        "artifact_evidence": [],
        "next_action": (
            f"Implement or audit {label} {entry_id}, then capture exact-head automated, "
            "runtime, and release-artifact evidence for this requirement."
        ),
        "owner_gate": None,
    }


def initialize_ledger(*, specification: Specification, path: Path, source_commit: str) -> None:
    payload = {
        "schema_version": SCHEMA_VERSION,
        "source_spec": "docs/superpowers/specs/2026-07-18-rsi-atlas-design.md",
        "source_commit": source_commit,
        "criteria": [
            _initial_entry(item.entry_id, item.requirement, label="criterion")
            for item in specification.criteria
        ],
        "verification_rows": [
            _initial_entry(item.entry_id, item.requirement, label="Appendix D capability")
            for item in specification.verification_rows
        ],
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, default=DEFAULT_SPEC)
    parser.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER)
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--source-commit")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    specification = parse_specification(args.spec.read_text(encoding="utf-8"))
    if args.initialize:
        if args.ledger.exists():
            print(f"refusing to overwrite existing ledger: {args.ledger}")
            return 2
        if not args.source_commit or not re.fullmatch(r"[0-9a-f]{40}", args.source_commit):
            print("--initialize requires --source-commit with a full Git SHA")
            return 2
        initialize_ledger(
            specification=specification,
            path=args.ledger,
            source_commit=args.source_commit,
        )
    ledger = load_ledger(args.ledger)
    errors = validate_ledger(specification=specification, ledger=ledger)
    if errors:
        for error in errors:
            print(error)
        return 1
    print(
        f"validated {len(ledger.criteria)} criteria and "
        f"{len(ledger.verification_rows)} verification rows"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
