"""Closed-registry deterministic calculations using exact decimal arithmetic."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal, DivisionByZero, InvalidOperation, localcontext
from hashlib import sha256

from rsi_atlas_contracts import (
    CalculationInput,
    CalculationManifest,
    CalculationOperation,
    CalculationTestStatus,
    calculation_reproducibility_hash,
)

IMPLEMENTATION_VERSION = "rsi-atlas-calculations/1.0.0"
EXECUTION_ENVIRONMENT = "python-decimal:precision=80;rounding=ROUND_HALF_EVEN"
FORMULAS = {
    CalculationOperation.SUM: "sum(inputs)",
    CalculationOperation.DIFFERENCE: "minuend - subtrahend",
    CalculationOperation.RATIO: "numerator / denominator",
    CalculationOperation.PERCENT_CHANGE: "((current - previous) / previous) * 100",
}
AUTOMATED_DEVELOPMENT_QUALIFICATION_HASH = sha256(
    b"rsi-atlas-calculations/1.0.0|closed-registry|automated-development-tests-v1"
).hexdigest()


class CalculationError(ValueError):
    """Raised when a deterministic calculation cannot be executed or reproduced."""


def _canonical_decimal(value: Decimal) -> str:
    if not value.is_finite():
        raise CalculationError("calculation output must be finite")
    if value.is_zero():
        return "0"
    rendered = format(value, "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered


class DeterministicCalculator:
    """Execute only reviewed formula implementations and freeze their complete lineage."""

    def __init__(self, *, qualification_hash: str) -> None:
        if len(qualification_hash) != 64 or any(
            c not in "0123456789abcdef" for c in qualification_hash
        ):
            raise CalculationError("qualification_hash must be lowercase SHA-256")
        self._qualification_hash = qualification_hash

    def execute(
        self,
        *,
        operation: CalculationOperation,
        inputs: tuple[CalculationInput, ...],
        as_of: datetime,
        recorded_at: datetime | None = None,
    ) -> CalculationManifest:
        offset = as_of.utcoffset()
        if as_of.tzinfo is None or offset is None or offset.total_seconds() != 0:
            raise CalculationError("as_of must be timezone-aware UTC")
        if any(item.observed_at > as_of for item in inputs):
            raise CalculationError("calculation input is after calculation cutoff")
        if len({item.input_id for item in inputs}) != len(inputs):
            raise CalculationError("calculation inputs must be unique")

        output, output_unit = self._calculate(operation=operation, inputs=inputs)
        output_value = _canonical_decimal(output)
        formula = FORMULAS[operation]
        reproducibility_hash = calculation_reproducibility_hash(
            operation=operation,
            formula=formula,
            implementation_version=IMPLEMENTATION_VERSION,
            inputs=inputs,
            parameters=(),
            output_value=output_value,
            output_unit=output_unit,
            as_of=as_of,
            execution_environment=EXECUTION_ENVIRONMENT,
            qualification_hash=self._qualification_hash,
        )
        return CalculationManifest(
            calculation_id=f"calculation:{reproducibility_hash}",
            operation=operation,
            formula=formula,
            implementation_version=IMPLEMENTATION_VERSION,
            inputs=inputs,
            parameters=(),
            output_value=output_value,
            output_unit=output_unit,
            as_of=as_of,
            execution_environment=EXECUTION_ENVIRONMENT,
            test_status=CalculationTestStatus.QUALIFIED,
            qualification_hash=self._qualification_hash,
            reproducibility_hash=reproducibility_hash,
            recorded_at=recorded_at or datetime.now(UTC),
        )

    def revalidate(self, manifest: CalculationManifest) -> CalculationManifest:
        frozen = CalculationManifest.model_validate_json(manifest.model_dump_json())
        if frozen.qualification_hash != self._qualification_hash:
            raise CalculationError("manifest qualification hash is not active")
        reproduced = self.execute(
            operation=frozen.operation,
            inputs=frozen.inputs,
            as_of=frozen.as_of,
            recorded_at=frozen.recorded_at,
        )
        if reproduced != frozen:
            raise CalculationError("calculation manifest does not reproduce exactly")
        return frozen

    @staticmethod
    def _calculate(
        *, operation: CalculationOperation, inputs: tuple[CalculationInput, ...]
    ) -> tuple[Decimal, str]:
        values = tuple(Decimal(item.value) for item in inputs)
        units = {item.unit for item in inputs}
        try:
            with localcontext() as context:
                context.prec = 80
                if operation is CalculationOperation.SUM:
                    DeterministicCalculator._require_count(inputs, minimum=1)
                    DeterministicCalculator._require_same_unit(units)
                    return sum(values, Decimal(0)), inputs[0].unit
                if operation is CalculationOperation.DIFFERENCE:
                    DeterministicCalculator._require_count(inputs, exact=2)
                    DeterministicCalculator._require_same_unit(units)
                    return values[0] - values[1], inputs[0].unit
                if operation is CalculationOperation.RATIO:
                    DeterministicCalculator._require_count(inputs, exact=2)
                    DeterministicCalculator._require_same_unit(units)
                    if values[1].is_zero():
                        raise CalculationError("denominator cannot be zero")
                    return values[0] / values[1], "ratio"
                if operation is CalculationOperation.PERCENT_CHANGE:
                    DeterministicCalculator._require_count(inputs, exact=2)
                    DeterministicCalculator._require_same_unit(units)
                    if values[0].is_zero():
                        raise CalculationError("denominator cannot be zero")
                    return ((values[1] - values[0]) / values[0]) * Decimal(100), "percent"
        except (DivisionByZero, InvalidOperation) as error:
            raise CalculationError("decimal calculation failed") from error
        raise CalculationError(f"unsupported calculation operation: {operation}")

    @staticmethod
    def _require_count(
        inputs: tuple[CalculationInput, ...],
        *,
        exact: int | None = None,
        minimum: int | None = None,
    ) -> None:
        if exact is not None and len(inputs) != exact:
            raise CalculationError(f"calculation requires exactly {exact} inputs")
        if minimum is not None and len(inputs) < minimum:
            raise CalculationError(f"calculation requires at least {minimum} input")

    @staticmethod
    def _require_same_unit(units: set[str]) -> None:
        if len(units) != 1:
            raise CalculationError("calculation inputs must use the same unit")
