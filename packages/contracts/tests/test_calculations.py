"""Deterministic calculation evidence contract tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from rsi_atlas_contracts import (
    CalculationInput,
    CalculationOperation,
    calculation_input_id,
)
from rsi_atlas_research import CalculationError, DeterministicCalculator

NOW = datetime(2026, 8, 3, 12, 0, tzinfo=UTC)
SOURCE_HASH = "a" * 64
QUALIFICATION_HASH = "b" * 64


def _input(*, source_ref: str, value: str, unit: str, observed_at: datetime = NOW):
    input_id = calculation_input_id(
        source_ref=source_ref,
        source_hash=SOURCE_HASH,
        value=value,
        unit=unit,
        observed_at=observed_at,
    )
    return CalculationInput(
        input_id=input_id,
        source_ref=source_ref,
        source_hash=SOURCE_HASH,
        value=value,
        unit=unit,
        observed_at=observed_at,
    )


def test_percent_change_is_exact_reproducible_evidence() -> None:
    calculator = DeterministicCalculator(qualification_hash=QUALIFICATION_HASH)
    manifest = calculator.execute(
        operation=CalculationOperation.PERCENT_CHANGE,
        inputs=(
            _input(source_ref="observation:supply:previous", value="80", unit="token"),
            _input(source_ref="observation:supply:current", value="100", unit="token"),
        ),
        as_of=NOW,
    )

    assert manifest.formula == "((current - previous) / previous) * 100"
    assert manifest.parameters == ()
    assert manifest.output_value == "25"
    assert manifest.output_unit == "percent"
    assert manifest.calculation_id == f"calculation:{manifest.reproducibility_hash}"
    assert calculator.revalidate(manifest) == manifest


def test_revalidation_rejects_tampered_output() -> None:
    calculator = DeterministicCalculator(qualification_hash=QUALIFICATION_HASH)
    manifest = calculator.execute(
        operation=CalculationOperation.RATIO,
        inputs=(
            _input(source_ref="observation:treasury", value="12", unit="usd"),
            _input(source_ref="observation:burn", value="4", unit="usd"),
        ),
        as_of=NOW,
    )

    with pytest.raises(ValidationError, match="reproducibility_hash"):
        manifest.model_copy(update={"output_value": "4"}).model_validate(
            manifest.model_copy(update={"output_value": "4"}).model_dump()
        )


def test_calculation_rejects_observations_after_cutoff() -> None:
    calculator = DeterministicCalculator(qualification_hash=QUALIFICATION_HASH)

    with pytest.raises(CalculationError, match="after calculation cutoff"):
        calculator.execute(
            operation=CalculationOperation.SUM,
            inputs=(
                _input(
                    source_ref="observation:future",
                    value="1",
                    unit="usd",
                    observed_at=NOW + timedelta(seconds=1),
                ),
            ),
            as_of=NOW,
        )


def test_calculation_rejects_incompatible_units() -> None:
    calculator = DeterministicCalculator(qualification_hash=QUALIFICATION_HASH)

    with pytest.raises(CalculationError, match="same unit"):
        calculator.execute(
            operation=CalculationOperation.SUM,
            inputs=(
                _input(source_ref="observation:usd", value="1", unit="usd"),
                _input(source_ref="observation:token", value="2", unit="token"),
            ),
            as_of=NOW,
        )


def test_ratio_rejects_zero_denominator() -> None:
    calculator = DeterministicCalculator(qualification_hash=QUALIFICATION_HASH)

    with pytest.raises(CalculationError, match="denominator cannot be zero"):
        calculator.execute(
            operation=CalculationOperation.RATIO,
            inputs=(
                _input(source_ref="observation:numerator", value="1", unit="usd"),
                _input(source_ref="observation:denominator", value="0", unit="usd"),
            ),
            as_of=NOW,
        )


def test_input_rejects_noncanonical_decimal_and_naive_time() -> None:
    with pytest.raises(ValidationError, match="value"):
        _input(source_ref="observation:value", value="1.0", unit="usd")

    naive = NOW.replace(tzinfo=None)
    with pytest.raises(ValidationError, match="observed_at must be timezone-aware UTC"):
        _input(source_ref="observation:value", value="1", unit="usd", observed_at=naive)
