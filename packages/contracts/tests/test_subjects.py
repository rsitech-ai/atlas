from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from pydantic import ValidationError
from rsi_atlas_contracts import (
    ArtifactCommandContext,
    ChainIdentifier,
    ExternalIdentifier,
    ObservationPayloadKind,
    ResolutionDecision,
    SubjectAlertBinding,
    SubjectDocumentBinding,
    SubjectDocumentRole,
    SubjectObservationAuthority,
    SubjectObservationBinding,
    SubjectRecord,
    SubjectRelationshipType,
    SubjectType,
    build_subject_alert_binding,
    build_subject_document_binding,
    build_subject_observation_binding,
    build_subject_record,
    build_subject_relationship,
)

NOW = datetime(2026, 8, 3, 18, 0, tzinfo=UTC)
CONTEXT = ArtifactCommandContext(
    tenant_id=UUID("11111111-1111-4111-8111-111111111111"),
    workspace_id=UUID("22222222-2222-4222-8222-222222222222"),
    actor_id=UUID("33333333-3333-4333-8333-333333333333"),
    trace_id=UUID("44444444-4444-4444-8444-444444444444"),
)


def test_build_subject_record_preserves_canonical_identity_evidence() -> None:
    record = build_subject_record(
        context=CONTEXT,
        subject_uuid=UUID("55555555-5555-4555-8555-555555555555"),
        subject_type=SubjectType.PROTOCOL,
        canonical_name="Uniswap",
        aliases=("UNI Protocol",),
        external_identifiers=(ExternalIdentifier(namespace="coingecko", value="uniswap"),),
        chain_identifiers=(
            ChainIdentifier(
                family="evm",
                network="ethereum-mainnet",
                identifier="0x1111111111111111111111111111111111111111",
            ),
        ),
        valid_from=NOW,
        resolution_decision=ResolutionDecision.ANALYST_CONFIRMED,
        resolution_confidence=1.0,
        resolution_evidence_refs=("sha256:" + ("a" * 64),),
        recorded_at=NOW,
    )

    assert record.subject_id == "subject:55555555555545558555555555555555"
    assert record.record_hash == record.model_dump()["record_hash"]
    assert record.aliases == ("UNI Protocol",)
    assert record.chain_identifiers[0].family == "evm"


@pytest.mark.parametrize(
    ("updates", "message"),
    [
        ({"aliases": ("UNI", "uni")}, "aliases"),
        ({"aliases": ("Uniswap",)}, "canonical name"),
        ({"canonical_name": " unsafe"}, "display text"),
        ({"valid_to": NOW - timedelta(seconds=1)}, "validity"),
        ({"resolution_evidence_refs": ()}, "evidence"),
    ],
)
def test_subject_record_rejects_ambiguous_or_unsafe_identity(
    updates: dict[str, object], message: str
) -> None:
    arguments: dict[str, object] = {
        "context": CONTEXT,
        "subject_uuid": UUID("55555555-5555-4555-8555-555555555555"),
        "subject_type": SubjectType.PROTOCOL,
        "canonical_name": "Uniswap",
        "aliases": ("UNI",),
        "external_identifiers": (),
        "chain_identifiers": (),
        "valid_from": NOW,
        "valid_to": None,
        "resolution_decision": ResolutionDecision.AUTO_RESOLVED,
        "resolution_confidence": 0.95,
        "resolution_evidence_refs": ("documentversion:" + ("b" * 64),),
        "recorded_at": NOW,
    }
    arguments.update(updates)
    with pytest.raises(ValidationError, match=message):
        build_subject_record(**arguments)  # type: ignore[arg-type]


def test_chain_identifier_rejects_invalid_or_type_incompatible_identity() -> None:
    with pytest.raises(ValidationError, match="EVM"):
        ChainIdentifier(family="evm", network="ethereum-mainnet", identifier="0xABC")

    with pytest.raises(ValidationError, match="subject type"):
        build_subject_record(
            context=CONTEXT,
            subject_uuid=UUID("55555555-5555-4555-8555-555555555555"),
            subject_type=SubjectType.SOLANA_PROGRAM,
            canonical_name="Program",
            aliases=(),
            external_identifiers=(),
            chain_identifiers=(
                ChainIdentifier(
                    family="evm",
                    network="ethereum-mainnet",
                    identifier="0x1111111111111111111111111111111111111111",
                ),
            ),
            valid_from=NOW,
            resolution_decision=ResolutionDecision.AUTO_RESOLVED,
            resolution_confidence=0.95,
            resolution_evidence_refs=("sha256:" + ("a" * 64),),
            recorded_at=NOW,
        )


