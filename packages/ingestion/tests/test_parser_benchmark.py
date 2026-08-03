from __future__ import annotations

import hashlib
import json

from rsi_atlas_document_worker.parsers import (
    DoclingParserCandidate,
    PdfMinerParserCandidate,
    PyPdfParserCandidate,
)
from rsi_atlas_ingestion import parser_benchmark
from rsi_atlas_ingestion.parser_benchmark import qualify_development_candidate, score_candidate


def test_pypdf_passes_born_digital_accept_fixtures() -> None:
    scores = score_candidate(PyPdfParserCandidate())
    accept = [score for score in scores if score.route == "accept"]
    assert accept
    assert all(score.status == "passed" for score in accept)
    assert all(score.page_coverage == 1.0 for score in accept)
    assert all(score.string_coverage == 1.0 for score in accept)


def test_pdfminer_fails_rotated_crop_string_coverage() -> None:
    scores = score_candidate(PdfMinerParserCandidate())
    rotated = next(score for score in scores if score.fixture == "rotated_crop_box.pdf")
    assert rotated.status == "failed"
    assert rotated.string_coverage < 1.0


def test_docling_remains_blocked_in_benchmark() -> None:
    scores = score_candidate(DoclingParserCandidate())
    assert scores
    assert all(score.status == "blocked" for score in scores)


def test_qualification_record_selects_tier0_pypdf() -> None:
    record = qualify_development_candidate(force=True)
    qualified = record["qualified_development_candidate"]
    assert qualified is not None
    assert qualified["candidate"] == "pypdf"
    assert qualified["production_promoted"] is False
    assert record["docling"]["status"] == "blocked_dependency_governance"


def test_cached_qualification_is_bound_to_manifest_and_candidate_version(
    monkeypatch, tmp_path
) -> None:
    qualification_path = tmp_path / "qualification.json"
    monkeypatch.setattr(parser_benchmark, "QUALIFICATION_PATH", qualification_path)
    manifest_sha256 = hashlib.sha256(parser_benchmark.MANIFEST.read_bytes()).hexdigest()
    manifest = parser_benchmark.load_manifest()
    scores = [
        {
            "fixture": fixture["fixture"],
            "partition": fixture["partition"],
            "route": fixture["expected_preflight_route"],
            "candidate": "pypdf",
            "status": "passed",
        }
        for fixture in manifest["fixtures"]
        if fixture["partition"] in parser_benchmark._QUALIFY_PARTITIONS
    ]
    qualification_path.write_text(
        json.dumps(
            {
                "schema_version": "rsi-atlas.phase-2b-parser-qualification.v2",
                "benchmark_manifest_sha256": manifest_sha256,
                "benchmark_policy_sha256": parser_benchmark._benchmark_policy_sha256(),
                "candidates": {"pypdf": scores},
                "qualified_development_candidate": {
                    "candidate": "pypdf",
                    "version": PyPdfParserCandidate.version,
                    "implementation_sha256": (
                        parser_benchmark._candidate_implementation_sha256("pypdf")
                    ),
                    "tier": 0,
                    "scope": "development_born_digital",
                    "production_promoted": False,
                },
            }
        ),
        encoding="utf-8",
    )

    assert parser_benchmark._load_valid_qualification() is not None

    payload = json.loads(qualification_path.read_text(encoding="utf-8"))
    payload["qualified_development_candidate"]["version"] = "stale-version"
    qualification_path.write_text(json.dumps(payload), encoding="utf-8")
    assert parser_benchmark._load_valid_qualification() is None

    payload["qualified_development_candidate"]["version"] = PyPdfParserCandidate.version
    payload["benchmark_manifest_sha256"] = "0" * 64
    qualification_path.write_text(json.dumps(payload), encoding="utf-8")
    assert parser_benchmark._load_valid_qualification() is None

    payload["benchmark_manifest_sha256"] = manifest_sha256
    payload["benchmark_policy_sha256"] = "0" * 64
    qualification_path.write_text(json.dumps(payload), encoding="utf-8")
    assert parser_benchmark._load_valid_qualification() is None

    payload["benchmark_policy_sha256"] = parser_benchmark._benchmark_policy_sha256()
    payload["qualified_development_candidate"]["implementation_sha256"] = "0" * 64
    qualification_path.write_text(json.dumps(payload), encoding="utf-8")
    assert parser_benchmark._load_valid_qualification() is None

    payload["qualified_development_candidate"]["candidate"] = {"not": "a name"}
    qualification_path.write_text(json.dumps(payload), encoding="utf-8")
    assert parser_benchmark._load_valid_qualification() is None

    payload["qualified_development_candidate"]["candidate"] = "pypdf"
    payload["qualified_development_candidate"]["implementation_sha256"] = (
        parser_benchmark._candidate_implementation_sha256("pypdf")
    )
    payload["candidates"]["pypdf"][0]["fixture"] = {"not": "a filename"}
    qualification_path.write_text(json.dumps(payload), encoding="utf-8")
    assert parser_benchmark._load_valid_qualification() is None


def test_incomplete_score_evidence_is_not_a_valid_cache(monkeypatch, tmp_path) -> None:
    qualification_path = tmp_path / "qualification.json"
    monkeypatch.setattr(parser_benchmark, "QUALIFICATION_PATH", qualification_path)
    qualification_path.write_text(
        json.dumps(
            {
                "schema_version": "rsi-atlas.phase-2b-parser-qualification.v2",
                "benchmark_manifest_sha256": hashlib.sha256(
                    parser_benchmark.MANIFEST.read_bytes()
                ).hexdigest(),
                "benchmark_policy_sha256": parser_benchmark._benchmark_policy_sha256(),
                "candidates": {"pypdf": []},
                "qualified_development_candidate": {
                    "candidate": "pypdf",
                    "version": PyPdfParserCandidate.version,
                    "implementation_sha256": (
                        parser_benchmark._candidate_implementation_sha256("pypdf")
                    ),
                    "tier": 0,
                    "scope": "development_born_digital",
                    "production_promoted": False,
                },
            }
        ),
        encoding="utf-8",
    )

    assert parser_benchmark._load_valid_qualification() is None


def test_legacy_unbound_qualification_cache_is_rejected(monkeypatch, tmp_path) -> None:
    qualification_path = tmp_path / "qualification.json"
    monkeypatch.setattr(parser_benchmark, "QUALIFICATION_PATH", qualification_path)
    qualification_path.write_text(
        json.dumps(
            {
                "schema_version": "rsi-atlas.phase-2b-parser-qualification.v1",
                "qualified_development_candidate": {
                    "candidate": "pypdf",
                    "version": PyPdfParserCandidate.version,
                    "tier": 0,
                    "scope": "development_born_digital",
                    "production_promoted": False,
                },
            }
        ),
        encoding="utf-8",
    )

    assert parser_benchmark._load_valid_qualification() is None
