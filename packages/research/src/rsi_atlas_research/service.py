"""Application orchestration for retrieve → specialist → cited report."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from rsi_atlas_contracts import (
    CalculationManifest,
    CitationDependencyValidation,
    CitationSourceMaterial,
    EvidencePacket,
    ReportDraft,
    ReportLineageValidation,
    ReportNumberBinding,
    ReportNumericalValidation,
    ResearchQuery,
    RetrievalAbstention,
    RetrievalExecutionSnapshot,
    ReviewAction,
    ReviewDecision,
    SpecialistFinding,
    SpecialistTask,
    SpecialistType,
    specialist_task_id,
)
from rsi_atlas_retrieval import HybridRetrievalService

from rsi_atlas_research.assertions import AssertionBuilder
from rsi_atlas_research.citation_dependencies import (
    CitationDependencyValidator,
    CitationSourceResolver,
)
from rsi_atlas_research.citations import CitationBinder
from rsi_atlas_research.document_specialist import DocumentEvidenceSpecialist
from rsi_atlas_research.numerical_reports import (
    ReportNumericalValidator,
    bind_cited_source_numbers,
)
from rsi_atlas_research.planner import validate_retrieval_plan
from rsi_atlas_research.report_lineage import (
    ReportLineageValidator,
    bind_exact_assertion_sentences,
)
from rsi_atlas_research.reports import ReportGate, ReportGateError
from rsi_atlas_research.specialists import ExtractiveSpecialist


class ResearchStore(Protocol):
    def save_run(self, *, context: object, snapshot: RetrievalExecutionSnapshot) -> None: ...

    def get_run(self, *, context: object, run_id: str) -> dict[str, object] | None: ...

    def replay_snapshot(
        self,
        *,
        context: object,
        run_id: str,
    ) -> RetrievalExecutionSnapshot | None: ...

    def save_report(self, *, context: object, report: ReportDraft) -> None: ...

    def get_report(self, *, context: object, report_id: str) -> dict[str, object] | None: ...

    def save_review(self, *, context: object, decision: ReviewDecision) -> ReviewDecision: ...

    def save_numerical_validation(
        self,
        *,
        context: object,
        validation: ReportNumericalValidation,
        calculations: tuple[CalculationManifest, ...],
    ) -> None: ...

    def get_numerical_validation(
        self,
        *,
        context: object,
        report_id: str,
    ) -> tuple[ReportNumericalValidation, tuple[CalculationManifest, ...]] | None: ...

    def save_lineage_validation(
        self,
        *,
        context: object,
        validation: ReportLineageValidation,
    ) -> None: ...

    def get_lineage_validation(
        self,
        *,
        context: object,
        report_id: str,
    ) -> ReportLineageValidation | None: ...

    def save_citation_validation(
        self,
        *,
        context: object,
        validation: CitationDependencyValidation,
    ) -> None: ...

    def get_citation_validation(
        self,
        *,
        context: object,
        report_id: str,
    ) -> CitationDependencyValidation | None: ...


class ResearchOrchestrator:
    """Development research pipeline over hybrid retrieval."""

    def __init__(
        self,
        *,
        retrieval: HybridRetrievalService,
        store: ResearchStore | None = None,
        numerical_validator: ReportNumericalValidator | None = None,
        citation_validator: CitationDependencyValidator | None = None,
        citation_source_resolver: CitationSourceResolver | None = None,
        lineage_validator: ReportLineageValidator | None = None,
    ) -> None:
        self._retrieval = retrieval
        self._store = store
        self._numerical_validator = numerical_validator
        self._citation_validator = citation_validator
        self._citation_source_resolver = citation_source_resolver
        self._lineage_validator = lineage_validator
        self._specialist = DocumentEvidenceSpecialist()
        self._specialists: dict[SpecialistType, ExtractiveSpecialist] = {
            kind: ExtractiveSpecialist(kind)
            for kind in (
                SpecialistType.TOKENOMICS,
                SpecialistType.MARKET,
                SpecialistType.ON_CHAIN,
                SpecialistType.GOVERNANCE,
                SpecialistType.TREASURY,
                SpecialistType.SECURITY,
                SpecialistType.CONTRADICTION,
            )
        }
        self._assertions = AssertionBuilder()
        self._citations = CitationBinder()
        self._reports = ReportGate()

    def retrieve(
        self,
        *,
        query: ResearchQuery,
        now: datetime | None = None,
        persist: bool = True,
    ) -> EvidencePacket | RetrievalAbstention:
        plan = validate_retrieval_plan(self._retrieval.build_default_plan(query=query))
        snapshot = self._retrieval.retrieve_snapshot(query=query, plan=plan, now=now)
        if persist and self._store is not None:
            self._store.save_run(context=query.context, snapshot=snapshot)
        return snapshot.result

    def run_document_specialist(
        self,
        *,
        query: ResearchQuery,
        packet: EvidencePacket,
        subquestion: str | None = None,
        now: datetime | None = None,
    ) -> SpecialistFinding:
        return self.run_specialist(
            query=query,
            packet=packet,
            specialist_type=SpecialistType.DOCUMENT_EVIDENCE,
            subquestion=subquestion,
            now=now,
        )

    def run_specialist(
        self,
        *,
        query: ResearchQuery,
        packet: EvidencePacket,
        specialist_type: SpecialistType,
        subquestion: str | None = None,
        now: datetime | None = None,
    ) -> SpecialistFinding:
        question = subquestion or query.text
        task = SpecialistTask(
            task_id=specialist_task_id(
                run_id=packet.run_id,
                specialist_type=specialist_type,
                subquestion=question,
            ),
            specialist_type=specialist_type,
            run_id=packet.run_id,
            packet_id=packet.packet_id,
            subquestion=question,
            permitted_subjects=query.subject_ids,
            context_budget_tokens=min(query.context_budget_tokens, 4_096),
            repair_limit=1,
        )
        if specialist_type is SpecialistType.DOCUMENT_EVIDENCE:
            return self._specialist.run(task=task, packet=packet, now=now)
        runner = self._specialists.get(specialist_type)
        if runner is None:
            raise ValueError(f"specialist {specialist_type.value} is not enabled")
        return runner.run(task=task, packet=packet, now=now)

    def run_specialists(
        self,
        *,
        query: ResearchQuery,
        packet: EvidencePacket,
        specialist_types: tuple[SpecialistType, ...] | None = None,
        now: datetime | None = None,
    ) -> tuple[SpecialistFinding, ...]:
        """Run multiple extractive specialists sequentially (no LangGraph)."""
        kinds = specialist_types or (
            SpecialistType.DOCUMENT_EVIDENCE,
            SpecialistType.TOKENOMICS,
            SpecialistType.ON_CHAIN,
            SpecialistType.MARKET,
        )
        return tuple(
            self.run_specialist(
                query=query,
                packet=packet,
                specialist_type=kind,
                now=now,
            )
            for kind in kinds
        )

    def draft_report(
        self,
        *,
        query: ResearchQuery,
        packet: EvidencePacket,
        finding: SpecialistFinding,
        title: str,
        now: datetime | None = None,
        persist: bool = True,
    ) -> ReportDraft:
        assertion = self._assertions.from_finding(
            run_id=packet.run_id,
            finding=finding,
            subject_ids=query.subject_ids,
        )
        if assertion is None:
            raise ValueError("cannot draft report without a supported assertion")
        citations = self._citations.bind_assertion(assertion=assertion, packet=packet)
        report = self._reports.draft(
            context=query.context,
            run_id=packet.run_id,
            title=title,
            assertions=(assertion,),
            citations=citations,
            prose=finding.answer,
            now=now or datetime.now(UTC),
        )
        if persist and self._store is not None:
            self._store.save_report(context=query.context, report=report)
        return report

    def review_report(
        self,
        *,
        query: ResearchQuery,
        report: ReportDraft,
        action: ReviewAction,
        rationale: str,
        decision_id: UUID | None = None,
        now: datetime | None = None,
    ) -> ReviewDecision:
        if (
            report.context.tenant_id != query.context.tenant_id
            or report.context.workspace_id != query.context.workspace_id
        ):
            raise ReportGateError("report context does not match review context")
        if self._store is None:
            raise ReportGateError("report review requires durable storage")
        if action in {
            ReviewAction.EDIT,
            ReviewAction.REQUEST_MORE_EVIDENCE,
            ReviewAction.REJECT,
            ReviewAction.MARK_UNRESOLVED,
        }:
            decision = self._reports.review(
                context=query.context,
                report=report,
                action=action,
                rationale=rationale,
                decision_id=decision_id,
                now=now,
            )
            return self._store.save_review(context=query.context, decision=decision)
        if (
            self._numerical_validator is None
            or self._citation_validator is None
            or self._citation_source_resolver is None
            or self._lineage_validator is None
        ):
            raise ReportGateError("report review requires durable validation")
        stored = self._store.get_numerical_validation(
            context=query.context,
            report_id=report.report_id,
        )
        if stored is None:
            raise ReportGateError("report review requires durable numerical validation")
        validation, calculations = stored
        self._numerical_validator.revalidate(
            report=report,
            validation=validation,
            calculations=calculations,
        )
        citation_validation = self._store.get_citation_validation(
            context=query.context,
            report_id=report.report_id,
        )
        if citation_validation is None:
            raise ReportGateError("report review requires durable citation validation")
        snapshot = self._store.replay_snapshot(
            context=query.context,
            run_id=report.run_id,
        )
        if snapshot is None:
            raise ReportGateError("report review requires frozen retrieval snapshot")
        sources = self._resolve_citation_sources(report=report, snapshot=snapshot)
        self._citation_validator.revalidate(
            report=report,
            snapshot=snapshot,
            validation=citation_validation,
            sources=sources,
        )
        lineage = self._store.get_lineage_validation(
            context=query.context,
            report_id=report.report_id,
        )
        if lineage is None:
            raise ReportGateError("report review requires durable report lineage validation")
        self._lineage_validator.revalidate(
            report=report,
            numerical=validation,
            validation=lineage,
        )
        decision = self._reports.review(
            context=query.context,
            report=report,
            action=action,
            rationale=rationale,
            decision_id=decision_id,
            now=now,
        )
        return self._store.save_review(context=query.context, decision=decision)

    def validate_report_numbers(
        self,
        *,
        report: ReportDraft,
        bindings: tuple[ReportNumberBinding, ...] | None = None,
        calculations: tuple[CalculationManifest, ...] = (),
        now: datetime | None = None,
    ) -> ReportNumericalValidation:
        if self._numerical_validator is None:
            raise RuntimeError("report numerical validator is unavailable")
        resolved_bindings = bind_cited_source_numbers(report) if bindings is None else bindings
        validation = self._numerical_validator.validate(
            report=report,
            bindings=resolved_bindings,
            calculations=calculations,
            validated_at=now or datetime.now(UTC),
        )
        if self._store is not None:
            self._store.save_numerical_validation(
                context=report.context,
                validation=validation,
                calculations=calculations,
            )
        return validation

    def validate_report_citations(
        self,
        *,
        report: ReportDraft,
        now: datetime | None = None,
    ) -> CitationDependencyValidation:
        if (
            self._store is None
            or self._citation_validator is None
            or self._citation_source_resolver is None
        ):
            raise RuntimeError("report citation validator is unavailable")
        snapshot = self._store.replay_snapshot(
            context=report.context,
            run_id=report.run_id,
        )
        if snapshot is None:
            raise RuntimeError("report retrieval snapshot is unavailable")
        sources = self._resolve_citation_sources(report=report, snapshot=snapshot)
        validation = self._citation_validator.validate(
            report=report,
            snapshot=snapshot,
            sources=sources,
            validated_at=now or datetime.now(UTC),
        )
        self._store.save_citation_validation(
            context=report.context,
            validation=validation,
        )
        return validation

    def validate_report_lineage(
        self,
        *,
        report: ReportDraft,
        numerical: ReportNumericalValidation,
        now: datetime | None = None,
    ) -> ReportLineageValidation:
        if self._lineage_validator is None:
            raise RuntimeError("report lineage validator is unavailable")
        validation = self._lineage_validator.validate(
            report=report,
            numerical=numerical,
            bindings=bind_exact_assertion_sentences(report=report, numerical=numerical),
            validated_at=now or datetime.now(UTC),
        )
        if self._store is not None:
            self._store.save_lineage_validation(
                context=report.context,
                validation=validation,
            )
        return validation

    def _resolve_citation_sources(
        self,
        *,
        report: ReportDraft,
        snapshot: RetrievalExecutionSnapshot,
    ) -> tuple[CitationSourceMaterial, ...]:
        if self._citation_source_resolver is None:
            raise RuntimeError("citation source resolver is unavailable")
        if not isinstance(snapshot.result, EvidencePacket):
            raise RuntimeError("citation validation requires an evidence packet")
        cited_chunks = {item.chunk_id for item in report.citations}
        item_by_chunk = {item.chunk_id: item for item in snapshot.result.items}
        sources: list[CitationSourceMaterial] = []
        for chunk_id in sorted(cited_chunks):
            item = item_by_chunk.get(chunk_id)
            if item is None:
                raise RuntimeError("citation chunk is absent from frozen snapshot")
            sources.append(
                self._citation_source_resolver.resolve(
                    context=report.context,
                    item=item,
                )
            )
        return tuple(sources)
