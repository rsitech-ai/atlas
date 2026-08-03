"""Typed read projections for the native Research Canvas."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from json import dumps
from pathlib import PurePath
from typing import Any, Literal, Protocol, Self, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from rsi_atlas_contracts import (
    ArtifactCommandContext,
    ComponentRank,
    EvidencePacket,
    ReportDraft,
    ReportRepairAssessment,
    ReportRepairRetrievalExpansion,
    ReportRepairRevalidation,
    ReportRepairTask,
    ResearchQuery,
    RetrievalAbstention,
    ReviewDecision,
    SpecialistFinding,
)
from rsi_atlas_research import WorkflowCheckpoint

_MAX_DOCUMENTS = 500
_MAX_CHUNK_SETS_PER_DOCUMENT = 64
_ModelT = TypeVar("_ModelT", bound=BaseModel)


class ActiveResearchEvidenceReader(Protocol):
    def list_active_research_evidence(
        self,
        *,
        context: ArtifactCommandContext,
    ) -> list[dict[str, Any]]: ...

    def get_chunk_set_manifest(
        self,
        *,
        context: ArtifactCommandContext,
        chunk_set_id: str,
    ) -> dict[str, Any] | None: ...


class WorkflowAttemptReader(Protocol):
    def get_attempt(
        self,
        *,
        context: ArtifactCommandContext,
        workflow_id: UUID,
    ) -> dict[str, Any] | None: ...


class ResearchRecordReader(Protocol):
    def get_run(
        self,
        *,
        context: ArtifactCommandContext,
        run_id: str,
    ) -> dict[str, Any] | None: ...

    def list_reviews(
        self,
        *,
        context: ArtifactCommandContext,
        report_id: str,
    ) -> list[dict[str, Any]]: ...


class ResearchRepairReader(Protocol):
    def list_report_versions(
        self,
        *,
        context: ArtifactCommandContext,
        run_id: str,
    ) -> tuple[ReportDraft, ...]: ...

    def list_repair_tasks_for_run(
        self,
        *,
        context: ArtifactCommandContext,
        run_id: str,
    ) -> tuple[ReportRepairTask, ...]: ...

    def get_repair_assessment_for_task(
        self,
        *,
        context: ArtifactCommandContext,
        task_id: str,
    ) -> ReportRepairAssessment | None: ...

    def get_repair_revalidation_for_task(
        self,
        *,
        context: ArtifactCommandContext,
        task_id: str,
    ) -> ReportRepairRevalidation | None: ...

    def list_repair_retrieval_expansions_for_task(
        self,
        *,
        context: ArtifactCommandContext,
        task_id: str,
    ) -> tuple[ReportRepairRetrievalExpansion, ...]: ...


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


class WorkflowIssue(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: Literal[
        "citation_packet_item_missing",
        "citation_excerpt_hash_mismatch",
        "citation_chunk_missing",
    ]
    detail: str = Field(min_length=1, max_length=240)
    citation_id: str | None = Field(default=None, max_length=128)


class ResolvedCitationTarget(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    citation_id: str = Field(min_length=1, max_length=128)
    assertion_id: str = Field(min_length=1, max_length=128)
    chunk_id: str = Field(min_length=1, max_length=128)
    document_version_id: str = Field(min_length=1, max_length=128)
    chunk_set_id: str = Field(min_length=1, max_length=128)
    publication_id: str = Field(min_length=1, max_length=128)
    locator: str = Field(min_length=1, max_length=240)
    excerpt_hash: str = Field(min_length=64, max_length=64)
    text_preview: str = Field(min_length=1, max_length=500)
    page_numbers: tuple[int, ...] = Field(default=(), max_length=2_000)
    component_ranks: tuple[ComponentRank, ...] = Field(min_length=1, max_length=8)


class ReportRepairCycleProjection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    task: ReportRepairTask
    assessment: ReportRepairAssessment | None = None
    revalidation: ReportRepairRevalidation | None = None
    retrieval_expansions: tuple[ReportRepairRetrievalExpansion, ...] = Field(
        default=(),
        max_length=4,
    )

    @model_validator(mode="after")
    def cycle_is_consistent(self) -> Self:
        if self.assessment is not None and self.assessment.task_id != self.task.task_id:
            raise ValueError("repair cycle assessment does not match task")
        if self.revalidation is not None and (
            self.assessment is None
            or self.revalidation.task_id != self.task.task_id
            or self.revalidation.assessment_id != self.assessment.assessment_id
        ):
            raise ValueError("repair cycle revalidation does not match assessment")
        if any(item.task_id != self.task.task_id for item in self.retrieval_expansions):
            raise ValueError("repair cycle retrieval expansion does not match task")
        return self


class ResearchWorkflowDetail(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    checkpoint: WorkflowCheckpoint
    title: str = Field(min_length=1, max_length=256)
    query: ResearchQuery | None = None
    packet: EvidencePacket | None = None
    abstention: RetrievalAbstention | None = None
    finding: SpecialistFinding | None = None
    report: ReportDraft | None = None
    report_versions: tuple[ReportDraft, ...] = Field(default=(), max_length=10_000)
    repair_cycles: tuple[ReportRepairCycleProjection, ...] = Field(default=(), max_length=128)
    citations: tuple[ResolvedCitationTarget, ...] = Field(default=(), max_length=256)
    issues: tuple[WorkflowIssue, ...] = Field(default=(), max_length=768)
    review: ReviewDecision | None = None


class ResearchProjectionService:
    def __init__(
        self,
        processing: ActiveResearchEvidenceReader,
        *,
        workflow_repository: WorkflowAttemptReader | None = None,
        research_repository: ResearchRecordReader | None = None,
        repair_repository: ResearchRepairReader | None = None,
    ) -> None:
        self._processing = processing
        self._workflow_repository = workflow_repository
        self._research_repository = research_repository
        self._repair_repository = repair_repository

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

    def workflow_detail(
        self,
        *,
        context: ArtifactCommandContext,
        workflow_id: UUID,
    ) -> ResearchWorkflowDetail | None:
        if self._workflow_repository is None or self._research_repository is None:
            raise RuntimeError("research workflow projection is unavailable")
        row = self._workflow_repository.get_attempt(
            context=context,
            workflow_id=workflow_id,
        )
        if row is None:
            return None

        checkpoint = _model_from_payload(WorkflowCheckpoint, row["checkpoint"])
        query = _optional_model(ResearchQuery, row.get("query_payload"))
        finding = _optional_model(SpecialistFinding, row.get("finding_payload"))
        report = _optional_model(ReportDraft, row.get("report_payload"))
        packet, abstention = self._research_result(
            context=context,
            checkpoint=checkpoint,
            fallback_payload=row.get("packet_payload"),
        )
        citations, issues = self._resolve_citations(
            context=context,
            packet=packet,
            report=report,
        )
        review = self._review(
            context=context,
            report=report,
        )
        report_versions, repair_cycles = self._repair_history(
            context=context,
            checkpoint=checkpoint,
            report=report,
        )
        title_value = str(row.get("title") or "").strip()
        title = title_value or (report.title if report is not None else "Research draft")
        return ResearchWorkflowDetail(
            checkpoint=checkpoint,
            title=title,
            query=query,
            packet=packet,
            abstention=abstention,
            finding=finding,
            report=report,
            report_versions=report_versions,
            repair_cycles=repair_cycles,
            citations=citations,
            issues=issues,
            review=review,
        )

    def _repair_history(
        self,
        *,
        context: ArtifactCommandContext,
        checkpoint: WorkflowCheckpoint,
        report: ReportDraft | None,
    ) -> tuple[tuple[ReportDraft, ...], tuple[ReportRepairCycleProjection, ...]]:
        if self._repair_repository is None or checkpoint.run_id is None:
            return ((report,) if report is not None else ()), ()
        versions = self._repair_repository.list_report_versions(
            context=context,
            run_id=checkpoint.run_id,
        )
        if report is not None and report.report_id not in {item.report_id for item in versions}:
            raise ValueError("workflow report is missing from report version history")
        if tuple(item.version for item in versions) != tuple(
            sorted(item.version for item in versions)
        ):
            raise ValueError("report version history is invalid")
        tasks = self._repair_repository.list_repair_tasks_for_run(
            context=context,
            run_id=checkpoint.run_id,
        )
        cycles = tuple(
            ReportRepairCycleProjection(
                task=task,
                assessment=self._repair_repository.get_repair_assessment_for_task(
                    context=context,
                    task_id=task.task_id,
                ),
                revalidation=self._repair_repository.get_repair_revalidation_for_task(
                    context=context,
                    task_id=task.task_id,
                ),
                retrieval_expansions=(
                    self._repair_repository.list_repair_retrieval_expansions_for_task(
                        context=context,
                        task_id=task.task_id,
                    )
                ),
            )
            for task in tasks
        )
        return versions, cycles

    def _research_result(
        self,
        *,
        context: ArtifactCommandContext,
        checkpoint: WorkflowCheckpoint,
        fallback_payload: object,
    ) -> tuple[EvidencePacket | None, RetrievalAbstention | None]:
        payload: object = None
        if checkpoint.run_id is not None:
            assert self._research_repository is not None
            payload = self._research_repository.get_run(
                context=context,
                run_id=checkpoint.run_id,
            )
        if payload is None and fallback_payload is not None:
            payload = fallback_payload
        if payload is None:
            return None, None
        if not isinstance(payload, Mapping):
            raise ValueError("research run payload must be an object")
        outcome = payload.get("outcome")
        if outcome == "packet":
            return _model_from_payload(EvidencePacket, payload), None
        if outcome == "abstain":
            return None, _model_from_payload(RetrievalAbstention, payload)
        raise ValueError("research run outcome is invalid")

    def _resolve_citations(
        self,
        *,
        context: ArtifactCommandContext,
        packet: EvidencePacket | None,
        report: ReportDraft | None,
    ) -> tuple[tuple[ResolvedCitationTarget, ...], tuple[WorkflowIssue, ...]]:
        if report is None:
            return (), ()
        packet_items = {item.chunk_id: item for item in packet.items} if packet is not None else {}
        manifests: dict[str, dict[str, Any] | None] = {}
        resolved: list[ResolvedCitationTarget] = []
        issues: list[WorkflowIssue] = []
        for citation in report.citations[:256]:
            item = packet_items.get(citation.chunk_id)
            if item is None:
                issues.append(
                    WorkflowIssue(
                        code="citation_packet_item_missing",
                        detail="The citation does not resolve to the persisted evidence packet.",
                        citation_id=citation.citation_id,
                    )
                )
                continue
            if item.excerpt_hash != citation.excerpt_hash:
                issues.append(
                    WorkflowIssue(
                        code="citation_excerpt_hash_mismatch",
                        detail="The citation excerpt hash differs from the evidence packet.",
                        citation_id=citation.citation_id,
                    )
                )
            if item.chunk_set_id not in manifests:
                manifests[item.chunk_set_id] = self._processing.get_chunk_set_manifest(
                    context=context,
                    chunk_set_id=item.chunk_set_id,
                )
            page_numbers = _chunk_pages(
                manifests[item.chunk_set_id],
                chunk_id=item.chunk_id,
            )
            if page_numbers is None:
                issues.append(
                    WorkflowIssue(
                        code="citation_chunk_missing",
                        detail="The cited chunk is missing from its persisted chunk set.",
                        citation_id=citation.citation_id,
                    )
                )
                page_numbers = ()
            resolved.append(
                ResolvedCitationTarget(
                    citation_id=citation.citation_id,
                    assertion_id=citation.assertion_id,
                    chunk_id=item.chunk_id,
                    document_version_id=item.document_version_id,
                    chunk_set_id=item.chunk_set_id,
                    publication_id=item.publication_id,
                    locator=citation.locator,
                    excerpt_hash=citation.excerpt_hash,
                    text_preview=item.text_preview,
                    page_numbers=page_numbers,
                    component_ranks=item.component_ranks,
                )
            )
        return tuple(resolved), tuple(issues)

    def _review(
        self,
        *,
        context: ArtifactCommandContext,
        report: ReportDraft | None,
    ) -> ReviewDecision | None:
        if report is None:
            return None
        assert self._research_repository is not None
        rows = self._research_repository.list_reviews(
            context=context,
            report_id=report.report_id,
        )
        if not rows:
            return None
        payload = rows[0].get("payload")
        if not isinstance(payload, Mapping):
            raise ValueError("review payload must be an object")
        return _model_from_payload(ReviewDecision, payload)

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


def _optional_model(model: type[_ModelT], payload: object) -> _ModelT | None:
    if payload is None:
        return None
    return _model_from_payload(model, payload)


def _model_from_payload(model: type[_ModelT], payload: object) -> _ModelT:
    if not isinstance(payload, Mapping):
        raise ValueError("workflow payload must be an object")
    return model.model_validate_json(dumps(payload))


def _chunk_pages(
    manifest: dict[str, Any] | None,
    *,
    chunk_id: str,
) -> tuple[int, ...] | None:
    if manifest is None:
        return None
    chunk_set = manifest.get("chunk_set")
    if not isinstance(chunk_set, Mapping):
        return None
    chunks = chunk_set.get("chunks")
    if not isinstance(chunks, Sequence) or isinstance(chunks, (str, bytes)):
        return None
    for chunk in chunks:
        if not isinstance(chunk, Mapping) or chunk.get("chunk_id") != chunk_id:
            continue
        raw_pages = chunk.get("page_numbers")
        if not isinstance(raw_pages, Sequence) or isinstance(raw_pages, (str, bytes)):
            return None
        return tuple(int(page) for page in raw_pages)
    return None


__all__ = [
    "ReportRepairCycleProjection",
    "ResearchChunkSetOption",
    "ResearchContextProjection",
    "ResearchEvidenceOption",
    "ResearchProjectionService",
    "ResearchWorkflowDetail",
    "ResolvedCitationTarget",
    "WorkflowIssue",
]
