"""Immutable deterministic citation-source replay contracts."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from hashlib import sha256
from json import dumps
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from rsi_atlas_contracts.document_parsing import DocumentContractModel

_ASSERTION_ID_PATTERN = r"^assertion:[0-9a-f]{64}$"
_CITATION_ID_PATTERN = r"^citation:[0-9a-f]{64}$"
_CHUNK_ID_PATTERN = r"^chunk:[0-9a-f]{64}$"
_CHUNK_SET_ID_PATTERN = r"^chunkset:[0-9a-f]{64}$"
_DEPENDENCY_ID_PATTERN = r"^citation-dependency:[0-9a-f]{64}$"
_ELEMENT_ID_PATTERN = r"^element:[0-9a-f]{64}$"
_MATERIAL_ID_PATTERN = r"^citation-source:[0-9a-f]{64}$"
_PUBLICATION_ID_PATTERN = r"^publication:[0-9a-f]{64}$"
_REPORT_ID_PATTERN = r"^report:[0-9a-f]{64}$"
_RUN_ID_PATTERN = r"^retrievalrun:[0-9a-f]{64}$"
_SNAPSHOT_ID_PATTERN = r"^[0-9a-f]{64}$"
_VALIDATION_ID_PATTERN = r"^citation-dependency-validation:[0-9a-f]{64}$"
_CANONICAL_ID_PATTERN = r"^canonical:[0-9a-f]{64}$"
_PACKET_ID_PATTERN = r"^evidencepacket:[0-9a-f]{64}$"
_SHA256_PATTERN = r"^[0-9a-f]{64}$"
_SUBJECT_PATTERN = r"^[a-z0-9][a-z0-9:_./-]{0,127}$"
_VERSION_PATTERN = r"^[a-z0-9][a-z0-9._/-]{0,63}$"


def _canonical_json(payload: object) -> str:
    return dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _utc_text(value: datetime) -> str:
    return value.isoformat(timespec="microseconds")


def citation_source_material_id(
    *,
    chunk_id: str,
    chunk_text_hash: str,
    source_element_ids: tuple[str, ...],
    page_numbers: tuple[int, ...],
    document_version_id: str,
    chunk_set_id: str,
    chunk_set_content_hash: str,
    chunk_set_artifact_id: str,
    chunk_set_artifact_digest: str,
    chunk_set_recorded_at: datetime,
    publication_id: str,
    index_version_id: UUID,
    publication_recorded_at: datetime,
) -> str:
    body = {
        "chunk_id": chunk_id,
        "chunk_set_artifact_digest": chunk_set_artifact_digest,
        "chunk_set_artifact_id": chunk_set_artifact_id,
        "chunk_set_content_hash": chunk_set_content_hash,
        "chunk_set_id": chunk_set_id,
        "chunk_set_recorded_at": _utc_text(chunk_set_recorded_at),
        "chunk_text_hash": chunk_text_hash,
        "document_version_id": document_version_id,
        "index_version_id": str(index_version_id),
        "page_numbers": list(page_numbers),
        "publication_id": publication_id,
        "publication_recorded_at": _utc_text(publication_recorded_at),
        "source_element_ids": list(source_element_ids),
    }
    return f"citation-source:{sha256(_canonical_json(body).encode('utf-8')).hexdigest()}"


class CitationSourceMaterial(DocumentContractModel):
    """Exact stored source state resolved independently from rendered report text."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    material_id: str = Field(pattern=_MATERIAL_ID_PATTERN)
    chunk_id: str = Field(pattern=_CHUNK_ID_PATTERN)
    chunk_text_hash: str = Field(pattern=_SHA256_PATTERN)
    source_element_ids: tuple[str, ...] = Field(min_length=1, max_length=100_000)
    page_numbers: tuple[int, ...] = Field(min_length=1, max_length=2_000)
    document_version_id: str = Field(pattern=_CANONICAL_ID_PATTERN)
    chunk_set_id: str = Field(pattern=_CHUNK_SET_ID_PATTERN)
    chunk_set_content_hash: str = Field(pattern=_SHA256_PATTERN)
    chunk_set_artifact_id: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    chunk_set_artifact_digest: str = Field(pattern=_SHA256_PATTERN)
    chunk_set_recorded_at: datetime
    publication_id: str = Field(pattern=_PUBLICATION_ID_PATTERN)
    index_version_id: UUID
    publication_recorded_at: datetime

    @field_validator("chunk_set_recorded_at", "publication_recorded_at")
    @classmethod
    def timestamps_are_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError("citation source timestamps must be timezone-aware UTC")
        return value

    @model_validator(mode="after")
    def material_is_self_verifying(self) -> Self:
        if len(set(self.source_element_ids)) != len(self.source_element_ids):
            raise ValueError("source_element_ids must be unique")
        if any(re.fullmatch(_ELEMENT_ID_PATTERN, item) is None for item in self.source_element_ids):
            raise ValueError("source_element_ids contain an invalid identity")
        if tuple(sorted(set(self.page_numbers))) != self.page_numbers:
            raise ValueError("page_numbers must be sorted and unique")
        if any(page < 1 or page > 2_000 for page in self.page_numbers):
            raise ValueError("page_numbers must be within [1, 2000]")
        if self.chunk_set_artifact_id != f"sha256:{self.chunk_set_content_hash}":
            raise ValueError("chunk-set artifact identity does not match content hash")
        if self.chunk_set_artifact_digest != self.chunk_set_content_hash:
            raise ValueError("chunk-set artifact digest does not match content hash")
        expected = citation_source_material_id(
            chunk_id=self.chunk_id,
            chunk_text_hash=self.chunk_text_hash,
            source_element_ids=self.source_element_ids,
            page_numbers=self.page_numbers,
            document_version_id=self.document_version_id,
            chunk_set_id=self.chunk_set_id,
            chunk_set_content_hash=self.chunk_set_content_hash,
            chunk_set_artifact_id=self.chunk_set_artifact_id,
            chunk_set_artifact_digest=self.chunk_set_artifact_digest,
            chunk_set_recorded_at=self.chunk_set_recorded_at,
            publication_id=self.publication_id,
            index_version_id=self.index_version_id,
            publication_recorded_at=self.publication_recorded_at,
        )
        if self.material_id != expected:
            raise ValueError("material_id does not match citation source material")
        return self


