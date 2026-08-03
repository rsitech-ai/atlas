"""Strict read projection contracts for the native Command Center."""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import StrEnum
from typing import Literal, Self
from unicodedata import category

from pydantic import AwareDatetime, Field, StrictBool, StrictInt, field_validator, model_validator

from rsi_atlas_contracts.artifact import ArtifactCommandContext
from rsi_atlas_contracts.document_parsing import DocumentContractModel


class OverviewDataState(StrEnum):
    AVAILABLE = "available"
    EMPTY = "empty"
    DEVELOPMENT_ONLY = "development_only"
    UNAVAILABLE = "unavailable"


def _require_utc(value: datetime | None, *, field_name: str) -> datetime | None:
    if value is not None and (value.tzinfo is None or value.utcoffset() != timedelta(0)):
        raise ValueError(f"{field_name} must be timezone-aware UTC")
    return value


def _validate_count_state(
    *,
    state: OverviewDataState,
    visible_count: int,
    has_more: bool,
    counts: tuple[int, ...],
    latest: datetime | None,
) -> None:
    if state not in {OverviewDataState.AVAILABLE, OverviewDataState.EMPTY}:
        raise ValueError("count overview state must be available or empty")
    if sum(counts) != visible_count:
        raise ValueError("overview category counts must equal visible_count")
    if state is OverviewDataState.EMPTY and (visible_count != 0 or has_more or latest is not None):
        raise ValueError("empty overview must have zero counts and no latest timestamp")
    if state is OverviewDataState.AVAILABLE and (visible_count == 0 or latest is None):
        raise ValueError("available overview requires evidence and a latest timestamp")
    if has_more and visible_count != 200:
        raise ValueError("truncated overview requires a full visible window")


class WorkflowOverview(DocumentContractModel):
    state: OverviewDataState
    visible_count: StrictInt = Field(ge=0, le=200)
    has_more: StrictBool
    in_progress: StrictInt = Field(ge=0)
    awaiting_review: StrictInt = Field(ge=0)
    completed: StrictInt = Field(ge=0)
    failed: StrictInt = Field(ge=0)
    latest_updated_at: datetime | None

    @field_validator("latest_updated_at")
    @classmethod
    def utc_latest(cls, value: datetime | None) -> datetime | None:
        return _require_utc(value, field_name="latest_updated_at")

    @model_validator(mode="after")
    def consistent_counts(self) -> Self:
        _validate_count_state(
            state=self.state,
            visible_count=self.visible_count,
            has_more=self.has_more,
            counts=(self.in_progress, self.awaiting_review, self.completed, self.failed),
            latest=self.latest_updated_at,
        )
        return self


class SourceOverview(DocumentContractModel):
    state: OverviewDataState
    visible_count: StrictInt = Field(ge=0, le=200)
    has_more: StrictBool
    healthy: StrictInt = Field(ge=0)
    degraded: StrictInt = Field(ge=0)
    stale: StrictInt = Field(ge=0)
    unavailable: StrictInt = Field(ge=0)
    latest_collected_at: datetime | None

    @field_validator("latest_collected_at")
    @classmethod
    def utc_latest(cls, value: datetime | None) -> datetime | None:
        return _require_utc(value, field_name="latest_collected_at")

    @model_validator(mode="after")
    def consistent_counts(self) -> Self:
        _validate_count_state(
            state=self.state,
            visible_count=self.visible_count,
            has_more=self.has_more,
            counts=(self.healthy, self.degraded, self.stale, self.unavailable),
            latest=self.latest_collected_at,
        )
        return self


class AlertOverview(DocumentContractModel):
    state: OverviewDataState
    visible_count: StrictInt = Field(ge=0, le=200)
    has_more: StrictBool
    open: StrictInt = Field(ge=0)
    resolved: StrictInt = Field(ge=0)
    critical_open: StrictInt = Field(ge=0)
    awaiting_review: StrictInt = Field(ge=0)
    latest_detected_at: datetime | None

    @field_validator("latest_detected_at")
    @classmethod
    def utc_latest(cls, value: datetime | None) -> datetime | None:
        return _require_utc(value, field_name="latest_detected_at")

    @model_validator(mode="after")
    def consistent_counts(self) -> Self:
        _validate_count_state(
            state=self.state,
            visible_count=self.visible_count,
            has_more=self.has_more,
            counts=(self.open, self.resolved),
            latest=self.latest_detected_at,
        )
        if self.critical_open > self.open or self.awaiting_review > self.open:
            raise ValueError("alert subsets cannot exceed open alerts")
        return self


class RegressionOverview(DocumentContractModel):
    state: OverviewDataState
    passing_checks: StrictInt | None = Field(default=None, ge=0)
    failing_checks: StrictInt | None = Field(default=None, ge=0)
    latest_completed_at: datetime | None
    summary: str = Field(min_length=1, max_length=240)

    @field_validator("latest_completed_at")
    @classmethod
    def utc_latest(cls, value: datetime | None) -> datetime | None:
        return _require_utc(value, field_name="latest_completed_at")

    @field_validator("summary")
    @classmethod
    def safe_summary(cls, value: str) -> str:
        if value != value.strip() or any(category(char).startswith("C") for char in value):
            raise ValueError("regression summary is invalid")
        return value

    @model_validator(mode="after")
    def complete_evidence(self) -> Self:
        if self.state is OverviewDataState.UNAVAILABLE:
            if any(
                value is not None
                for value in (self.passing_checks, self.failing_checks, self.latest_completed_at)
            ):
                raise ValueError("unavailable regression state cannot carry run evidence")
            return self
        if self.state not in {OverviewDataState.AVAILABLE, OverviewDataState.DEVELOPMENT_ONLY}:
            raise ValueError("regression state is invalid")
        if (
            self.passing_checks is None
            or self.failing_checks is None
            or self.latest_completed_at is None
        ):
            raise ValueError("regression run evidence is incomplete")
        return self


class CommandCenterOverview(DocumentContractModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    context: ArtifactCommandContext
    generated_at: AwareDatetime
    workflows: WorkflowOverview
    sources: SourceOverview
    alerts: AlertOverview
    regressions: RegressionOverview

    @field_validator("generated_at")
    @classmethod
    def utc_generated(cls, value: datetime) -> datetime:
        validated = _require_utc(value, field_name="generated_at")
        assert validated is not None
        return validated


__all__ = [
    "AlertOverview",
    "CommandCenterOverview",
    "OverviewDataState",
    "RegressionOverview",
    "SourceOverview",
    "WorkflowOverview",
]
