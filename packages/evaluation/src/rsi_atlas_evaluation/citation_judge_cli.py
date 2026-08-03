"""Read-only command runner for frozen citation judge calibration inputs."""

from __future__ import annotations

from argparse import ArgumentParser
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from rsi_atlas_evaluation.citation_judge_calibration import (
    evaluate_citation_judge_calibration,
    load_citation_judge_calibration_dataset,
    load_citation_judge_predictions,
)


def _parser() -> ArgumentParser:
    parser = ArgumentParser(description="Evaluate frozen citation judge predictions offline")
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--predictions", required=True, type=Path)
    parser.add_argument("--evaluated-at", required=True)
    parser.add_argument("--deterministic-failures", type=int, default=0)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    evaluated_at = datetime.fromisoformat(str(args.evaluated_at).replace("Z", "+00:00"))
    dataset = load_citation_judge_calibration_dataset(args.dataset)
    predictions = load_citation_judge_predictions(args.predictions)
    result = evaluate_citation_judge_calibration(
        dataset=dataset,
        predictions=predictions,
        deterministic_failure_count=args.deterministic_failures,
        evaluated_at=evaluated_at,
    )
    print(result.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised through project script
    raise SystemExit(main())


__all__ = ["main"]
