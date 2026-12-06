"""Run the frozen Stage 9.4 H1 Validation and six walk-forward folds."""
from __future__ import annotations

import argparse
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from src.backtesting.h1_backtest import run_h1_validation_backtest
from src.backtesting.research_dataset import load_frozen_research_dataset

VALIDATION_START_MS = 1_764_979_200_000
VALIDATION_END_MS = 1_780_704_000_000
FOLD_BOUNDARIES_MS = (
    1_764_979_200_000,
    1_767_657_600_000,
    1_770_336_000_000,
    1_772_755_200_000,
    1_775_433_600_000,
    1_778_025_600_000,
    1_780_704_000_000,
)


def build_validation_report(
    archive_path: str | Path, *, code_revision: str,
) -> dict[str, Any]:
    """Run full Validation plus the six pre-registered monthly folds."""
    if not isinstance(code_revision, str) or not code_revision.strip():
        raise ValueError("code_revision must be a non-empty source revision")
    dataset = load_frozen_research_dataset(archive_path)
    full = run_h1_validation_backtest(
        dataset,
        code_revision=code_revision,
        evaluation_start_ms=VALIDATION_START_MS,
        evaluation_end_ms=VALIDATION_END_MS,
    )
    folds: list[dict[str, Any]] = []
    for index, (start, end) in enumerate(
        zip(FOLD_BOUNDARIES_MS[:-1], FOLD_BOUNDARIES_MS[1:], strict=True),
        start=1,
    ):
        result = run_h1_validation_backtest(
            dataset,
            code_revision=code_revision,
            evaluation_start_ms=start,
            evaluation_end_ms=end,
        )
        expectancy = result["net_expectancy_per_completed_trade"]
        folds.append({
            "fold_id": f"WF-{index}",
            "evaluation_start_ms": start,
            "evaluation_end_ms_exclusive": end,
            "completed_trades": result["completed_trades"],
            "net_pnl": result["net_pnl"],
            "net_return": result["net_return"],
            "net_expectancy_per_completed_trade": expectancy,
            "max_drawdown": result["max_drawdown"],
            "profit_factor": result["profit_factor"],
            "profit_factor_status": result["profit_factor_status"],
            "positive_expectancy": (
                expectancy is not None and Decimal(str(expectancy)) > 0
            ),
            "result": result,
        })

    positive_folds = sum(bool(item["positive_expectancy"]) for item in folds)
    full_expectancy = full["net_expectancy_per_completed_trade"]
    validation_reasons: list[str] = []
    if full_expectancy is None or Decimal(str(full_expectancy)) <= 0:
        validation_reasons.append("full_validation_net_expectancy_not_positive")
    if positive_folds < 5:
        validation_reasons.append("walk_forward_positive_fold_requirement_failed")
    return {
        "schema_version": 1,
        "experiment_id": "H1_STAGE_9_4_VALIDATION_V2",
        "status": "COMPLETED",
        "strategy_id": "H1",
        "strategy_version": "1.0.0",
        "protocol_version": "0.2.0",
        "code_revision": code_revision,
        "reference_dataset": {
            "reference_id": dataset.reference_id,
            "archive_sha256": dataset.archive_sha256,
            "bundle_manifest_sha256": dataset.bundle_manifest_sha256,
            "start_time_ms": dataset.start_time_ms,
            "end_time_ms_exclusive": dataset.end_time_ms_exclusive,
        },
        "validation": full,
        "candidate_assessment": (
            "REJECTED_ON_VALIDATION" if validation_reasons else "VALIDATION_SURVIVED"
        ),
        "validation_rejection_reasons": validation_reasons,
        "walk_forward": {
            "fold_count": len(folds),
            "positive_expectancy_folds": positive_folds,
            "required_positive_folds": 5,
            "consistency_pass": positive_folds >= 5,
            "folds": folds,
            "rule": (
                "At least 5 of 6 monthly folds must have strictly positive "
                "net expectancy; a fold with no completed trades is not positive."
            ),
        },
        "final_test_opened": False,
        "limitations": [
            "This report evaluates Validation only; it is not the final Test.",
            "Train is used only as causal indicator history; no H1 parameters are fitted.",
            "Validation fold equity is reset to 10,000 USDT independently in each fold.",
            "Current Instrument Metadata and Risk Limit snapshots are not historical snapshots.",
            "Observed Funding timestamps do not prove historical configured Funding interval.",
            "Execution spread, impact, participation and fees are frozen scenario assumptions, not measured order-book execution.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, help="Frozen Stage 9.2 ZIP archive")
    parser.add_argument("--output", required=True, help="JSON report output path")
    parser.add_argument("--code-revision", required=True, help="Git SHA of calculation source")
    args = parser.parse_args()
    report = build_validation_report(args.archive, code_revision=args.code_revision)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "status": report["status"],
        "output": str(output),
        "code_revision": report["code_revision"],
        "archive_sha256": report["reference_dataset"]["archive_sha256"],
        "validation_trades": report["validation"]["completed_trades"],
        "validation_net_expectancy": report["validation"]["net_expectancy_per_completed_trade"],
        "positive_walk_forward_folds": report["walk_forward"]["positive_expectancy_folds"],
        "walk_forward_consistency_pass": report["walk_forward"]["consistency_pass"],
        "final_test_opened": report["final_test_opened"],
    }, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