def citation_dependency_id(
    *,
    citation_id: str,
    assertion_id: str,
    source_material_id: str,
    run_id: str,
    retrieval_snapshot_hash: str,
    packet_id: str,
    cutoff_hash: str,
    locator: str,
    excerpt_hash: str,
    subject_ids: tuple[str, ...],
) -> str:
    body = {
        "assertion_id": assertion_id,
        "citation_id": citation_id,
        "cutoff_hash": cutoff_hash,
        "excerpt_hash": excerpt_hash,
        "locator": locator,
        "packet_id": packet_id,
        "retrieval_snapshot_hash": retrieval_snapshot_hash,
        "run_id": run_id,
        "source_material_id": source_material_id,
        "subject_ids": list(subject_ids),
    }
    return f"citation-dependency:{sha256(_canonical_json(body).encode('utf-8')).hexdigest()}"


class CitationDependency(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    dependency_id: str = Field(pattern=_DEPENDENCY_ID_PATTERN)
    citation_id: str = Field(pattern=_CITATION_ID_PATTERN)
    assertion_id: str = Field(pattern=_ASSERTION_ID_PATTERN)
    source_material: CitationSourceMaterial
    run_id: str = Field(pattern=_RUN_ID_PATTERN)
    retrieval_snapshot_hash: str = Field(pattern=_SNAPSHOT_ID_PATTERN)
    packet_id: str = Field(pattern=_PACKET_ID_PATTERN)
    cutoff_hash: str = Field(pattern=_SHA256_PATTERN)
    locator: str = Field(min_length=1, max_length=240)
    excerpt_hash: str = Field(pattern=_SHA256_PATTERN)
    subject_ids: tuple[str, ...] = Field(default=(), max_length=16)

    @model_validator(mode="after")
    def dependency_is_self_verifying(self) -> Self:
        if len(set(self.subject_ids)) != len(self.subject_ids):
            raise ValueError("subject_ids must be unique")
        if any(re.fullmatch(_SUBJECT_PATTERN, item) is None for item in self.subject_ids):
            raise ValueError("subject_ids contain an invalid identity")
        expected = citation_dependency_id(
            citation_id=self.citation_id,
            assertion_id=self.assertion_id,
            source_material_id=self.source_material.material_id,
            run_id=self.run_id,
            retrieval_snapshot_hash=self.retrieval_snapshot_hash,
            packet_id=self.packet_id,
            cutoff_hash=self.cutoff_hash,
            locator=self.locator,
            excerpt_hash=self.excerpt_hash,
            subject_ids=self.subject_ids,
        )
        if self.dependency_id != expected:
            raise ValueError("dependency_id does not match citation dependency")
        return self


def citation_dependency_validation_hash(
    *,
    report_id: str,
    run_id: str,
    report_content_hash: str,
    retrieval_snapshot_hash: str,
    dependencies: tuple[CitationDependency, ...],
    validator_version: str,
) -> str:
    body = {
        "dependency_ids": [item.dependency_id for item in dependencies],
        "report_content_hash": report_content_hash,
        "report_id": report_id,
        "run_id": run_id,
        "retrieval_snapshot_hash": retrieval_snapshot_hash,
        "validator_version": validator_version,
    }
    return sha256(_canonical_json(body).encode("utf-8")).hexdigest()


class CitationDependencyValidation(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    validation_id: str = Field(pattern=_VALIDATION_ID_PATTERN)
    report_id: str = Field(pattern=_REPORT_ID_PATTERN)
    run_id: str = Field(pattern=_RUN_ID_PATTERN)
    report_content_hash: str = Field(pattern=_SHA256_PATTERN)
    retrieval_snapshot_hash: str = Field(pattern=_SNAPSHOT_ID_PATTERN)
    dependencies: tuple[CitationDependency, ...] = Field(min_length=1, max_length=256)
    validator_version: str = Field(pattern=_VERSION_PATTERN)
    passed: Literal[True]
    validation_hash: str = Field(pattern=_SHA256_PATTERN)
    validated_at: datetime

    @field_validator("validated_at")
    @classmethod
    def validated_at_is_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError("validated_at must be timezone-aware UTC")
        return value

    @model_validator(mode="after")
    def validation_is_self_verifying(self) -> Self:
        if len({item.dependency_id for item in self.dependencies}) != len(self.dependencies):
            raise ValueError("citation dependencies must be unique")
        expected = citation_dependency_validation_hash(
            report_id=self.report_id,
            run_id=self.run_id,
            report_content_hash=self.report_content_hash,
            retrieval_snapshot_hash=self.retrieval_snapshot_hash,
            dependencies=self.dependencies,
            validator_version=self.validator_version,
        )
        if self.validation_hash != expected:
            raise ValueError("validation_hash does not match citation dependency validation")
        if self.validation_id != f"citation-dependency-validation:{expected}":
            raise ValueError("validation_id does not match validation hash")
        return self