def test_relationship_is_evidenced_content_addressed_and_not_self_referential() -> None:
    relationship = build_subject_relationship(
        context=CONTEXT,
        source_subject_id="subject:" + ("1" * 32),
        target_subject_id="subject:" + ("2" * 32),
        relationship_type=SubjectRelationshipType.GOVERNED_BY,
        valid_from=NOW,
        resolution_confidence=0.9,
        evidence_refs=("observation:" + ("c" * 64),),
        recorded_at=NOW,
    )

    assert relationship.relationship_id.startswith("subjectrel:")
    assert len(relationship.relationship_id) == len("subjectrel:") + 64

    with pytest.raises(ValidationError, match="itself"):
        build_subject_relationship(
            context=CONTEXT,
            source_subject_id="subject:" + ("1" * 32),
            target_subject_id="subject:" + ("1" * 32),
            relationship_type=SubjectRelationshipType.GOVERNED_BY,
            valid_from=NOW,
            resolution_confidence=0.9,
            evidence_refs=("observation:" + ("c" * 64),),
            recorded_at=NOW,
        )


def test_subject_record_rejects_hash_tampering_and_unknown_fields() -> None:
    record = build_subject_record(
        context=CONTEXT,
        subject_uuid=UUID("55555555-5555-4555-8555-555555555555"),
        subject_type=SubjectType.PROTOCOL,
        canonical_name="Uniswap",
        aliases=("UNI",),
        external_identifiers=(),
        chain_identifiers=(),
        valid_from=NOW,
        resolution_decision=ResolutionDecision.ANALYST_CONFIRMED,
        resolution_confidence=1.0,
        resolution_evidence_refs=("sha256:" + ("a" * 64),),
        recorded_at=NOW,
    )
    payload = record.model_dump()
    payload["canonical_name"] = "Tampered"
    with pytest.raises(ValidationError, match="hash"):
        SubjectRecord.model_validate(payload)

    payload = record.model_dump()
    payload["unexpected"] = True
    with pytest.raises(ValidationError, match="Extra inputs"):
        SubjectRecord.model_validate(payload)


def test_subject_document_binding_freezes_exact_active_publication() -> None:
    binding = build_subject_document_binding(
        context=CONTEXT,
        subject_id="subject:" + ("5" * 32),
        document_version_id="canonical:" + ("a" * 64),
        chunk_set_id="chunkset:" + ("b" * 64),
        index_version_id=UUID("66666666-6666-4666-8666-666666666666"),
        publication_id="publication:" + ("c" * 64),
        title="Uniswap governance.pdf",
        source_filename="Uniswap governance.pdf",
        chunk_count=12,
        activated_at=NOW,
        role=SubjectDocumentRole.PRIMARY,
        resolution_confidence=1.0,
        evidence_refs=("sha256:" + ("d" * 64),),
        recorded_at=NOW,
    )

    assert binding.binding_id.startswith("subjectdoc:")
    assert binding.document_version_id == "canonical:" + ("a" * 64)
    assert binding.role is SubjectDocumentRole.PRIMARY

    tampered = binding.model_dump()
    tampered["chunk_count"] = 13
    with pytest.raises(ValidationError, match="identifier"):
        SubjectDocumentBinding.model_validate(tampered)


@pytest.mark.parametrize(
    "updates",
    [
        {"title": " unsafe"},
        {"chunk_count": 0},
        {"activated_at": NOW.replace(tzinfo=None)},
        {"evidence_refs": ()},
    ],
)
def test_subject_document_binding_rejects_untrusted_projection(
    updates: dict[str, object],
) -> None:
    arguments: dict[str, object] = {
        "context": CONTEXT,
        "subject_id": "subject:" + ("5" * 32),
        "document_version_id": "canonical:" + ("a" * 64),
        "chunk_set_id": "chunkset:" + ("b" * 64),
        "index_version_id": UUID("66666666-6666-4666-8666-666666666666"),
        "publication_id": "publication:" + ("c" * 64),
        "title": "Uniswap governance.pdf",
        "source_filename": "Uniswap governance.pdf",
        "chunk_count": 12,
        "activated_at": NOW,
        "role": SubjectDocumentRole.PRIMARY,
        "resolution_confidence": 1.0,
        "evidence_refs": ("sha256:" + ("d" * 64),),
        "recorded_at": NOW,
    }
    arguments.update(updates)
    with pytest.raises(ValidationError):
        build_subject_document_binding(**arguments)  # type: ignore[arg-type]


