"""PostgreSQL-backed evidence → cited report → immutable review proof."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from json import dumps
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from rsi_atlas_contracts import (
    AcquisitionMethod,
    AcquisitionRequest,
    ArtifactCommandContext,
    NetworkProfile,
    QueryFamily,
    ReportDraft,
    ReportRepairFailureKind,
    ResearchQuery,
    report_draft_id,
)
from rsi_atlas_engine.api import create_app
from rsi_atlas_engine.ingestion import DocumentIngestionServices
from rsi_atlas_engine.research import ResearchFacade, ResearchServices
from rsi_atlas_engine.safe_mode import runtime_safe_mode
from rsi_atlas_research import (
    assess_report_repair_candidate,
    create_report_repair_task,
    record_report_repair_revalidation,
)
from rsi_atlas_research.workflow import workflow_id_for_query

RECORDED_AT = datetime(2026, 7, 28, 12, 0, tzinfo=UTC)


@pytest.mark.skipif(
    "RSI_ATLAS_TEST_DATABASE_URL" not in os.environ,
    reason="real PostgreSQL integration URL is required",
)
def test_evidence_to_cited_report_survives_facade_restart_and_one_review(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conninfo = os.environ["RSI_ATLAS_TEST_DATABASE_URL"]
    data_root = tmp_path / "runtime"
    data_root.mkdir(mode=0o700)
    environment = {
        "RSI_ATLAS_DATA_ROOT": str(data_root),
        "RSI_ATLAS_EMBEDDER": "fixture",
    }
    monkeypatch.setenv("RSI_ATLAS_EMBEDDER", "fixture")
    safe_mode = runtime_safe_mode(environ=environment)
    context = ArtifactCommandContext(
        tenant_id=uuid4(),
        workspace_id=uuid4(),
        actor_id=uuid4(),
        trace_id=uuid4(),
    )
    headers = {
        "x-rsi-tenant-id": str(context.tenant_id),
        "x-rsi-actor-id": str(context.actor_id),
        "x-rsi-trace-id": str(context.trace_id),
    }

    ingestion = DocumentIngestionServices.from_environment(
        environ=environment,
        database_conninfo=conninfo,
        safe_mode=safe_mode,
        clock=lambda: RECORDED_AT,
    )
    source = (
        Path(__file__).parents[3]
        / "packages/ingestion/benchmarks/pdf/fixtures/whitepaper_single_column.pdf"
    )
    acquisition_id = uuid4()
    request = AcquisitionRequest(
        acquisition_id=acquisition_id,
        method=AcquisitionMethod.MANUAL_CLI,
        original_filename=source.name,
        source_locator=f"manual-import:{acquisition_id}",
        declared_media_type="application/pdf",
        collector_version="evidence-research-e2e-0.1.0",
        network_profile=NetworkProfile.OFFLINE,
    )
    staged = ingestion.staging_area.stage_file(source)
    try:
        admitted = ingestion.admission_service.admit_staged(
            context=context,
            request=request,
            staged_path=staged.path,
            staged_evidence=staged.evidence,
        )
    finally:
        staged.cleanup()

    processed = ingestion.processing_service.start(
        context=context,
        acquisition_id=admitted.request.acquisition_id,
    )
    assert processed.state == "canonicalized"
    assert processed.document_version_id is not None
    chunk_sets = ingestion.processing_service.chunk(
        context=context,
        document_version_id=processed.document_version_id,
    )
    assert chunk_sets
    selected_chunk_set = chunk_sets[0]
    staged_index = ingestion.processing_service.start_indexing(
        context=context,
        chunk_set_id=selected_chunk_set.chunk_set_id,
    )
    published_index = ingestion.processing_service.activate_publication(
        context=context,
        index_version_id=staged_index.index_version_id,
    )
    assert published_index.searchable

    first_services = ResearchServices.from_environment(
        environ=environment,
        database_conninfo=conninfo,
        safe_mode=safe_mode,
    )
    first_client = TestClient(
        create_app(
            research_service=ResearchFacade(first_services),
            require_ipc_auth=False,
        )
    )
    projected = first_client.get(
        f"/v1/workspaces/{context.workspace_id}/research-context",
        headers=headers,
    )
    assert projected.status_code == 200
    documents = projected.json()["documents"]
    assert len(documents) == 1
    selected = documents[0]
    assert selected["document_version_id"] == processed.document_version_id
    assert selected["chunk_sets"][0]["chunk_set_id"] == selected_chunk_set.chunk_set_id

    query = ResearchQuery(
        query_id=uuid4(),
        context=context,
        text="What does the protocol evidence explain?",
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        document_version_ids=(selected["document_version_id"],),
        chunk_set_ids=(selected["chunk_sets"][0]["chunk_set_id"],),
        as_of=datetime.now(UTC),
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    started = first_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows:start",
        headers=headers,
        json={
            "query": query.model_dump(mode="json"),
            "title": "Protocol evidence review",
        },
    )
    assert started.status_code == 200, started.text
    assert started.json()["checkpoint"]["step"] == "awaiting_human"
    workflow_id = workflow_id_for_query(query_id=query.query_id)

    before_restart = first_client.get(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{workflow_id}",
        headers=headers,
    )
    assert before_restart.status_code == 200, before_restart.text
    waiting = before_restart.json()["workflow"]
    assert waiting["checkpoint"]["step"] == "awaiting_human"
    assert waiting["report"]["assertions"]
    assert waiting["citations"]
    assert waiting["citations"][0]["page_numbers"]
    assert waiting["issues"] == []
    original_report = ReportDraft.model_validate_json(dumps(waiting["report"]))
    repaired_report = ReportDraft.model_validate(
        original_report.model_copy(
            update={
                "report_id": report_draft_id(
                    run_id=original_report.run_id,
                    title=original_report.title,
                    version=2,
                    assertions=original_report.assertions,
                    citations=original_report.citations,
                ),
                "sections": (
                    original_report.sections[0].model_copy(update={"title": "Repaired findings"}),
                ),
                "version": 2,
            }
        )
    )
    first_services.research_repository.save_report(
        context=context,
        report=repaired_report,
    )
    repair_task = create_report_repair_task(
        report=original_report,
        round_number=1,
        failure_kind=ReportRepairFailureKind.OVERSTRONG_WORDING,
        affected_section_ids=(original_report.sections[0].section_id,),
        numerical_bindings=(),
        deterministic_failure_codes=("unsupported_claim",),
        created_at=RECORDED_AT,
    )
    first_services.research_repository.save_repair_task(
        context=context,
        task=repair_task,
    )
    repair_assessment = assess_report_repair_candidate(
        task=repair_task,
        original=original_report,
        candidate=repaired_report,
        original_numerical_bindings=(),
        candidate_numerical_bindings=(),
        evaluated_at=RECORDED_AT,
    )
    first_services.research_repository.save_repair_assessment(
        context=context,
        assessment=repair_assessment,
    )
    repair_revalidation = record_report_repair_revalidation(
        task=repair_task,
        assessment=repair_assessment,
        numerical_validation_id=None,
        citation_validation_id=None,
        lineage_validation_id=None,
        deterministic_failure_codes=("unsupported_claim",),
        evaluated_at=RECORDED_AT,
    )
    first_services.research_repository.save_repair_revalidation(
        context=context,
        revalidation=repair_revalidation,
    )

    restarted_services = ResearchServices.from_environment(
        environ=environment,
        database_conninfo=conninfo,
        safe_mode=safe_mode,
    )
    restarted_client = TestClient(
        create_app(
            research_service=ResearchFacade(restarted_services),
            require_ipc_auth=False,
        )
    )
    after_restart = restarted_client.get(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{workflow_id}",
        headers=headers,
    )
    assert after_restart.status_code == 200, after_restart.text
    restarted_detail = after_restart.json()["workflow"]
    assert [item["version"] for item in restarted_detail["report_versions"]] == [1, 2]
    assert restarted_detail["repair_cycles"][0]["revalidation"]["next_action"] == (
        "start_second_repair"
    )
    decision_id = uuid4()
    decision = {
        "action": "approve",
        "rationale": "The persisted citation resolves to the published source.",
        "decision_id": str(decision_id),
    }
    completed = restarted_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{workflow_id}:resume",
        headers=headers,
        json=decision,
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["checkpoint"]["step"] == "completed"

    repeated = restarted_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{workflow_id}:resume",
        headers=headers,
        json=decision,
    )
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["checkpoint"]["step"] == "completed"

    durable = restarted_client.get(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{workflow_id}",
        headers=headers,
    )
    assert durable.status_code == 200
    completed_detail = durable.json()["workflow"]
    assert completed_detail["checkpoint"]["step"] == "completed"
    assert completed_detail["review"]["decision_id"] == str(decision_id)
    assert completed_detail["review"]["action"] == "approve"
    report_id = completed_detail["report"]["report_id"]
    assert (
        len(
            restarted_services.research_repository.list_reviews(
                context=context,
                report_id=report_id,
            )
        )
        == 1
    )
