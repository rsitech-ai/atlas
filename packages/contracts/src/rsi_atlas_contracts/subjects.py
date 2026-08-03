"""Canonical subject and relationship contracts for workspace research authority."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from enum import StrEnum
from hashlib import sha256
from json import dumps
from typing import Literal, Self
from unicodedata import category, normalize
from uuid import UUID

from pydantic import (
    AwareDatetime,
    ConfigDict,
    Field,
    StrictFloat,
    StrictInt,
    field_validator,
    model_validator,
)

from rsi_atlas_contracts.artifact import ArtifactCommandContext
from rsi_atlas_contracts.document_parsing import DocumentContractModel
from rsi_atlas_contracts.observations import ObservationPayloadKind

_SUBJECT_ID_PATTERN = r"^subject:[0-9a-f]{32}$"
_RELATIONSHIP_ID_PATTERN = r"^subjectrel:[0-9a-f]{64}$"
_DOCUMENT_BINDING_ID_PATTERN = r"^subjectdoc:[0-9a-f]{64}$"
_ALERT_BINDING_ID_PATTERN = r"^subjectalert:[0-9a-f]{64}$"
_OBSERVATION_BINDING_ID_PATTERN = r"^subjectobservation:[0-9a-f]{64}$"
_ALERT_ID_PATTERN = r"^alert:[0-9a-f]{64}$"
_OBSERVATION_ID_PATTERN = r"^observation:[0-9a-f]{64}$"
_SOURCE_SUBJECT_ID_PATTERN = r"^[a-z0-9][a-z0-9:_./-]{0,127}$"
_HASH_PATTERN = r"^sha256:[0-9a-f]{64}$"
_CANONICAL_ID_PATTERN = r"^canonical:[0-9a-f]{64}$"
_CHUNK_SET_ID_PATTERN = r"^chunkset:[0-9a-f]{64}$"
_PUBLICATION_ID_PATTERN = r"^publication:[0-9a-f]{64}$"
_EXTERNAL_NAMESPACE_PATTERN = r"^[a-z][a-z0-9_-]{0,31}$"
_EXTERNAL_VALUE_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,255}$"
_NETWORK_PATTERN = r"^[a-z0-9][a-z0-9._-]{0,63}$"
_EVIDENCE_REF_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,31}:[0-9a-f]{64}$")
_EVM_IDENTIFIER_PATTERN = re.compile(r"^0x[0-9a-f]{40}$")
_SOLANA_IDENTIFIER_PATTERN = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
_BITCOIN_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_./-]{15,127}$")
_UUID_JSON_PATTERN = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class SubjectType(StrEnum):
    PROTOCOL = "protocol"
    CRYPTO_ASSET = "crypto_asset"
    BLOCKCHAIN_NETWORK = "blockchain_network"
    ORGANIZATION = "organization"
    GOVERNANCE_SYSTEM = "governance_system"
    SMART_CONTRACT = "smart_contract"
    SOLANA_PROGRAM = "solana_program"
    BITCOIN_ENTITY = "bitcoin_entity"
    WALLET_OR_TREASURY = "wallet_or_treasury"
    EXCHANGE = "exchange"
    REPOSITORY = "repository"
    MARKET = "market"


class ResolutionDecision(StrEnum):
    AUTO_RESOLVED = "auto_resolved"
    ANALYST_CONFIRMED = "analyst_confirmed"
    AMBIGUOUS = "ambiguous"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"


class SubjectRelationshipType(StrEnum):
    OPERATES_ON = "operates_on"
    ISSUES = "issues"
    GOVERNED_BY = "governed_by"
    DEVELOPED_IN = "developed_in"
    DEPLOYED_AS = "deployed_as"
    CONTROLLED_BY = "controlled_by"
    AUDITED_IN = "audited_in"
    COMPETES_WITH = "competes_with"


class SubjectDocumentRole(StrEnum):
    PRIMARY = "primary"
    SUPPORTING = "supporting"
    MENTION = "mention"


class SubjectObservationAuthority(StrEnum):
    MARKET = "market"
    CHAIN = "chain"
    GOVERNANCE = "governance"
    DEVELOPMENT = "development"


def _canonical_json(payload: object) -> str:
    return dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _require_utc(value: datetime | None, *, field_name: str) -> datetime | None:
    if value is not None and (value.tzinfo is None or value.utcoffset() != timedelta(0)):
        raise ValueError(f"{field_name} must be timezone-aware UTC")
    return value


def _validate_display_text(value: str, *, field_name: str, max_length: int) -> str:
    if value != value.strip() or value != normalize("NFC", value):
        raise ValueError(f"{field_name} must be canonical display text")
    if not value or len(value) > max_length:
        raise ValueError(f"{field_name} has invalid display text length")
    if any(category(character).startswith("C") for character in value):
        raise ValueError(f"{field_name} contains unsafe display text")
    return value


def _validate_evidence_refs(value: tuple[str, ...]) -> tuple[str, ...]:
    if not value:
        raise ValueError("resolution evidence must not be empty")
    if len(value) > 64:
        raise ValueError("resolution evidence exceeds the supported limit")
    if any(_EVIDENCE_REF_PATTERN.fullmatch(reference) is None for reference in value):
        raise ValueError("resolution evidence reference is invalid")
    if len(set(value)) != len(value):
        raise ValueError("resolution evidence references must be unique")
    return value


class ExternalIdentifier(DocumentContractModel):
    namespace: str = Field(pattern=_EXTERNAL_NAMESPACE_PATTERN)
    value: str = Field(pattern=_EXTERNAL_VALUE_PATTERN)


class ChainIdentifier(DocumentContractModel):
    family: Literal["bitcoin", "evm", "solana"]
    network: str = Field(pattern=_NETWORK_PATTERN)
    identifier: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def identifier_matches_family(self) -> Self:
        if self.family == "evm" and _EVM_IDENTIFIER_PATTERN.fullmatch(self.identifier) is None:
            raise ValueError("EVM identifier must be a lowercase 20-byte address")
        if (
            self.family == "solana"
            and _SOLANA_IDENTIFIER_PATTERN.fullmatch(self.identifier) is None
        ):
            raise ValueError("Solana identifier must be canonical base58")
        if (
            self.family == "bitcoin"
            and _BITCOIN_IDENTIFIER_PATTERN.fullmatch(self.identifier) is None
        ):
            raise ValueError("Bitcoin identifier format is invalid")
        return self


class _SubjectRecordBody(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    context: ArtifactCommandContext
    subject_id: str = Field(pattern=_SUBJECT_ID_PATTERN)
    subject_type: SubjectType
    canonical_name: str = Field(min_length=1, max_length=200)
    aliases: tuple[str, ...] = Field(default=(), max_length=64)
    external_identifiers: tuple[ExternalIdentifier, ...] = Field(default=(), max_length=64)
    chain_identifiers: tuple[ChainIdentifier, ...] = Field(default=(), max_length=64)
    valid_from: AwareDatetime
    valid_to: AwareDatetime | None = None
    resolution_decision: ResolutionDecision
    resolution_confidence: StrictFloat = Field(ge=0.0, le=1.0)
    resolution_evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=64)
    recorded_at: AwareDatetime

    @field_validator("canonical_name")
    @classmethod
    def canonical_name_is_safe(cls, value: str) -> str:
        return _validate_display_text(value, field_name="canonical name", max_length=200)

    @field_validator("aliases")
    @classmethod
    def aliases_are_safe(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        validated = tuple(
            _validate_display_text(alias, field_name="alias", max_length=200) for alias in value
        )
        if len({alias.casefold() for alias in validated}) != len(validated):
            raise ValueError("aliases must be unique ignoring case")
        return validated

    @field_validator("resolution_evidence_refs")
    @classmethod
    def evidence_is_canonical(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_evidence_refs(value)

    @field_validator("valid_from", "valid_to", "recorded_at")
    @classmethod
    def timestamps_are_utc(cls, value: datetime | None, info: object) -> datetime | None:
        field_name = getattr(info, "field_name", "timestamp")
        return _require_utc(value, field_name=field_name)

    @model_validator(mode="after")
    def identity_is_unambiguous(self) -> Self:
        if self.canonical_name.casefold() in {alias.casefold() for alias in self.aliases}:
            raise ValueError("alias cannot duplicate the canonical name")
        external_keys = {
            (identifier.namespace, identifier.value) for identifier in self.external_identifiers
        }
        if len(external_keys) != len(self.external_identifiers):
            raise ValueError("external identifiers must be unique")
        chain_keys = {
            (identifier.family, identifier.network, identifier.identifier)
            for identifier in self.chain_identifiers
        }
        if len(chain_keys) != len(self.chain_identifiers):
            raise ValueError("chain identifiers must be unique")
        if self.valid_to is not None and self.valid_to < self.valid_from:
            raise ValueError("validity end cannot precede validity start")
        required_family = {
            SubjectType.SMART_CONTRACT: "evm",
            SubjectType.SOLANA_PROGRAM: "solana",
            SubjectType.BITCOIN_ENTITY: "bitcoin",
        }.get(self.subject_type)
        if required_family is not None and (
            not self.chain_identifiers
            or any(identifier.family != required_family for identifier in self.chain_identifiers)
        ):
            raise ValueError(f"chain identifier does not match subject type {self.subject_type}")
        return self


class SubjectRecord(_SubjectRecordBody):
    record_hash: str = Field(pattern=_HASH_PATTERN)

    @model_validator(mode="after")
    def hash_matches(self) -> Self:
        if self.record_hash != _subject_record_hash(self):
            raise ValueError("subject record hash does not match its canonical content")
        return self


class _SubjectRelationshipBody(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    context: ArtifactCommandContext
    source_subject_id: str = Field(pattern=_SUBJECT_ID_PATTERN)
    target_subject_id: str = Field(pattern=_SUBJECT_ID_PATTERN)
    relationship_type: SubjectRelationshipType
    valid_from: AwareDatetime
    valid_to: AwareDatetime | None = None
    resolution_confidence: StrictFloat = Field(ge=0.0, le=1.0)
    evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=64)
    recorded_at: AwareDatetime

    @field_validator("evidence_refs")
    @classmethod
    def evidence_is_canonical(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_evidence_refs(value)

    @field_validator("valid_from", "valid_to", "recorded_at")
    @classmethod
    def timestamps_are_utc(cls, value: datetime | None, info: object) -> datetime | None:
        field_name = getattr(info, "field_name", "timestamp")
        return _require_utc(value, field_name=field_name)

    @model_validator(mode="after")
    def relationship_is_valid(self) -> Self:
        if self.source_subject_id == self.target_subject_id:
            raise ValueError("a subject cannot relate to itself")
        if self.valid_to is not None and self.valid_to < self.valid_from:
            raise ValueError("relationship validity end cannot precede start")
        return self


class SubjectRelationship(_SubjectRelationshipBody):
    relationship_id: str = Field(pattern=_RELATIONSHIP_ID_PATTERN)

    @model_validator(mode="after")
    def identifier_matches(self) -> Self:
        if self.relationship_id != _subject_relationship_id(self):
            raise ValueError("subject relationship identifier does not match its canonical content")
        return self


class _SubjectDocumentBindingBody(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    context: ArtifactCommandContext
    subject_id: str = Field(pattern=_SUBJECT_ID_PATTERN)
    document_version_id: str = Field(pattern=_CANONICAL_ID_PATTERN)
    chunk_set_id: str = Field(pattern=_CHUNK_SET_ID_PATTERN)
    index_version_id: UUID
    publication_id: str = Field(pattern=_PUBLICATION_ID_PATTERN)
    title: str = Field(min_length=1, max_length=200)
    source_filename: str | None = Field(default=None, max_length=255)
    chunk_count: StrictInt = Field(ge=1, le=1_000_000)
    activated_at: AwareDatetime
    role: SubjectDocumentRole
    resolution_confidence: StrictFloat = Field(ge=0.0, le=1.0)
    evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=64)
    recorded_at: AwareDatetime

    @field_validator("title")
    @classmethod
    def title_is_safe(cls, value: str) -> str:
        return _validate_display_text(value, field_name="document title", max_length=200)

    @field_validator("source_filename")
    @classmethod
    def source_filename_is_safe(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_display_text(value, field_name="source filename", max_length=255)

    @field_validator("evidence_refs")
    @classmethod
    def evidence_is_canonical(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_evidence_refs(value)

    @field_validator("activated_at", "recorded_at")
    @classmethod
    def timestamps_are_utc(cls, value: datetime, info: object) -> datetime:
        field_name = getattr(info, "field_name", "timestamp")
        validated = _require_utc(value, field_name=field_name)
        assert validated is not None
        return validated


class SubjectDocumentBinding(_SubjectDocumentBindingBody):
    binding_id: str = Field(pattern=_DOCUMENT_BINDING_ID_PATTERN)

    @model_validator(mode="after")
    def identifier_matches(self) -> Self:
        if self.binding_id != _subject_document_binding_id(self):
            raise ValueError("subject document binding identifier does not match canonical content")
        return self


class _SubjectAlertBindingBody(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    context: ArtifactCommandContext
    subject_id: str = Field(pattern=_SUBJECT_ID_PATTERN)
    alert_id: str = Field(pattern=_ALERT_ID_PATTERN)
    source_subject_id: str = Field(pattern=_SOURCE_SUBJECT_ID_PATTERN)
    resolution_confidence: StrictFloat = Field(ge=0.0, le=1.0)
    evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=64)
    recorded_at: AwareDatetime

    @field_validator("evidence_refs")
    @classmethod
    def evidence_is_canonical(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_evidence_refs(value)

    @field_validator("recorded_at")
    @classmethod
    def recorded_at_is_utc(cls, value: datetime) -> datetime:
        validated = _require_utc(value, field_name="recorded_at")
        assert validated is not None
        return validated


class SubjectAlertBinding(_SubjectAlertBindingBody):
    binding_id: str = Field(pattern=_ALERT_BINDING_ID_PATTERN)

    @model_validator(mode="after")
    def identifier_matches(self) -> Self:
        if self.binding_id != _subject_alert_binding_id(self):
            raise ValueError("subject alert binding identifier does not match canonical content")
        return self


class _SubjectObservationBindingBody(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    context: ArtifactCommandContext
    subject_id: str = Field(pattern=_SUBJECT_ID_PATTERN)
    authority: SubjectObservationAuthority
    observation_id: str = Field(pattern=_OBSERVATION_ID_PATTERN)
    observation_type: ObservationPayloadKind
    source_subject_id: str = Field(pattern=_SOURCE_SUBJECT_ID_PATTERN)
    resolution_confidence: StrictFloat = Field(ge=0.0, le=1.0)
    evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=64)
    recorded_at: AwareDatetime

    @field_validator("evidence_refs")
    @classmethod
    def evidence_is_canonical(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_evidence_refs(value)

    @field_validator("recorded_at")
    @classmethod
    def recorded_at_is_utc(cls, value: datetime) -> datetime:
        validated = _require_utc(value, field_name="recorded_at")
        assert validated is not None
        return validated

    @model_validator(mode="after")
    def observation_type_matches_authority(self) -> Self:
        allowed = {
            SubjectObservationAuthority.MARKET: {ObservationPayloadKind.MARKET_TICK},
            SubjectObservationAuthority.CHAIN: {
                ObservationPayloadKind.BITCOIN_BLOCK,
                ObservationPayloadKind.EVM_BLOCK,
                ObservationPayloadKind.SOLANA_SLOT,
            },
            SubjectObservationAuthority.GOVERNANCE: {
                ObservationPayloadKind.GOVERNANCE_PROPOSAL,
            },
            SubjectObservationAuthority.DEVELOPMENT: {
                ObservationPayloadKind.GITHUB_RELEASE,
            },
        }
        if self.observation_type not in allowed[self.authority]:
            raise ValueError("observation type does not match subject authority")
        return self


class SubjectObservationBinding(_SubjectObservationBindingBody):
    binding_id: str = Field(pattern=_OBSERVATION_BINDING_ID_PATTERN)

    @model_validator(mode="after")
    def identifier_matches(self) -> Self:
        if self.binding_id != _subject_observation_binding_id(self):
            raise ValueError(
                "subject observation binding identifier does not match canonical content"
            )
        return self


class SubjectRegistrationRequest(DocumentContractModel):
    model_config = ConfigDict(strict=False)

    subject_uuid: UUID
    subject_type: SubjectType
    canonical_name: str = Field(min_length=1, max_length=200)
    aliases: tuple[str, ...] = Field(default=(), max_length=64)
    external_identifiers: tuple[ExternalIdentifier, ...] = Field(default=(), max_length=64)
    chain_identifiers: tuple[ChainIdentifier, ...] = Field(default=(), max_length=64)
    valid_from: AwareDatetime
    valid_to: AwareDatetime | None = None
    resolution_decision: ResolutionDecision
    resolution_confidence: StrictFloat = Field(ge=0.0, le=1.0)
    resolution_evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=64)
    recorded_at: AwareDatetime

    @model_validator(mode="before")
    @classmethod
    def require_exact_json_types(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        string_fields = (
            "subject_uuid",
            "subject_type",
            "canonical_name",
            "valid_from",
            "resolution_decision",
            "recorded_at",
        )
        if any(not isinstance(value.get(field), str) for field in string_fields):
            raise ValueError("subject registration JSON string field is invalid")
        if _UUID_JSON_PATTERN.fullmatch(str(value["subject_uuid"])) is None:
            raise ValueError("subject UUID must use canonical lowercase JSON form")
        for field in ("aliases", "external_identifiers", "chain_identifiers"):
            if field in value and not isinstance(value[field], list):
                raise ValueError("subject registration JSON collection is invalid")
        if (
            "valid_to" in value
            and value["valid_to"] is not None
            and not isinstance(value["valid_to"], str)
        ):
            raise ValueError("subject validity JSON field is invalid")
        if type(value.get("resolution_confidence")) is not float:
            raise ValueError("subject confidence must be a JSON number with decimal precision")
        if not isinstance(value.get("resolution_evidence_refs"), list):
            raise ValueError("subject evidence must be a JSON array")
        return value


class SubjectRelationshipRequest(DocumentContractModel):
    model_config = ConfigDict(strict=False)

    source_subject_id: str = Field(pattern=_SUBJECT_ID_PATTERN)
    target_subject_id: str = Field(pattern=_SUBJECT_ID_PATTERN)
    relationship_type: SubjectRelationshipType
    valid_from: AwareDatetime
    valid_to: AwareDatetime | None = None
    resolution_confidence: StrictFloat = Field(ge=0.0, le=1.0)
    evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=64)
    recorded_at: AwareDatetime

    @model_validator(mode="before")
    @classmethod
    def require_exact_json_types(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        string_fields = (
            "source_subject_id",
            "target_subject_id",
            "relationship_type",
            "valid_from",
            "recorded_at",
        )
        if any(not isinstance(value.get(field), str) for field in string_fields):
            raise ValueError("subject relationship JSON string field is invalid")
        if (
            "valid_to" in value
            and value["valid_to"] is not None
            and not isinstance(value["valid_to"], str)
        ):
            raise ValueError("subject relationship validity JSON field is invalid")
        if type(value.get("resolution_confidence")) is not float:
            raise ValueError("relationship confidence must be a JSON number with decimal precision")
        if not isinstance(value.get("evidence_refs"), list):
            raise ValueError("relationship evidence must be a JSON array")
        return value


class SubjectDocumentRegistrationRequest(DocumentContractModel):
    model_config = ConfigDict(strict=False)

    document_version_id: str = Field(pattern=_CANONICAL_ID_PATTERN)
    chunk_set_id: str = Field(pattern=_CHUNK_SET_ID_PATTERN)
    role: SubjectDocumentRole
    resolution_confidence: StrictFloat = Field(ge=0.0, le=1.0)
    evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=64)
    recorded_at: AwareDatetime

    @field_validator("evidence_refs")
    @classmethod
    def evidence_is_canonical(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_evidence_refs(value)

    @field_validator("recorded_at")
    @classmethod
    def recorded_at_is_utc(cls, value: datetime) -> datetime:
        validated = _require_utc(value, field_name="recorded_at")
        assert validated is not None
        return validated

    @model_validator(mode="before")
    @classmethod
    def require_exact_json_types(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        string_fields = ("document_version_id", "chunk_set_id", "role", "recorded_at")
        if any(not isinstance(value.get(field), str) for field in string_fields):
            raise ValueError("subject document JSON string field is invalid")
        if type(value.get("resolution_confidence")) is not float:
            raise ValueError("document confidence must be a JSON number with decimal precision")
        if not isinstance(value.get("evidence_refs"), list):
            raise ValueError("document evidence must be a JSON array")
        return value


class SubjectAlertRegistrationRequest(DocumentContractModel):
    model_config = ConfigDict(strict=False)

    alert_id: str = Field(pattern=_ALERT_ID_PATTERN)
    resolution_confidence: StrictFloat = Field(ge=0.0, le=1.0)
    evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=64)
    recorded_at: AwareDatetime

    @field_validator("evidence_refs")
    @classmethod
    def evidence_is_canonical(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_evidence_refs(value)

    @field_validator("recorded_at")
    @classmethod
    def recorded_at_is_utc(cls, value: datetime) -> datetime:
        validated = _require_utc(value, field_name="recorded_at")
        assert validated is not None
        return validated

    @model_validator(mode="before")
    @classmethod
    def require_exact_json_types(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        if any(not isinstance(value.get(field), str) for field in ("alert_id", "recorded_at")):
            raise ValueError("subject alert JSON string field is invalid")
        if type(value.get("resolution_confidence")) is not float:
            raise ValueError("alert confidence must be a JSON number with decimal precision")
        if not isinstance(value.get("evidence_refs"), list):
            raise ValueError("alert evidence must be a JSON array")
        return value


class SubjectObservationRegistrationRequest(DocumentContractModel):
    model_config = ConfigDict(strict=False)

    authority: SubjectObservationAuthority
    observation_id: str = Field(pattern=_OBSERVATION_ID_PATTERN)
    source_subject_id: str = Field(pattern=_SOURCE_SUBJECT_ID_PATTERN)
    resolution_confidence: StrictFloat = Field(ge=0.0, le=1.0)
    evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=64)
    recorded_at: AwareDatetime

    @field_validator("evidence_refs")
    @classmethod
    def evidence_is_canonical(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_evidence_refs(value)

    @field_validator("recorded_at")
    @classmethod
    def recorded_at_is_utc(cls, value: datetime) -> datetime:
        validated = _require_utc(value, field_name="recorded_at")
        assert validated is not None
        return validated

    @model_validator(mode="before")
    @classmethod
    def require_exact_json_types(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        string_fields = (
            "authority",
            "observation_id",
            "source_subject_id",
            "recorded_at",
        )
        if any(not isinstance(value.get(field), str) for field in string_fields):
            raise ValueError("subject observation JSON string field is invalid")
        if type(value.get("resolution_confidence")) is not float:
            raise ValueError("observation confidence must be a JSON number with decimal precision")
        if not isinstance(value.get("evidence_refs"), list):
            raise ValueError("observation evidence must be a JSON array")
        return value


def _subject_record_body(record: _SubjectRecordBody) -> dict[str, object]:
    return record.model_dump(mode="json", exclude={"record_hash"})


def _subject_record_hash(record: _SubjectRecordBody) -> str:
    return f"sha256:{sha256(_canonical_json(_subject_record_body(record)).encode()).hexdigest()}"


def _subject_relationship_body(relationship: _SubjectRelationshipBody) -> dict[str, object]:
    return relationship.model_dump(mode="json", exclude={"relationship_id"})


def _subject_relationship_id(relationship: _SubjectRelationshipBody) -> str:
    digest = sha256(_canonical_json(_subject_relationship_body(relationship)).encode()).hexdigest()
    return f"subjectrel:{digest}"


def _subject_document_binding_body(binding: _SubjectDocumentBindingBody) -> dict[str, object]:
    return binding.model_dump(mode="json", exclude={"binding_id"})


def _subject_document_binding_id(binding: _SubjectDocumentBindingBody) -> str:
    digest = sha256(_canonical_json(_subject_document_binding_body(binding)).encode()).hexdigest()
    return f"subjectdoc:{digest}"


def _subject_alert_binding_body(binding: _SubjectAlertBindingBody) -> dict[str, object]:
    return binding.model_dump(mode="json", exclude={"binding_id"})


def _subject_alert_binding_id(binding: _SubjectAlertBindingBody) -> str:
    digest = sha256(_canonical_json(_subject_alert_binding_body(binding)).encode()).hexdigest()
    return f"subjectalert:{digest}"


def _subject_observation_binding_body(
    binding: _SubjectObservationBindingBody,
) -> dict[str, object]:
    return binding.model_dump(mode="json", exclude={"binding_id"})


def _subject_observation_binding_id(binding: _SubjectObservationBindingBody) -> str:
    digest = sha256(
        _canonical_json(_subject_observation_binding_body(binding)).encode()
    ).hexdigest()
    return f"subjectobservation:{digest}"


def build_subject_record(
    *,
    context: ArtifactCommandContext,
    subject_uuid: UUID,
    subject_type: SubjectType,
    canonical_name: str,
    aliases: tuple[str, ...],
    external_identifiers: tuple[ExternalIdentifier, ...],
    chain_identifiers: tuple[ChainIdentifier, ...],
    valid_from: datetime,
    resolution_decision: ResolutionDecision,
    resolution_confidence: float,
    resolution_evidence_refs: tuple[str, ...],
    recorded_at: datetime,
    valid_to: datetime | None = None,
) -> SubjectRecord:
    body = _SubjectRecordBody(
        context=context,
        subject_id=f"subject:{subject_uuid.hex}",
        subject_type=subject_type,
        canonical_name=canonical_name,
        aliases=aliases,
        external_identifiers=external_identifiers,
        chain_identifiers=chain_identifiers,
        valid_from=valid_from,
        valid_to=valid_to,
        resolution_decision=resolution_decision,
        resolution_confidence=resolution_confidence,
        resolution_evidence_refs=resolution_evidence_refs,
        recorded_at=recorded_at,
    )
    return SubjectRecord.model_validate(
        {**body.model_dump(), "record_hash": _subject_record_hash(body)}
    )


def build_subject_relationship(
    *,
    context: ArtifactCommandContext,
    source_subject_id: str,
    target_subject_id: str,
    relationship_type: SubjectRelationshipType,
    valid_from: datetime,
    resolution_confidence: float,
    evidence_refs: tuple[str, ...],
    recorded_at: datetime,
    valid_to: datetime | None = None,
) -> SubjectRelationship:
    body = _SubjectRelationshipBody(
        context=context,
        source_subject_id=source_subject_id,
        target_subject_id=target_subject_id,
        relationship_type=relationship_type,
        valid_from=valid_from,
        valid_to=valid_to,
        resolution_confidence=resolution_confidence,
        evidence_refs=evidence_refs,
        recorded_at=recorded_at,
    )
    return SubjectRelationship.model_validate(
        {**body.model_dump(), "relationship_id": _subject_relationship_id(body)}
    )


def build_subject_document_binding(
    *,
    context: ArtifactCommandContext,
    subject_id: str,
    document_version_id: str,
    chunk_set_id: str,
    index_version_id: UUID,
    publication_id: str,
    title: str,
    source_filename: str | None,
    chunk_count: int,
    activated_at: datetime,
    role: SubjectDocumentRole,
    resolution_confidence: float,
    evidence_refs: tuple[str, ...],
    recorded_at: datetime,
) -> SubjectDocumentBinding:
    body = _SubjectDocumentBindingBody(
        context=context,
        subject_id=subject_id,
        document_version_id=document_version_id,
        chunk_set_id=chunk_set_id,
        index_version_id=index_version_id,
        publication_id=publication_id,
        title=title,
        source_filename=source_filename,
        chunk_count=chunk_count,
        activated_at=activated_at,
        role=role,
        resolution_confidence=resolution_confidence,
        evidence_refs=evidence_refs,
        recorded_at=recorded_at,
    )
    return SubjectDocumentBinding.model_validate(
        {**body.model_dump(), "binding_id": _subject_document_binding_id(body)}
    )


def build_subject_alert_binding(
    *,
    context: ArtifactCommandContext,
    subject_id: str,
    alert_id: str,
    source_subject_id: str,
    resolution_confidence: float,
    evidence_refs: tuple[str, ...],
    recorded_at: datetime,
) -> SubjectAlertBinding:
    body = _SubjectAlertBindingBody(
        context=context,
        subject_id=subject_id,
        alert_id=alert_id,
        source_subject_id=source_subject_id,
        resolution_confidence=resolution_confidence,
        evidence_refs=evidence_refs,
        recorded_at=recorded_at,
    )
    return SubjectAlertBinding.model_validate(
        {**body.model_dump(), "binding_id": _subject_alert_binding_id(body)}
    )


def build_subject_observation_binding(
    *,
    context: ArtifactCommandContext,
    subject_id: str,
    authority: SubjectObservationAuthority,
    observation_id: str,
    observation_type: ObservationPayloadKind,
    source_subject_id: str,
    resolution_confidence: float,
    evidence_refs: tuple[str, ...],
    recorded_at: datetime,
) -> SubjectObservationBinding:
    body = _SubjectObservationBindingBody(
        context=context,
        subject_id=subject_id,
        authority=authority,
        observation_id=observation_id,
        observation_type=observation_type,
        source_subject_id=source_subject_id,
        resolution_confidence=resolution_confidence,
        evidence_refs=evidence_refs,
        recorded_at=recorded_at,
    )
    return SubjectObservationBinding.model_validate(
        {**body.model_dump(), "binding_id": _subject_observation_binding_id(body)}
    )


__all__ = [
    "ChainIdentifier",
    "ExternalIdentifier",
    "ResolutionDecision",
    "SubjectAlertBinding",
    "SubjectAlertRegistrationRequest",
    "SubjectDocumentBinding",
    "SubjectDocumentRegistrationRequest",
    "SubjectDocumentRole",
    "SubjectObservationAuthority",
    "SubjectObservationBinding",
    "SubjectObservationRegistrationRequest",
    "SubjectRecord",
    "SubjectRegistrationRequest",
    "SubjectRelationship",
    "SubjectRelationshipRequest",
    "SubjectRelationshipType",
    "SubjectType",
    "build_subject_alert_binding",
    "build_subject_document_binding",
    "build_subject_observation_binding",
    "build_subject_record",
    "build_subject_relationship",
]
