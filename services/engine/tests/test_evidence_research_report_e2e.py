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
    ResearchQuery,
    citation_binding_id,
    report_draft_id,
)
from rsi_atlas_engine.api import create_app
from rsi_atlas_engine.ingestion import DocumentIngestionServices
from rsi_atlas_engine.research import ResearchFacade, ResearchServices
from rsi_atlas_engine.safe_mode import runtime_safe_mode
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
    original_citation = original_report.citations[0]
    failed_citation = original_citation.model_copy(
        update={
            "citation_id": citation_binding_id(
                assertion_id=original_citation.assertion_id,
                chunk_id=original_citation.chunk_id,
                role=original_citation.role,
                excerpt_hash="0" * 64,
            ),
            "excerpt_hash": "0" * 64,
        }
    )
    failed_candidate = ReportDraft.model_validate(
        original_report.model_copy(
            update={
                "report_id": report_draft_id(
                    run_id=original_report.run_id,
                    title=original_report.title,
                    version=2,
                    assertions=original_report.assertions,
                    citations=(failed_citation,),
                ),
                "sections": (
                    original_report.sections[0].model_copy(update={"title": "Repaired findings"}),
                ),
                "citations": (failed_citation,),
                "version": 2,
            }
        )
    )
    repair_started = first_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{workflow_id}/repairs:start",
        headers=headers,
        json={
            "failure_kind": "overstrong_wording",
            "affected_section_ids": [original_report.sections[0].section_id],
            "deterministic_failure_codes": ["unsupported_claim"],
        },
    )
    assert repair_started.status_code == 200, repair_started.text
    repair_task_id = repair_started.json()["task"]["task_id"]
    premature_approval = first_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{workflow_id}:resume",
        headers=headers,
        json={
            "action": "approve",
            "rationale": "This must not bypass the pending repair.",
            "decision_id": str(uuid4()),
        },
    )
    assert premature_approval.status_code == 422
    first_repair_submitted = first_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{workflow_id}/repairs/{repair_task_id}:submit",
        headers=headers,
        json={"candidate": failed_candidate.model_dump(mode="json")},
    )
    assert first_repair_submitted.status_code == 200, first_repair_submitted.text
    assert first_repair_submitted.json()["revalidation"]["next_action"] == ("start_second_repair")
    second_started = first_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{workflow_id}/repairs:start",
        headers=headers,
        json={
            "failure_kind": "unsupported_claim",
            "affected_section_ids": [original_report.sections[0].section_id],
            "deterministic_failure_codes": ["caller_value_is_ignored_for_round_two"],
        },
    )
    assert second_started.status_code == 200, second_started.text
    second_task_id = second_started.json()["task"]["task_id"]
    repaired_report = ReportDraft.model_validate(
        original_report.model_copy(
            update={
                "report_id": report_draft_id(
                    run_id=original_report.run_id,
                    title=original_report.title,
                    version=3,
                    assertions=original_report.assertions,
                    citations=original_report.citations,
                ),
                "sections": (
                    original_report.sections[0].model_copy(update={"title": "Final findings"}),
                ),
                "version": 3,
            }
        )
    )
    second_submitted = first_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{workflow_id}/repairs/{second_task_id}:submit",
        headers=headers,
        json={"candidate": repaired_report.model_dump(mode="json")},
    )
    assert second_submitted.status_code == 200, second_submitted.text
    assert second_submitted.json()["revalidation"]["next_action"] == "review_repaired_report"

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
    assert [item["version"] for item in restarted_detail["report_versions"]] == [1, 2, 3]
    assert restarted_detail["checkpoint"]["report_id"] == repaired_report.report_id
    assert [
        cycle["revalidation"]["next_action"] for cycle in restarted_detail["repair_cycles"]
    ] == ["start_second_repair", "review_repaired_report"]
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
