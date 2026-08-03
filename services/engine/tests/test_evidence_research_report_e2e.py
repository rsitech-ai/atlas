"""PostgreSQL-backed evidence → cited report → immutable review proof."""

from __future__ import annotations

import os
from dataclasses import replace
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
    ResolutionDecision,
    SubjectType,
    build_subject_record,
    citation_binding_id,
    report_draft_id,
)
from rsi_atlas_engine.api import create_app
from rsi_atlas_engine.ingestion import DocumentIngestionServices
from rsi_atlas_engine.research import ResearchFacade, ResearchServices
from rsi_atlas_engine.safe_mode import runtime_safe_mode
from rsi_atlas_research.workflow import ReportValidationFailure, workflow_id_for_query
from rsi_atlas_storage import SubjectRepository

RECORDED_AT = datetime(2026, 7, 28, 12, 0, tzinfo=UTC)


class _InjectedInitialValidationFailures:
    def __init__(
        self,
        wrapped: object,
        *,
        citation_titles: tuple[str, ...] = (),
        lineage_titles: tuple[str, ...] = (),
    ) -> None:
        self._wrapped = wrapped
        self._citation_titles = set(citation_titles)
        self._lineage_titles = set(lineage_titles)
        self._failed: set[tuple[str, str]] = set()

    def __getattr__(self, name: str) -> object:
        return getattr(self._wrapped, name)

    def validate_report_citations(self, **kwargs: object) -> object:
        report = kwargs["report"]
        title = str(report.title)
        key = ("citation", title)
        if title in self._citation_titles and key not in self._failed:
            self._failed.add(key)
            raise ReportValidationFailure(
                failure_kind=ReportRepairFailureKind.MISSING_CITATION,
                affected_section_ids=("findings",),
                deterministic_failure_codes=("citation_validation_failed",),
            )
        return self._wrapped.validate_report_citations(**kwargs)

    def validate_report_lineage(self, **kwargs: object) -> object:
        report = kwargs["report"]
        title = str(report.title)
        key = ("lineage", title)
        if title in self._lineage_titles and key not in self._failed:
            self._failed.add(key)
            raise ReportValidationFailure(
                failure_kind=ReportRepairFailureKind.UNSUPPORTED_CLAIM,
                affected_section_ids=("findings",),
                deterministic_failure_codes=("lineage_validation_failed",),
            )
        return self._wrapped.validate_report_lineage(**kwargs)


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
    first_services = replace(
        first_services,
        orchestrator=_InjectedInitialValidationFailures(
            first_services.orchestrator,
            lineage_titles=("Protocol evidence review",),
        ),  # type: ignore[arg-type]
    )
    subject = build_subject_record(
        context=context,
        subject_uuid=uuid4(),
        subject_type=SubjectType.PROTOCOL,
        canonical_name="RSI Network",
        aliases=("RSI",),
        external_identifiers=(),
        chain_identifiers=(),
        valid_from=RECORDED_AT,
        resolution_decision=ResolutionDecision.ANALYST_CONFIRMED,
        resolution_confidence=1.0,
        resolution_evidence_refs=("sha256:" + ("a" * 64),),
        recorded_at=RECORDED_AT,
    )
    subjects = SubjectRepository(first_services.database)
    subjects.save_subject(subject=subject)
    first_client = TestClient(
        create_app(
            research_service=ResearchFacade(first_services),
            subject_service=subjects,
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
        subject_ids=(subject.subject_id,),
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
    assert started.json()["checkpoint"]["step"] == "citations_validated"
    assert started.json()["interrupted"] is True
    workflow_id = workflow_id_for_query(query_id=query.query_id)

    before_restart = first_client.get(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{workflow_id}",
        headers=headers,
    )
    assert before_restart.status_code == 200, before_restart.text
    waiting = before_restart.json()["workflow"]
    assert waiting["checkpoint"]["step"] == "citations_validated"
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
    initial_task = waiting["repair_cycles"][-1]["task"]
    assert initial_task["round_number"] == 1
    assert initial_task["failure_kind"] == "unsupported_claim"
    assert initial_task["affected_section_ids"] == [original_report.sections[0].section_id]
    assert initial_task["deterministic_failure_codes"] == ["lineage_validation_failed"]
    repair_task_id = initial_task["task_id"]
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
    automatically_advanced = first_client.get(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{workflow_id}",
        headers=headers,
    )
    assert automatically_advanced.status_code == 200, automatically_advanced.text
    second_task = automatically_advanced.json()["workflow"]["repair_cycles"][-1]["task"]
    assert second_task["round_number"] == 2
    assert second_task["failure_kind"] == "unsupported_claim"
    assert second_task["deterministic_failure_codes"] == ["citation_validation_failed"]
    second_task_id = second_task["task_id"]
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
    restarted_services = replace(
        restarted_services,
        orchestrator=_InjectedInitialValidationFailures(
            restarted_services.orchestrator,
            citation_titles=("Evidence-changing repair",),
            lineage_titles=("Repeated repair failure",),
        ),  # type: ignore[arg-type]
    )
    restarted_client = TestClient(
        create_app(
            research_service=ResearchFacade(restarted_services),
            subject_service=SubjectRepository(restarted_services.database),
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
    claims = restarted_client.get(
        f"/v1/workspaces/{context.workspace_id}/subjects/{subject.subject_id}/claims",
        headers=headers,
    )
    contradictions = restarted_client.get(
        f"/v1/workspaces/{context.workspace_id}/subjects/{subject.subject_id}/contradictions",
        headers=headers,
    )
    assert claims.status_code == 200, claims.text
    assert len(claims.json()) == 1
    assert claims.json()[0]["review_action"] == "approve"
    assert claims.json()[0]["subject_id"] == subject.subject_id
    assert claims.json()[0]["direct_support_citation_ids"]
    assert contradictions.status_code == 200, contradictions.text
    assert contradictions.json() == []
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

    evidence_repair_query = query.model_copy(update={"query_id": uuid4()})
    evidence_started = restarted_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows:start",
        headers=headers,
        json={
            "query": evidence_repair_query.model_dump(mode="json"),
            "title": "Evidence-changing repair",
        },
    )
    assert evidence_started.status_code == 200, evidence_started.text
    evidence_workflow_id = workflow_id_for_query(query_id=evidence_repair_query.query_id)
    evidence_waiting = restarted_client.get(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{evidence_workflow_id}",
        headers=headers,
    )
    assert evidence_waiting.status_code == 200, evidence_waiting.text
    evidence_original = ReportDraft.model_validate_json(
        dumps(evidence_waiting.json()["workflow"]["report"])
    )
    evidence_cycle = evidence_waiting.json()["workflow"]["repair_cycles"][-1]
    assert evidence_cycle["task"]["failure_kind"] == "missing_citation"
    assert evidence_cycle["task"]["deterministic_failure_codes"] == ["citation_validation_failed"]
    evidence_task_id = evidence_cycle["task"]["task_id"]
    blocked_same_run = restarted_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/"
        f"{evidence_workflow_id}/repairs/{evidence_task_id}:regenerate",
        headers=headers,
        json={"expanded_run_id": evidence_original.run_id},
    )
    assert blocked_same_run.status_code == 409

    abstaining_query = evidence_repair_query.model_copy(
        update={
            "query_id": uuid4(),
            "text": "Find exact primary evidence for the protocol explanation",
            "query_family": QueryFamily.EXACT_LOOKUP,
        }
    )
    abstaining_response = restarted_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/"
        f"{evidence_workflow_id}/repairs/{evidence_task_id}/retrieval:expand",
        headers=headers,
        json={"query": abstaining_query.model_dump(mode="json")},
    )
    assert abstaining_response.status_code == 200, abstaining_response.text
    abstaining_expansion = abstaining_response.json()["expansion"]
    assert abstaining_expansion["outcome"] == "abstain"
    repeated_abstention = restarted_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/"
        f"{evidence_workflow_id}/repairs/{evidence_task_id}/retrieval:expand",
        headers=headers,
        json={"query": abstaining_query.model_dump(mode="json")},
    )
    assert repeated_abstention.status_code == 200, repeated_abstention.text
    assert (
        repeated_abstention.json()["expansion"]["expansion_id"]
        == (abstaining_expansion["expansion_id"])
    )

    expanded_query = evidence_repair_query.model_copy(
        update={
            "query_id": uuid4(),
            "text": "Find direct primary evidence for the protocol explanation",
        }
    )
    expanded_response = restarted_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/"
        f"{evidence_workflow_id}/repairs/{evidence_task_id}/retrieval:expand",
        headers=headers,
        json={"query": expanded_query.model_dump(mode="json")},
    )
    assert expanded_response.status_code == 200, expanded_response.text
    expansion = expanded_response.json()["expansion"]
    assert expansion["outcome"] == "packet"
    assert expansion["expanded_run_id"] != evidence_original.run_id
    for variant_number in (3, 4):
        bounded_variant = evidence_repair_query.model_copy(
            update={
                "query_id": uuid4(),
                "text": f"Alternative bounded evidence query {variant_number}",
                "query_family": QueryFamily.EXACT_LOOKUP,
            }
        )
        bounded_response = restarted_client.post(
            f"/v1/workspaces/{context.workspace_id}/research/workflows/"
            f"{evidence_workflow_id}/repairs/{evidence_task_id}/retrieval:expand",
            headers=headers,
            json={"query": bounded_variant.model_dump(mode="json")},
        )
        assert bounded_response.status_code == 200, bounded_response.text
    fifth_variant = evidence_repair_query.model_copy(
        update={
            "query_id": uuid4(),
            "text": "Fifth retrieval variant must be rejected",
        }
    )
    fifth_response = restarted_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/"
        f"{evidence_workflow_id}/repairs/{evidence_task_id}/retrieval:expand",
        headers=headers,
        json={"query": fifth_variant.model_dump(mode="json")},
    )
    assert fifth_response.status_code == 422
    expanded_submitted = restarted_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/"
        f"{evidence_workflow_id}/repairs/{evidence_task_id}:regenerate",
        headers=headers,
        json={"expanded_run_id": expansion["expanded_run_id"]},
    )
    assert expanded_submitted.status_code == 200, expanded_submitted.text
    assert expanded_submitted.json()["revalidation"]["next_action"] == ("review_repaired_report")

    evidence_restart_services = ResearchServices.from_environment(
        environ=environment,
        database_conninfo=conninfo,
        safe_mode=safe_mode,
    )
    evidence_restart_client = TestClient(
        create_app(
            research_service=ResearchFacade(evidence_restart_services),
            require_ipc_auth=False,
        )
    )
    evidence_after_restart = evidence_restart_client.get(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{evidence_workflow_id}",
        headers=headers,
    )
    assert evidence_after_restart.status_code == 200, evidence_after_restart.text
    evidence_detail = evidence_after_restart.json()["workflow"]
    assert evidence_detail["checkpoint"]["run_id"] == expansion["expanded_run_id"]
    assert evidence_detail["query"]["query_id"] == str(expanded_query.query_id)
    assert [item["version"] for item in evidence_detail["report_versions"]] == [1, 2]
    assert evidence_detail["issues"] == []
    evidence_approved = evidence_restart_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{evidence_workflow_id}:resume",
        headers=headers,
        json={
            "action": "approve",
            "rationale": "Expanded frozen evidence resolves the repaired report.",
            "decision_id": str(uuid4()),
        },
    )
    assert evidence_approved.status_code == 200, evidence_approved.text
    assert evidence_approved.json()["checkpoint"]["step"] == "completed"

    repeated_failure_query = query.model_copy(update={"query_id": uuid4()})
    repeated_started = restarted_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows:start",
        headers=headers,
        json={
            "query": repeated_failure_query.model_dump(mode="json"),
            "title": "Repeated repair failure",
        },
    )
    assert repeated_started.status_code == 200, repeated_started.text
    repeated_workflow_id = workflow_id_for_query(query_id=repeated_failure_query.query_id)
    repeated_waiting_response = restarted_client.get(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{repeated_workflow_id}",
        headers=headers,
    )
    assert repeated_waiting_response.status_code == 200, repeated_waiting_response.text
    repeated_original = ReportDraft.model_validate_json(
        dumps(repeated_waiting_response.json()["workflow"]["report"])
    )
    repeated_original_citation = repeated_original.citations[0]
    repeated_bad_citation = repeated_original_citation.model_copy(
        update={
            "citation_id": citation_binding_id(
                assertion_id=repeated_original_citation.assertion_id,
                chunk_id=repeated_original_citation.chunk_id,
                role=repeated_original_citation.role,
                excerpt_hash="0" * 64,
            ),
            "excerpt_hash": "0" * 64,
        }
    )
    repeated_candidate_one = ReportDraft.model_validate(
        repeated_original.model_copy(
            update={
                "report_id": report_draft_id(
                    run_id=repeated_original.run_id,
                    title=repeated_original.title,
                    version=2,
                    assertions=repeated_original.assertions,
                    citations=(repeated_bad_citation,),
                ),
                "sections": (
                    repeated_original.sections[0].model_copy(
                        update={"title": "First failed repair"}
                    ),
                ),
                "citations": (repeated_bad_citation,),
                "version": 2,
            }
        )
    )
    repeated_cycle = repeated_waiting_response.json()["workflow"]["repair_cycles"][-1]
    assert repeated_cycle["task"]["failure_kind"] == "unsupported_claim"
    assert repeated_cycle["task"]["deterministic_failure_codes"] == ["lineage_validation_failed"]
    repeated_round_one_id = repeated_cycle["task"]["task_id"]
    repeated_round_one_result = restarted_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{repeated_workflow_id}/repairs/{repeated_round_one_id}:submit",
        headers=headers,
        json={"candidate": repeated_candidate_one.model_dump(mode="json")},
    )
    assert repeated_round_one_result.status_code == 200, repeated_round_one_result.text
    assert repeated_round_one_result.json()["revalidation"]["next_action"] == (
        "start_second_repair"
    )
    repeated_advanced = restarted_client.get(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{repeated_workflow_id}",
        headers=headers,
    )
    assert repeated_advanced.status_code == 200, repeated_advanced.text
    repeated_round_two_task = repeated_advanced.json()["workflow"]["repair_cycles"][-1]["task"]
    assert repeated_round_two_task["round_number"] == 2
    repeated_round_two_id = repeated_round_two_task["task_id"]
    repeated_candidate_two = ReportDraft.model_validate(
        repeated_candidate_one.model_copy(
            update={
                "report_id": report_draft_id(
                    run_id=repeated_original.run_id,
                    title=repeated_original.title,
                    version=3,
                    assertions=repeated_original.assertions,
                    citations=(repeated_bad_citation,),
                ),
                "sections": (
                    repeated_original.sections[0].model_copy(
                        update={"title": "Second failed repair"}
                    ),
                ),
                "version": 3,
            }
        )
    )
    repeated_round_two_result = restarted_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{repeated_workflow_id}/repairs/{repeated_round_two_id}:submit",
        headers=headers,
        json={"candidate": repeated_candidate_two.model_dump(mode="json")},
    )
    assert repeated_round_two_result.status_code == 200, repeated_round_two_result.text
    repeated_revalidation = repeated_round_two_result.json()["revalidation"]
    assert repeated_revalidation["next_action"] == "review_repeated_failure"

    repeated_restart_services = ResearchServices.from_environment(
        environ=environment,
        database_conninfo=conninfo,
        safe_mode=safe_mode,
    )
    repeated_restart_client = TestClient(
        create_app(
            research_service=ResearchFacade(repeated_restart_services),
            require_ipc_auth=False,
        )
    )
    failed_review = repeated_restart_client.get(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{repeated_workflow_id}",
        headers=headers,
    )
    assert failed_review.status_code == 200, failed_review.text
    failed_detail = failed_review.json()["workflow"]
    assert failed_detail["checkpoint"]["step"] == "repair_review_required"
    assert failed_detail["checkpoint"]["report_id"] == repeated_candidate_two.report_id
    assert failed_detail["checkpoint"]["repair_task_id"] == repeated_round_two_id
    assert (
        failed_detail["checkpoint"]["repair_revalidation_id"]
        == (repeated_revalidation["revalidation_id"])
    )
    assert failed_detail["checkpoint"]["numerical_validation_id"] is None
    assert failed_detail["checkpoint"]["citation_validation_id"] is None
    assert failed_detail["checkpoint"]["lineage_validation_id"] is None

    blocked_approval = repeated_restart_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{repeated_workflow_id}:resume",
        headers=headers,
        json={
            "action": "approve",
            "rationale": "Must not approve a failed repair candidate.",
            "decision_id": str(uuid4()),
        },
    )
    assert blocked_approval.status_code == 422
    unresolved_decision_id = uuid4()
    unresolved_decision = {
        "action": "mark_unresolved",
        "rationale": "The second bounded repair still fails citation validation.",
        "decision_id": str(unresolved_decision_id),
    }
    unresolved = repeated_restart_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{repeated_workflow_id}:resume",
        headers=headers,
        json=unresolved_decision,
    )
    assert unresolved.status_code == 200, unresolved.text
    assert unresolved.json()["checkpoint"]["step"] == "aborted"
    repeated_unresolved = repeated_restart_client.post(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{repeated_workflow_id}:resume",
        headers=headers,
        json=unresolved_decision,
    )
    assert repeated_unresolved.status_code == 200, repeated_unresolved.text
    final_failed_detail = repeated_restart_client.get(
        f"/v1/workspaces/{context.workspace_id}/research/workflows/{repeated_workflow_id}",
        headers=headers,
    ).json()["workflow"]
    assert final_failed_detail["review"]["decision_id"] == str(unresolved_decision_id)
    assert final_failed_detail["review"]["report_id"] == repeated_candidate_two.report_id
    assert final_failed_detail["review"]["action"] == "mark_unresolved"