def test_subject_alert_binding_freezes_canonical_and_source_authority() -> None:
    binding = build_subject_alert_binding(
        context=CONTEXT,
        subject_id="subject:" + ("5" * 32),
        alert_id="alert:" + ("a" * 64),
        source_subject_id="instrument:btc-usd",
        resolution_confidence=1.0,
        evidence_refs=("observation:" + ("b" * 64),),
        recorded_at=NOW,
    )

    assert binding.binding_id.startswith("subjectalert:")
    assert binding.subject_id == "subject:" + ("5" * 32)
    assert binding.source_subject_id == "instrument:btc-usd"

    tampered = binding.model_dump()
    tampered["source_subject_id"] = "instrument:eth-usd"
    with pytest.raises(ValidationError, match="identifier"):
        SubjectAlertBinding.model_validate(tampered)


def test_subject_observation_binding_freezes_category_and_source_authority() -> None:
    binding = build_subject_observation_binding(
        context=CONTEXT,
        subject_id="subject:" + ("5" * 32),
        authority=SubjectObservationAuthority.MARKET,
        observation_id="observation:" + ("a" * 64),
        observation_type=ObservationPayloadKind.MARKET_TICK,
        source_subject_id="instrument:btc-usd",
        resolution_confidence=1.0,
        evidence_refs=("observation:" + ("a" * 64),),
        recorded_at=NOW,
    )

    assert binding.binding_id.startswith("subjectobservation:")
    assert binding.authority is SubjectObservationAuthority.MARKET
    assert binding.source_subject_id == "instrument:btc-usd"

    tampered = binding.model_dump()
    tampered["source_subject_id"] = "instrument:eth-usd"
    with pytest.raises(ValidationError, match="identifier"):
        SubjectObservationBinding.model_validate(tampered)


@pytest.mark.parametrize(
    ("authority", "observation_type", "source_subject_id"),
    [
        (
            SubjectObservationAuthority.GOVERNANCE,
            ObservationPayloadKind.GOVERNANCE_PROPOSAL,
            "protocol:uniswap",
        ),
        (
            SubjectObservationAuthority.DEVELOPMENT,
            ObservationPayloadKind.GITHUB_RELEASE,
            "repo:rsi/atlas",
        ),
    ],
)
def test_subject_observation_binding_accepts_governance_and_development_authority(
    authority: SubjectObservationAuthority,
    observation_type: ObservationPayloadKind,
    source_subject_id: str,
) -> None:
    binding = build_subject_observation_binding(
        context=CONTEXT,
        subject_id="subject:" + ("5" * 32),
        authority=authority,
        observation_id="observation:" + ("a" * 64),
        observation_type=observation_type,
        source_subject_id=source_subject_id,
        resolution_confidence=1.0,
        evidence_refs=("observation:" + ("a" * 64),),
        recorded_at=NOW,
    )

    assert binding.authority is authority
    assert binding.observation_type is observation_type


@pytest.mark.parametrize(
    ("authority", "observation_type"),
    [
        (SubjectObservationAuthority.MARKET, ObservationPayloadKind.EVM_BLOCK),
        (SubjectObservationAuthority.CHAIN, ObservationPayloadKind.MARKET_TICK),
        (SubjectObservationAuthority.CHAIN, ObservationPayloadKind.GOVERNANCE_PROPOSAL),
        (SubjectObservationAuthority.GOVERNANCE, ObservationPayloadKind.GITHUB_RELEASE),
        (SubjectObservationAuthority.DEVELOPMENT, ObservationPayloadKind.GOVERNANCE_PROPOSAL),
    ],
)
def test_subject_observation_binding_rejects_category_type_drift(
    authority: SubjectObservationAuthority,
    observation_type: ObservationPayloadKind,
) -> None:
    with pytest.raises(ValidationError, match="authority"):
        build_subject_observation_binding(
            context=CONTEXT,
            subject_id="subject:" + ("5" * 32),
            authority=authority,
            observation_id="observation:" + ("a" * 64),
            observation_type=observation_type,
            source_subject_id="instrument:btc-usd",
            resolution_confidence=1.0,
            evidence_refs=("observation:" + ("a" * 64),),
            recorded_at=NOW,
        )
