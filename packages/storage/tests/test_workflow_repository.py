"""Postgres workflow attempt persistence tests."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb
from rsi_atlas_contracts import (
    ArtifactCommandContext,
    CitationBinding,
    CitationRole,
    FindingCompletionStatus,
    QueryFamily,
    ReportDraft,
    ReportSection,
    ResearchAssertion,
    ResearchQuery,
    ReviewAction,
    ReviewDecision,
    SpecialistFinding,
    SpecialistType,
    citation_binding_id,
    report_draft_id,
    research_assertion_id,
    specialist_finding_id,
)
from rsi_atlas_research.workflow import (
    PostgresWorkflowStore,
    WorkflowAttempt,
    WorkflowCheckpoint,
    WorkflowStep,
    workflow_id_for_query,
)
from rsi_atlas_storage import (
    DatabaseSettings,
    MigrationRunner,
    PostgresDatabase,
    WorkflowRepository,
)

NOW = datetime(2026, 7, 19, 13, 0, tzinfo=UTC)


@pytest.fixture(scope="session")
def postgres_database() -> Iterator[PostgresDatabase]:
    database = PostgresDatabase(
        DatabaseSettings.from_conninfo(os.environ["RSI_ATLAS_TEST_DATABASE_URL"])
    )
    MigrationRunner(database, Path("migrations")).apply_all()
    yield database


def _context() -> ArtifactCommandContext:
    return ArtifactCommandContext(
        tenant_id=uuid4(),
        workspace_id=uuid4(),
        actor_id=uuid4(),
        trace_id=uuid4(),
    )


def _report(
    context: ArtifactCommandContext,
    *,
    run_id: str,
    finding_id: str = "finding:" + ("a" * 64),
) -> ReportDraft:
    chunk_id = "chunk:" + ("b" * 64)
    statement = "Protocol fees increased after the upgrade."
    assertion = ResearchAssertion(
        assertion_id=research_assertion_id(
            run_id=run_id,
            finding_id=finding_id,
            statement=statement,
            supporting_chunk_ids=(chunk_id,),
        ),
        run_id=run_id,
        finding_id=finding_id,
        statement=statement,
        subject_ids=("subject:10000000000040008000000000000001",),
        supporting_chunk_ids=(chunk_id,),
        confidence=0.8,
    )
    citation = CitationBinding(
        citation_id=citation_binding_id(
            assertion_id=assertion.assertion_id,
            chunk_id=chunk_id,
            role=CitationRole.DIRECT_SUPPORT,
            excerpt_hash="c" * 64,
        ),
        assertion_id=assertion.assertion_id,
        chunk_id=chunk_id,
        role=CitationRole.DIRECT_SUPPORT,
        excerpt_hash="c" * 64,
        locator="page 1",
    )
    title = "Protocol review"
    report_id = report_draft_id(
        run_id=run_id,
        title=title,
        version=1,
        assertions=(assertion,),
        citations=(citation,),
    )
    return ReportDraft(
        report_id=report_id,
        run_id=run_id,
        context=context,
        title=title,
        sections=(
            ReportSection(
                section_id="findings",
                title="Findings",
                prose=statement,
                assertion_ids=(assertion.assertion_id,),
            ),
        ),
        assertions=(assertion,),
        citations=(citation,),
        version=1,
        recorded_at=NOW,
    )


def _finding() -> SpecialistFinding:
    task_id = "task:" + ("7" * 64)
    answer = "Supply is capped, subject to the documented vesting schedule."
    supporting_chunk_ids = ("chunk:" + ("b" * 64),)
    status = FindingCompletionStatus.SUPPORTED
    return SpecialistFinding(
        finding_id=specialist_finding_id(
            task_id=task_id,
            answer=answer,
            completion_status=status,
            supporting_chunk_ids=supporting_chunk_ids,
        ),
        task_id=task_id,
        specialist_type=SpecialistType.TOKENOMICS,
        answer=answer,
        supporting_chunk_ids=supporting_chunk_ids,
        completion_status=status,
        confidence=0.8,
        recorded_at=NOW,
    )


def test_workflow_repository_roundtrip(postgres_database: PostgresDatabase) -> None:
    context = _context()
    query_id = uuid4()
    workflow_id = workflow_id_for_query(query_id=query_id)
    store = PostgresWorkflowStore(
        repository=WorkflowRepository(postgres_database),
        context=context,
    )
    checkpoint = WorkflowCheckpoint(
        workflow_id=workflow_id,
        query_id=query_id,
        step=WorkflowStep.DRAFTED,
        report_id="report:" + ("a" * 64),
        detail="awaiting review",
        updated_at=NOW,
    )
    subject_id = "subject:10000000000040008000000000000001"
    query = ResearchQuery(
        context=context,
        query_id=query_id,
        text="Protocol fee review",
        subject_ids=(subject_id,),
        document_version_ids=("canonical:" + ("b" * 64),),
        chunk_set_ids=("chunkset:" + ("c" * 64),),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    store.save(WorkflowAttempt(checkpoint=checkpoint, title="Fees", query=query))
    loaded = store.get(workflow_id)
    assert loaded is not None
    assert loaded.checkpoint == checkpoint
    assert loaded.title == "Fees"
    listed = store.list(limit=10)
    assert any(item.checkpoint.workflow_id == workflow_id for item in listed)
    scoped = store.list(limit=10, subject_id=subject_id)
    assert [item.checkpoint.workflow_id for item in scoped] == [workflow_id]
    assert scoped[0].query == query
    assert (
        store.list(
            limit=10,
            subject_id="subject:10000000000040008000000000000002",
        )
        == []
    )


def test_workflow_repository_lists_bounded_subject_report_authority(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    subject_id = "subject:10000000000040008000000000000001"
    query_id = uuid4()
    workflow_id = workflow_id_for_query(query_id=query_id)
    run_id = "retrievalrun:" + ("d" * 64)
    finding = _finding()
    report = _report(context, run_id=run_id, finding_id=finding.finding_id)
    query = ResearchQuery(
        context=context,
        query_id=query_id,
        text="Protocol fee review",
        subject_ids=(subject_id,),
        document_version_ids=("canonical:" + ("e" * 64),),
        chunk_set_ids=("chunkset:" + ("f" * 64),),
        as_of=NOW,
        query_family=QueryFamily.NARRATIVE_EXPLANATION,
        latency_budget_ms=5_000,
        context_budget_tokens=2_048,
    )
    checkpoint = WorkflowCheckpoint(
        workflow_id=workflow_id,
        query_id=query_id,
        step=WorkflowStep.DRAFTED,
        run_id=run_id,
        finding_task_id=finding.task_id,
        report_id=report.report_id,
        updated_at=NOW,
    )
    store = PostgresWorkflowStore(
        repository=WorkflowRepository(postgres_database),
        context=context,
    )
    store.save(
        WorkflowAttempt(
            checkpoint=checkpoint,
            title="Fees",
            query=query,
            finding=finding,
            report=report,
        )
    )
    review = ReviewDecision(
        decision_id=uuid4(),
        report_id=report.report_id,
        context=context,
        action=ReviewAction.APPROVE_WITH_QUALIFICATION,
        rationale="Supported with a stated qualification.",
        recorded_at=NOW,
    )
    with postgres_database.connect() as connection:
        connection.execute(
            """
            INSERT INTO atlas_research.research_runs (
                tenant_id, workspace_id, run_id, query_id, outcome,
                plan_hash, cutoff_hash, payload, recorded_at
            ) VALUES (%s, %s, %s, %s, 'packet', %s, %s, %s, %s)
            """,
            (
                context.tenant_id,
                context.workspace_id,
                run_id,
                query_id,
                "1" * 64,
                "2" * 64,
                Jsonb({}),
                NOW,
            ),
        )
        connection.execute(
            """
            INSERT INTO atlas_research.report_drafts (
                tenant_id, workspace_id, report_id, run_id, version, payload, recorded_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                context.tenant_id,
                context.workspace_id,
                report.report_id,
                run_id,
                report.version,
                Jsonb(report.model_dump(mode="json")),
                NOW,
            ),
        )
        connection.execute(
            """
            INSERT INTO atlas_research.review_decisions (
                tenant_id, workspace_id, decision_id, report_id,
                action, rationale, payload, recorded_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                context.tenant_id,
                context.workspace_id,
                review.decision_id,
                report.report_id,
                review.action.value,
                review.rationale,
                Jsonb(review.model_dump(mode="json")),
                NOW,
            ),
        )
        connection.commit()
    repository = WorkflowRepository(postgres_database)

    rows = repository.list_subject_report_authority(
        context=context,
        subject_id=subject_id,
        limit=200,
    )

    assert len(rows) == 1
    assert rows[0]["workflow_id"] == workflow_id
    assert rows[0]["checkpoint"]["report_id"] == report.report_id
    assert rows[0]["query_payload"]["subject_ids"] == [subject_id]
    assert rows[0]["finding_payload"]["finding_id"] == finding.finding_id
    assert rows[0]["finding_payload"]["specialist_type"] == "tokenomics"
    assert rows[0]["report_payload"]["report_id"] == report.report_id
    assert rows[0]["review_payload"]["decision_id"] == str(review.decision_id)
    assert rows[0]["review_payload"]["action"] == "approve_with_qualification"
    assert (
        repository.list_subject_report_authority(
            context=context,
            subject_id="subject:10000000000040008000000000000002",
            limit=200,
        )
        == []
    )


def test_workflow_repository_persists_failed_repair_review_checkpoint(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    query_id = uuid4()
    workflow_id = workflow_id_for_query(query_id=query_id)
    store = PostgresWorkflowStore(
        repository=WorkflowRepository(postgres_database),
        context=context,
    )
    checkpoint = WorkflowCheckpoint(
        workflow_id=workflow_id,
        query_id=query_id,
        step=WorkflowStep.REPAIR_REVIEW_REQUIRED,
        report_id="report:" + ("b" * 64),
        repair_task_id="report-repair:" + ("c" * 64),
        repair_revalidation_id="report-repair-revalidation:" + ("d" * 64),
        detail="Second bounded repair failed; analyst disposition required",
        updated_at=NOW,
    )

    store.save(WorkflowAttempt(checkpoint=checkpoint, title="Failed repair"))

    loaded = store.get(workflow_id)
    assert loaded is not None
    assert loaded.checkpoint == checkpoint
    assert loaded.numerical_validation is None
    assert loaded.citation_validation is None
    assert loaded.lineage_validation is None
