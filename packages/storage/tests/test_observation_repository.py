"""Observation repository persistence tests."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from json import loads
from pathlib import Path
from uuid import uuid4

import pytest
from rsi_atlas_collectors import import_fixture, mark_orphaned
from rsi_atlas_contracts import (
    ArtifactCommandContext,
    ProviderQualityState,
    ResolutionDecision,
    SubjectObservationAuthority,
    SubjectType,
    build_subject_record,
)
from rsi_atlas_storage import (
    DatabaseSettings,
    MigrationRunner,
    ObservationRepository,
    PostgresDatabase,
    SubjectObservationEndpointError,
    SubjectRepository,
)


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


def test_persist_envelope_observation_and_as_of(
    postgres_database: PostgresDatabase,
) -> None:
    now = datetime(2026, 7, 19, 12, 0, tzinfo=UTC)
    context = _context()
    result = import_fixture(context=context, fixture_name="bitcoin_block.json", now=now)
    assert result.observation is not None
    repo = ObservationRepository(postgres_database)
    repo.save_envelope(
        envelope=result.envelope,
        payload=loads(result.payload_bytes.decode("utf-8")),
    )
    repo.save_observation(observation=result.observation)

    fetched = repo.get_observation(
        context=context,
        observation_id=result.observation.header.observation_id,
    )
    assert fetched is not None
    assert fetched["header"]["observation_id"] == result.observation.header.observation_id

    visible = repo.list_as_of(context=context, as_of=now)
    assert len(visible) == 1
    hidden = repo.list_as_of(context=context, as_of=now - timedelta(seconds=1))
    assert hidden == []


def test_quarantine_persists_without_observation(
    postgres_database: PostgresDatabase,
) -> None:
    now = datetime(2026, 7, 19, 12, 5, tzinfo=UTC)
    context = _context()
    result = import_fixture(
        context=context,
        fixture_name="evm_block.json",
        now=now,
        provider_quality=ProviderQualityState.CONFLICTED,
    )
    assert result.quarantine is not None
    assert result.observation is None
    repo = ObservationRepository(postgres_database)
    repo.save_envelope(
        envelope=result.envelope,
        payload=loads(result.payload_bytes.decode("utf-8")),
    )
    repo.save_quarantine(quarantine=result.quarantine)
    assert repo.list_as_of(context=context, as_of=now, subject_id="protocol:uniswap") == []


def test_orphan_update_preserves_observation_id(
    postgres_database: PostgresDatabase,
) -> None:
    now = datetime(2026, 7, 19, 12, 10, tzinfo=UTC)
    context = _context()
    result = import_fixture(context=context, fixture_name="bitcoin_block.json", now=now)
    assert result.observation is not None
    repo = ObservationRepository(postgres_database)
    repo.save_envelope(
        envelope=result.envelope,
        payload=loads(result.payload_bytes.decode("utf-8")),
    )
    repo.save_observation(observation=result.observation)
    orphaned = mark_orphaned(result.observation)
    repo.update_observation_quality(observation=orphaned)
    fetched = repo.get_observation(
        context=context,
        observation_id=result.observation.header.observation_id,
    )
    assert fetched is not None
    assert fetched["header"]["quality"] == "orphaned"


def test_list_recent_is_bounded_newest_first_and_workspace_scoped(
    postgres_database: PostgresDatabase,
) -> None:
    context = _context()
    other_context = _context()
    repo = ObservationRepository(postgres_database)

    for item_context, collected_at in (
        (context, datetime(2026, 7, 19, 12, 20, tzinfo=UTC)),
        (context, datetime(2026, 7, 19, 12, 21, tzinfo=UTC)),
        (other_context, datetime(2026, 7, 19, 12, 22, tzinfo=UTC)),
    ):
        result = import_fixture(
            context=item_context,
            fixture_name="bitcoin_block.json",
            now=collected_at,
        )
        assert result.observation is not None
        repo.save_envelope(
            envelope=result.envelope,
            payload=loads(result.payload_bytes.decode("utf-8")),
        )
        repo.save_observation(observation=result.observation)

    recent = repo.list_recent(context=context, limit=1)

    assert len(recent) == 1
    assert recent[0]["header"]["collected_time"] == "2026-07-19T12:21:00Z"
    assert repo.list_recent(context=other_context, limit=2)[0]["context"]["workspace_id"] == str(
        other_context.workspace_id
    )


def test_subject_observation_binding_preserves_canonical_and_source_authority(
    postgres_database: PostgresDatabase,
) -> None:
    now = datetime(2026, 8, 3, 21, 0, tzinfo=UTC)
    context = _context()
    subject = build_subject_record(
        context=context,
        subject_uuid=uuid4(),
        subject_type=SubjectType.MARKET,
        canonical_name="Bitcoin spot market",
        aliases=(),
        external_identifiers=(),
        chain_identifiers=(),
        valid_from=now,
        resolution_decision=ResolutionDecision.ANALYST_CONFIRMED,
        resolution_confidence=1.0,
        resolution_evidence_refs=("sha256:" + ("a" * 64),),
        recorded_at=now,
    )
    subjects = SubjectRepository(postgres_database)
    subjects.save_subject(subject=subject)
    imported = import_fixture(context=context, fixture_name="market_tick.json", now=now)
    assert imported.observation is not None
    observations = ObservationRepository(postgres_database)
    observations.save_envelope(
        envelope=imported.envelope,
        payload=loads(imported.payload_bytes.decode("utf-8")),
    )
    observations.save_observation(observation=imported.observation)

    binding = subjects.register_observation(
        context=context,
        subject_id=subject.subject_id,
        authority=SubjectObservationAuthority.MARKET,
        observation_id=imported.observation.header.observation_id,
        source_subject_id="instrument:btc-usd",
        resolution_confidence=1.0,
        evidence_refs=(imported.observation.header.observation_id,),
        recorded_at=now,
    )
    listed = subjects.list_bound_observations(
        context=context,
        subject_id=subject.subject_id,
        authority=SubjectObservationAuthority.MARKET,
        limit=10,
    )

    assert binding.source_subject_id in imported.observation.header.subject_ids
    assert listed == [(binding, imported.observation)]

    with pytest.raises(SubjectObservationEndpointError, match="authority"):
        subjects.register_observation(
            context=context,
            subject_id=subject.subject_id,
            authority=SubjectObservationAuthority.CHAIN,
            observation_id=imported.observation.header.observation_id,
            source_subject_id="instrument:btc-usd",
            resolution_confidence=1.0,
            evidence_refs=(imported.observation.header.observation_id,),
            recorded_at=now,
        )


@pytest.mark.parametrize(
    ("fixture_name", "authority", "source_subject_id"),
    [
        (
            "governance_proposal.json",
            SubjectObservationAuthority.GOVERNANCE,
            "protocol:uniswap",
        ),
        (
            "github_release.json",
            SubjectObservationAuthority.DEVELOPMENT,
            "repo:rsi/atlas",
        ),
    ],
)
def test_subject_governance_and_development_bindings_persist_exact_source_authority(
    postgres_database: PostgresDatabase,
    fixture_name: str,
    authority: SubjectObservationAuthority,
    source_subject_id: str,
) -> None:
    now = datetime(2026, 8, 3, 21, 0, tzinfo=UTC)
    context = _context()
    subject = build_subject_record(
        context=context,
        subject_uuid=uuid4(),
        subject_type=SubjectType.PROTOCOL,
        canonical_name="Uniswap",
        aliases=(),
        external_identifiers=(),
        chain_identifiers=(),
        valid_from=now,
        resolution_decision=ResolutionDecision.ANALYST_CONFIRMED,
        resolution_confidence=1.0,
        resolution_evidence_refs=("sha256:" + ("b" * 64),),
        recorded_at=now,
    )
    imported = import_fixture(context=context, fixture_name=fixture_name, now=now)
    assert imported.observation is not None
    observations = ObservationRepository(postgres_database)
    observations.save_envelope(
        envelope=imported.envelope,
        payload=loads(imported.payload_bytes.decode("utf-8")),
    )
    observations.save_observation(observation=imported.observation)
    subjects = SubjectRepository(postgres_database)
    subjects.save_subject(subject=subject)

    binding = subjects.register_observation(
        context=context,
        subject_id=subject.subject_id,
        authority=authority,
        observation_id=imported.observation.header.observation_id,
        source_subject_id=source_subject_id,
        resolution_confidence=1.0,
        evidence_refs=(imported.observation.header.observation_id,),
        recorded_at=now,
    )
    listed = subjects.list_bound_observations(
        context=context,
        subject_id=subject.subject_id,
        authority=authority,
        limit=10,
    )

    assert binding.source_subject_id == source_subject_id
    assert listed == [(binding, imported.observation)]
