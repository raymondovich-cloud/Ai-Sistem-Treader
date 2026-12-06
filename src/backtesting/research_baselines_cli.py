"""Run and serialize Stage 9.3 deterministic control baselines."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from decimal import Decimal
from pathlib import Path
from typing import Any

from src.backtesting.research_baselines import (
    BaselineResult,
    run_buy_and_hold_baseline,
    run_no_trade_baseline,
)
from src.backtesting.research_dataset import load_frozen_research_dataset

INITIAL_CAPITAL = Decimal("10000")
TAKER_FEE_RATE = Decimal("0.00055")
SPREAD_BPS = Decimal("1")
IMPACT_BPS = Decimal("1")


def _code_revision() -> str:
    configured = os.environ.get("GITHUB_SHA")
    if configured:
        return configured
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("code revision is unavailable; refusing unversioned report") from exc
    revision = result.stdout.strip()
    if not revision:
        raise RuntimeError("code revision is empty; refusing unversioned report")
    return revision


def _result_summary(result: BaselineResult) -> dict[str, Any]:
    gross_return = result.gross_pnl / result.initial_equity
    return {
        "name": result.name,
        "exposure": result.exposure,
        "initial_equity_usdt": str(result.initial_equity),
        "final_equity_usdt": str(result.final_equity),
        "gross_pnl_usdt": str(result.gross_pnl),
        "gross_return": str(gross_return),
        "fees_paid_usdt": str(result.fees_paid),
        "spread_cost_usdt": str(result.spread_cost),
        "impact_cost_usdt": str(result.impact_cost),
        "funding_cashflow_usdt": str(result.funding_cashflow),
        "net_pnl_usdt": str(result.net_pnl),
        "net_return": str(result.net_return),
        "max_drawdown": str(result.max_drawdown),
        "max_drawdown_duration_ms": result.max_drawdown_duration_ms,
        "completed_trades": result.completed_trades,
        "rejected_trades": result.rejected_trades,
        "open_at_end": result.open_at_end,
        "liquidation_count": result.liquidation_count,
        "long_trades": result.long_trades,
        "short_trades": result.short_trades,
        "exposure_time_ms": result.exposure_time_ms,
        "turnover_usdt": str(result.turnover_usdt),
    }


def build_control_report(
    *,
    archive_path: str | Path,
    reference_path: str | Path,
    code_revision: str,
) -> dict[str, Any]:
    if not code_revision or len(code_revision) != 40:
        raise ValueError("code_revision must be a full 40-character Git SHA")
    dataset = load_frozen_research_dataset(archive_path, reference_path)
    config = {
        "initial_capital_usdt": str(INITIAL_CAPITAL),
        "taker_fee_rate": str(TAKER_FEE_RATE),
        "spread_bps_per_execution": str(SPREAD_BPS),
        "fixed_impact_bps_per_fill": str(IMPACT_BPS),
        "margin_mode": "not_applicable_to_cash_controls",
        "buy_and_hold_contract": "unleveraged_spot_like_price_exposure",
    }
    config_hash = hashlib.sha256(
        json.dumps(config, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    no_trade = run_no_trade_baseline(INITIAL_CAPITAL)
    buy_hold = run_buy_and_hold_baseline(
        dataset.last_price_15m,
        initial_capital=INITIAL_CAPITAL,
        taker_fee_rate=TAKER_FEE_RATE,
        spread_bps=SPREAD_BPS,
        impact_bps=IMPACT_BPS,
    )
    return {
        "schema_version": 1,
        "stage": "9.3",
        "status": "PARTIAL_CONTROLS_COMPLETE_RANDOM_ENTRY_PENDING",
        "reference_id": dataset.reference_id,
        "dataset": {
            "archive_sha256": dataset.archive_sha256,
            "bundle_manifest_sha256": dataset.bundle_manifest_sha256,
            "candidate_universe_sha256": dataset.candidate_universe_sha256,
            "start_time_ms": dataset.start_time_ms,
            "end_time_ms_exclusive": dataset.end_time_ms_exclusive,
            "last_price_15m_rows": len(dataset.last_price_15m),
            "mark_price_15m_rows": len(dataset.mark_price_15m),
            "funding_events": len(dataset.funding_events),
            "instrument_snapshot_retrieved_at": dataset.instrument_snapshot_retrieved_at,
            "risk_limit_snapshot_retrieved_at": dataset.risk_limit_snapshot_retrieved_at,
            "semantic_audit": "PASS_WITH_LIMITATIONS",
        },
        "code_revision": code_revision,
        "config": config,
        "config_sha256": config_hash,
        "controls": {
            "NO_TRADE": _result_summary(no_trade),
            "BUY_AND_HOLD": _result_summary(buy_hold),
        },
        "random_entry": {
            "status": "NOT_RUN",
            "required_paths": 1000,
            "master_seed": 20261206,
            "rng_algorithm": "splitmix64-v1",
        },
        "limitations": [
            "Buy & Hold is unleveraged spot-like descriptive price exposure, not a directly comparable perpetual strategy.",
            "Buy & Hold excludes perpetual funding, margin and liquidation by definition.",
            "The 0.055% taker fee is a research assumption, not account-specific verified pricing.",
            "Spread and impact are scenario assumptions, not measured historical order-book costs.",
            "Instrument metadata and Risk Limit tiers are current snapshots, not historical parameter records.",
            "The observed 8-hour funding cadence does not prove the historical configured funding interval.",
            "This report contains control baselines only; it is not an H1 strategy result or profitability claim.",
        ],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run Stage 9.3 NO_TRADE and Buy & Hold controls.")
    parser.add_argument(
        "--archive",
        type=Path,
        default=Path("research-results/inbox/BTCUSDT_historical_bundle 2.zip"),
    )
    parser.add_argument(
        "--reference",
        type=Path,
        default=Path(
            "research-results/reference-datasets/"
            "BTCUSDT_BYBIT_730D_2024-12-06_2026-12-06.v1.json"
        ),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(
            "research-results/baselines/"
            "BTCUSDT_BYBIT_730D_STAGE_9_3_CONTROLS_V1.json"
        ),
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    revision = _code_revision()
    report = build_control_report(
        archive_path=args.archive,
        reference_path=args.reference,
        code_revision=revision,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_name(args.output.name + ".tmp")
    temporary.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(args.output)
    print(json.dumps({
        "status": report["status"],
        "reference_id": report["reference_id"],
        "code_revision": report["code_revision"],
        "config_sha256": report["config_sha256"],
        "no_trade_net_return": report["controls"]["NO_TRADE"]["net_return"],
        "buy_and_hold_net_return": report["controls"]["BUY_AND_HOLD"]["net_return"],
        "buy_and_hold_max_drawdown": report["controls"]["BUY_AND_HOLD"]["max_drawdown"],
        "output": str(args.output),
    }, sort_keys=True))


if __name__ == "__main__":
    main()
