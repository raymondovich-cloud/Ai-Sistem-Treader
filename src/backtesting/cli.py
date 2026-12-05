"""Command-line runner for offline backtests."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.backtesting.engine import BacktestConfig, load_csv, result_to_dict, run_backtest


def main() -> None:
    parser = argparse.ArgumentParser(description="Run an offline Bybit candle backtest")
    parser.add_argument("--csv", required=True, help="Verified single-symbol candle CSV")
    parser.add_argument("--equity", type=float, default=10_000.0)
    parser.add_argument("--risk", type=float, default=0.005)
    parser.add_argument("--leverage", type=float, default=3.0)
    parser.add_argument("--fee", type=float, default=0.00055, help="Fee per side, fraction")
    parser.add_argument("--slippage", type=float, default=0.0002, help="Slippage per side, fraction")
    parser.add_argument("--funding-8h", type=float, default=0.0, help="Funding rate per 8h; 0 means not modeled")
    parser.add_argument("--output", default="backtest-result.json")
    args = parser.parse_args()
    bars = load_csv(args.csv)
    config = BacktestConfig(
        initial_equity=args.equity, risk_per_trade=args.risk,
        max_leverage=args.leverage, fee_rate=args.fee,
        slippage_rate=args.slippage, funding_rate_per_8h=args.funding_8h,
    )
    result = run_backtest(bars, config)
    payload = result_to_dict(result)
    Path(args.output).write_text(json.dumps(payload, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({key: value for key, value in payload.items() if key != "trades"}, indent=2, allow_nan=False))
    print(f"Full report: {args.output}")


if __name__ == "__main__":
    main()
