"""Deterministic citation source and cutoff replay tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID

import pytest
from rsi_atlas_contracts import (
    ArtifactCommandContext,
    CitationBinding,
    CitationRole,
    CitationSourceMaterial,
    ComponentRank,
    CoverageCell,
    CoverageStatus,
    DataCutoffManifest,
    EvidencePacket,
    FusedEvidenceItem,
    QueryFamily,
    ReportDraft,
    ReportPublicationOutcome,
    ReportSection,
    ResearchAssertion,
    ResearchQuery,
    RetrievalDataPlane,
    RetrievalExecutionSnapshot,
    RetrievalOutcome,
    RetrievalPlan,
    RetrievalReplayRecord,
    RetrievalStep,
    citation_binding_id,
    citation_source_material_id,
    data_cutoff_manifest_hash,
    evidence_packet_id,
    report_draft_id,
    research_assertion_id,
    research_query_hash,
    retrieval_plan_hash,
    retrieval_run_id,
    retrieval_snapshot_hash,
)
from rsi_atlas_research import (
    CitationDependencyValidator,
    CitationDependencyValidatorError,
)

NOW = datetime(2026, 8, 3, 12, 0, tzinfo=UTC)
CONTEXT = ArtifactCommandContext(
    tenant_id=UUID("00000000-0000-4000-8000-000000000001"),
    workspace_id=UUID("00000000-0000-4000-8000-000000000002"),
    actor_id=UUID("00000000-0000-4000-8000-000000000003"),
    trace_id=UUID("00000000-0000-4000-8000-000000000004"),
)
QUERY_ID = UUID("00000000-0000-4000-8000-000000000005")
INDEX_VERSION_ID = UUID("00000000-0000-4000-8000-000000000006")
DOCUMENT_VERSION_ID = "canonical:" + ("1" * 64)
CHUNK_SET_ID = "chunkset:" + ("2" * 64)
CHUNK_ID = "chunk:" + ("3" * 64)
PUBLICATION_ID = "publication:" + ("4" * 64)
FINDING_ID = "finding:" + ("5" * 64)
STATEMENT = "Token unlocks begin in 2027."
TEXT_HASH = sha256(STATEMENT.encode("utf-8")).hexdigest()
CHUNK_SET_CONTENT_HASH = "6" * 64


def _snapshot() -> RetrievalExecutionSnapshot:
    query = ResearchQuery(
        context=CONTEXT,
        query_id=QUERY_ID,
        text="When do token unlocks begin?",
        subject_ids=("evm:protocol:atlas",),
        document_version_ids=(DOCUMENT_VERSION_ID,),
        chunk_set_ids=(CHUNK_SET_ID,),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    step = RetrievalStep(
        step_id="lexical_primary",
        data_plane=RetrievalDataPlane.LEXICAL,
        retriever="pg_fts_v1",
        query_text=query.text,
        top_k=40,
        expected_evidence="source passage",
    )
    plan = RetrievalPlan(
        plan_id=UUID("00000000-0000-4000-8000-000000000007"),
        query_id=query.query_id,
        query_family=query.query_family,
        steps=(step,),
        plan_hash=retrieval_plan_hash(
            query_id=query.query_id,
            query_family=query.query_family,
            steps=(step,),
        ),
    )
    cutoff_hash = data_cutoff_manifest_hash(
        effective_as_of=NOW,
        document_cutoff=NOW,
        publication_ids=(PUBLICATION_ID,),
        index_version_ids=(INDEX_VERSION_ID,),
        staleness_findings=(),
    )
    cutoff = DataCutoffManifest(
        effective_as_of=NOW,
        document_cutoff=NOW,
        publication_ids=(PUBLICATION_ID,),
        index_version_ids=(INDEX_VERSION_ID,),
        staleness_findings=(),
        manifest_hash=cutoff_hash,
    )
    run_id = retrieval_run_id(
        query_id=query.query_id,
        plan_hash=plan.plan_hash,
        cutoff_hash=cutoff_hash,
    )
    item = FusedEvidenceItem(
        chunk_id=CHUNK_ID,
        document_version_id=DOCUMENT_VERSION_ID,
        chunk_set_id=CHUNK_SET_ID,
        publication_id=PUBLICATION_ID,
        index_version_id=INDEX_VERSION_ID,
        fusion_score=0.5,
        fusion_rank=1,
        reliability_score=0.9,
        component_ranks=(
            ComponentRank(
                data_plane=RetrievalDataPlane.LEXICAL,
                rank=1,
                raw_score=1.0,
            ),
        ),
        excerpt_hash=TEXT_HASH,
        text_preview=STATEMENT,
    )
    packet = EvidencePacket(
        packet_id=evidence_packet_id(
            run_id=run_id,
            plan_hash=plan.plan_hash,
            cutoff_hash=cutoff_hash,
            items=(item,),
        ),
        run_id=run_id,
        query_id=query.query_id,
        plan_hash=plan.plan_hash,
        cutoff=cutoff,
        items=(item,),
        coverage=(
            CoverageCell(
                requirement_id="primary_document_evidence",
                status=CoverageStatus.SATISFIED,
                detail="resolved",
            ),
        ),
        recorded_at=NOW,
    )
    replay = RetrievalReplayRecord(
        run_id=run_id,
        query_hash=research_query_hash(query),
        plan_hash=plan.plan_hash,
        cutoff_hash=cutoff_hash,
        fusion_configuration_hash="7" * 64,
        rerank_configuration_hash="8" * 64,
        context_policy_hash="9" * 64,
        component_versions=("fusion:test_v1",),
        packet_id=packet.packet_id,
        outcome=RetrievalOutcome.PACKET,
        code_version="test-v1",
    )
    snapshot_hash = retrieval_snapshot_hash(
        query=query,
        plan=plan,
        replay=replay,
        candidate_batches=(),
        unavailable_planes=(),
        result=packet,
    )
    return RetrievalExecutionSnapshot(
        query=query,
        plan=plan,
        replay=replay,
        candidate_batches=(),
        unavailable_planes=(),
        result=packet,
        snapshot_hash=snapshot_hash,
    )


def _report(*, locator: str | None = None, subject_ids: tuple[str, ...] = ()) -> ReportDraft:
    snapshot = _snapshot()
    assertion_id = research_assertion_id(
        run_id=snapshot.result.run_id,
        finding_id=FINDING_ID,
        statement=STATEMENT,
        supporting_chunk_ids=(CHUNK_ID,),
    )
    assertion = ResearchAssertion(
        assertion_id=assertion_id,
        run_id=snapshot.result.run_id,
        finding_id=FINDING_ID,
        statement=STATEMENT,
        subject_ids=subject_ids or snapshot.query.subject_ids,
        supporting_chunk_ids=(CHUNK_ID,),
        confidence=0.9,
    )
    citation = CitationBinding(
        citation_id=citation_binding_id(
            assertion_id=assertion_id,
            chunk_id=CHUNK_ID,
            role=CitationRole.DIRECT_SUPPORT,
            excerpt_hash=TEXT_HASH,
        ),
        assertion_id=assertion_id,
        chunk_id=CHUNK_ID,
        role=CitationRole.DIRECT_SUPPORT,
        excerpt_hash=TEXT_HASH,
        locator=locator or f"chunk:{CHUNK_ID}:fusion_rank:1",
    )
    return ReportDraft(
        report_id=report_draft_id(
            run_id=snapshot.result.run_id,
            title="Unlock report",
            version=1,
            assertions=(assertion,),
            citations=(citation,),
        ),
        run_id=snapshot.result.run_id,
        context=CONTEXT,
        title="Unlock report",
        sections=(
            ReportSection(
                section_id="findings",
                title="Findings",
                prose=STATEMENT,
                assertion_ids=(assertion_id,),
            ),
        ),
        assertions=(assertion,),
        citations=(citation,),
        outcome=ReportPublicationOutcome.AWAIT_ANALYST_REVIEW,
        version=1,
        recorded_at=NOW,
    )


def _source_material(
    *,
    chunk_text_hash: str = TEXT_HASH,
    publication_recorded_at: datetime = NOW - timedelta(minutes=1),
) -> CitationSourceMaterial:
    artifact_id = f"sha256:{CHUNK_SET_CONTENT_HASH}"
    source_element_ids = ("element:" + ("a" * 64),)
    page_numbers = (1,)
    chunk_set_recorded_at = NOW - timedelta(minutes=2)
    material_id = citation_source_material_id(
        chunk_id=CHUNK_ID,
        chunk_text_hash=chunk_text_hash,
        source_element_ids=source_element_ids,
        page_numbers=page_numbers,
        document_version_id=DOCUMENT_VERSION_ID,
        chunk_set_id=CHUNK_SET_ID,
        chunk_set_content_hash=CHUNK_SET_CONTENT_HASH,
        chunk_set_artifact_id=artifact_id,
        chunk_set_artifact_digest=CHUNK_SET_CONTENT_HASH,
        chunk_set_recorded_at=chunk_set_recorded_at,
        publication_id=PUBLICATION_ID,
        index_version_id=INDEX_VERSION_ID,
        publication_recorded_at=publication_recorded_at,
    )
    return CitationSourceMaterial(
        material_id=material_id,
        chunk_id=CHUNK_ID,
        chunk_text_hash=chunk_text_hash,
        source_element_ids=source_element_ids,
        page_numbers=page_numbers,
        document_version_id=DOCUMENT_VERSION_ID,
        chunk_set_id=CHUNK_SET_ID,
        chunk_set_content_hash=CHUNK_SET_CONTENT_HASH,
        chunk_set_artifact_id=artifact_id,
        chunk_set_artifact_digest=CHUNK_SET_CONTENT_HASH,
        chunk_set_recorded_at=chunk_set_recorded_at,
        publication_id=PUBLICATION_ID,
        index_version_id=INDEX_VERSION_ID,
        publication_recorded_at=publication_recorded_at,
    )


def test_citation_replays_exact_source_locator_scope_and_cutoff() -> None:
    snapshot = _snapshot()
    report = _report()

    validation = CitationDependencyValidator().validate(
        report=report,
        snapshot=snapshot,
        sources=(_source_material(),),
        validated_at=NOW,
    )

    assert validation.report_id == report.report_id
    assert validation.retrieval_snapshot_hash == snapshot.snapshot_hash
    assert validation.dependencies[0].citation_id == report.citations[0].citation_id
    assert validation.dependencies[0].source_material.page_numbers == (1,)
    assert (
        CitationDependencyValidator().revalidate(
            report=report,
            snapshot=snapshot,
            validation=validation,
        )
        == validation
    )


def test_citation_rejects_chunk_body_hash_mismatch() -> None:
    with pytest.raises(CitationDependencyValidatorError, match="excerpt hash"):
        CitationDependencyValidator().validate(
            report=_report(),
            snapshot=_snapshot(),
            sources=(_source_material(chunk_text_hash="b" * 64),),
            validated_at=NOW,
        )


def test_citation_rejects_future_publication() -> None:
    with pytest.raises(CitationDependencyValidatorError, match="after document cutoff"):
        CitationDependencyValidator().validate(
            report=_report(),
            snapshot=_snapshot(),
            sources=(_source_material(publication_recorded_at=NOW + timedelta(seconds=1)),),
            validated_at=NOW,
        )


def test_citation_rejects_locator_or_subject_scope_drift() -> None:
    with pytest.raises(CitationDependencyValidatorError, match="locator"):
        CitationDependencyValidator().validate(
            report=_report(locator=f"chunk:{CHUNK_ID}:fusion_rank:2"),
            snapshot=_snapshot(),
            sources=(_source_material(),),
            validated_at=NOW,
        )

    with pytest.raises(CitationDependencyValidatorError, match="subject scope"):
        CitationDependencyValidator().validate(
            report=_report(subject_ids=("evm:protocol:other",)),
            snapshot=_snapshot(),
            sources=(_source_material(),),
            validated_at=NOW,
        )
