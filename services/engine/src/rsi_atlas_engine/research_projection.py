"""Typed read projections for the native Research Canvas."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import PurePath
from typing import Any, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from rsi_atlas_contracts import ArtifactCommandContext

_MAX_DOCUMENTS = 500
_MAX_CHUNK_SETS_PER_DOCUMENT = 64


class ActiveResearchEvidenceReader(Protocol):
    def list_active_research_evidence(
        self,
        *,
        context: ArtifactCommandContext,
    ) -> list[dict[str, Any]]: ...


class ResearchChunkSetOption(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    chunk_set_id: str = Field(min_length=1, max_length=128)
    strategy_id: str = Field(min_length=1, max_length=64)
    chunk_count: int = Field(ge=1, le=1_000_000)
    index_version_id: UUID
    publication_id: str = Field(min_length=1, max_length=128)
    activated_at: datetime
    is_current: bool = True


class ResearchEvidenceOption(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    document_version_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=200)
    source_filename: str | None = Field(default=None, max_length=255)
    published_at: datetime
    chunk_sets: tuple[ResearchChunkSetOption, ...] = Field(
        min_length=1,
        max_length=_MAX_CHUNK_SETS_PER_DOCUMENT,
    )


class ResearchContextProjection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    documents: tuple[ResearchEvidenceOption, ...] = Field(max_length=_MAX_DOCUMENTS)


class ResearchProjectionService:
    def __init__(self, processing: ActiveResearchEvidenceReader) -> None:
        self._processing = processing

    def list_context(
        self,
        *,
        context: ArtifactCommandContext,
    ) -> ResearchContextProjection:
        rows = self._processing.list_active_research_evidence(context=context)
        grouped: dict[str, list[Mapping[str, Any]]] = {}
        document_order: list[str] = []
        for row in rows:
            document_version_id = str(row["document_version_id"])
            if document_version_id not in grouped:
                if len(document_order) >= _MAX_DOCUMENTS:
                    break
                document_order.append(document_version_id)
                grouped[document_version_id] = []
            if len(grouped[document_version_id]) < _MAX_CHUNK_SETS_PER_DOCUMENT:
                grouped[document_version_id].append(row)

        documents = tuple(
            self._document_option(document_version_id, grouped[document_version_id])
            for document_version_id in document_order
        )
        return ResearchContextProjection(documents=documents)

    def assert_eligible(
        self,
        *,
        context: ArtifactCommandContext,
        document_version_id: str,
        chunk_set_id: str,
    ) -> ResearchChunkSetOption:
        projection = self.list_context(context=context)
        for document in projection.documents:
            if document.document_version_id != document_version_id:
                continue
            for chunk_set in document.chunk_sets:
                if chunk_set.chunk_set_id == chunk_set_id and chunk_set.is_current:
                    return chunk_set
        raise LookupError("research_evidence_not_eligible")

    @staticmethod
    def _document_option(
        document_version_id: str,
        rows: Sequence[Mapping[str, Any]],
    ) -> ResearchEvidenceOption:
        first = rows[0]
        source_filename_value = first.get("source_filename")
        source_filename = str(source_filename_value) if source_filename_value is not None else None
        title = _display_title(
            source_filename=source_filename,
            document_version_id=document_version_id,
        )
        return ResearchEvidenceOption(
            document_version_id=document_version_id,
            title=title,
            source_filename=source_filename,
            published_at=first["published_at"],
            chunk_sets=tuple(
                ResearchChunkSetOption(
                    chunk_set_id=row["chunk_set_id"],
                    strategy_id=row["strategy_id"],
                    chunk_count=row["chunk_count"],
                    index_version_id=row["index_version_id"],
                    publication_id=row["publication_id"],
                    activated_at=row["activated_at"],
                    is_current=row["index_status"] == "active",
                )
                for row in rows
            ),
        )


def _display_title(*, source_filename: str | None, document_version_id: str) -> str:
    if source_filename is not None:
        stem = PurePath(source_filename).stem.strip()
        if stem:
            return stem[:200]
    return f"Published document {document_version_id[-12:]}"


__all__ = [
    "ResearchChunkSetOption",
    "ResearchContextProjection",
    "ResearchEvidenceOption",
    "ResearchProjectionService",
]
