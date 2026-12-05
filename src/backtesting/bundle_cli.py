"""Run the baseline backtest across all six datasets in a shared bundle."""
from __future__ import annotations

import argparse
import csv
import io
import json
from pathlib import Path
from urllib.parse import urlparse

import httpx

from src.backtesting.engine import BacktestConfig, Bar, result_to_dict, run_backtest


EXPECTED = {
    ("BTCUSDT", "15m"), ("BTCUSDT", "1h"),
    ("ETHUSDT", "15m"), ("ETHUSDT", "1h"),
    ("SOLUSDT", "15m"), ("SOLUSDT", "1h"),
}


def parse_dataset(item: dict) -> list[Bar]:
    required = {"timestamp_ms", "symbol", "open", "high", "low", "close", "quality_status"}
    reader = csv.DictReader(io.StringIO(item["csv"]))
    if not reader.fieldnames or not required.issubset(reader.fieldnames):
        raise ValueError(f"{item.get('symbol')} {item.get('interval')}: required CSV columns missing")
    bars = []
    for row in reader:
        if (row.get("quality_status") or "").strip().lower() != "valid":
            raise ValueError(f"{item['symbol']} {item['interval']}: non-valid row in shared CSV")
        bar = Bar(
            timestamp_ms=int(row["timestamp_ms"]),
            symbol=row["symbol"].strip(),
            open=float(row["open"]),
            high=float(row["high"]),
            low=float(row["low"]),
            close=float(row["close"]),
            quality_status="valid",
        )
        bars.append(bar)
    if len(bars) != int(item.get("valid_count", -1)):
        raise ValueError(
            f"{item['symbol']} {item['interval']}: CSV rows {len(bars)} "
            f"do not match valid_count {item.get('valid_count')}"
        )
    if int(item.get("missing", 0)) or int(item.get("duplicates", 0)) or int(item.get("invalid_count", 0)):
        raise ValueError(f"{item['symbol']} {item['interval']}: bundle quality counters are not clean")
    if len(bars) != int(item.get("expected", len(bars))):
        raise ValueError(f"{item['symbol']} {item['interval']}: received rows do not match expected")
    expected_step = {"15m": 900_000, "1h": 3_600_000}.get(item["interval"])
    if expected_step is None:
        raise ValueError(f"unsupported interval: {item['interval']}")
    if any(bar.symbol != item["symbol"] for bar in bars):
        raise ValueError(f"{item['symbol']} {item['interval']}: CSV symbol mismatch")
    if len(bars) > 1 and any(
        right.timestamp_ms - left.timestamp_ms != expected_step
        for left, right in zip(sorted(bars, key=lambda row: row.timestamp_ms), sorted(bars, key=lambda row: row.timestamp_ms)[1:])
    ):
        raise ValueError(f"{item['symbol']} {item['interval']}: timestamp interval mismatch")
    return bars


def run_bundle(args: argparse.Namespace) -> dict:
    parsed_url = urlparse(args.share_url)
    if (
        parsed_url.scheme != "https"
        or parsed_url.hostname != "ai-sistem-treader-share.shkeltinsh-b-r.workers.dev"
        or not parsed_url.path.startswith("/share/")
        or len(parsed_url.path.split("/")) != 3
    ):
        raise ValueError("share_url must be an HTTPS Cloudflare market-data share URL")
    response = httpx.get(args.share_url, timeout=60.0, follow_redirects=True)
    response.raise_for_status()
    bundle = response.json()
    if bundle.get("schema_version") != 1:
        raise ValueError("Unsupported shared bundle schema_version")
    if bundle.get("source") != "Bybit V5 public linear market API":
        raise ValueError("Bundle source is not the expected Bybit V5 linear source")
    datasets = bundle.get("datasets")
    if not isinstance(datasets, list) or len(datasets) != 6:
        raise ValueError("Shared bundle must contain exactly six datasets")

    actual = {(item.get("symbol"), item.get("interval")) for item in datasets}
    if actual != EXPECTED:
        raise ValueError(f"Dataset matrix mismatch: {sorted(actual)}")

    config = BacktestConfig(
        initial_equity=args.equity,
        risk_per_trade=args.risk,
        max_leverage=args.leverage,
        fee_rate=args.fee,
        slippage_rate=args.slippage,
        funding_rate_per_8h=args.funding_8h,
    )
    results = {}
    for item in sorted(datasets, key=lambda x: (x["symbol"], x["interval"])):
        key = f"{item['symbol']}_{item['interval']}"
        bars = parse_dataset(item)
        results[key] = result_to_dict(run_backtest(bars, config))

    return {
        "report_version": 1,
        "created_at": bundle.get("created_at"),
        "source": bundle.get("source"),
        "share_days": bundle.get("days"),
        "strategy": {
            "name": "EMA crossover baseline",
            "fast_ema": config.fast_ema,
            "slow_ema": config.slow_ema,
            "atr_period": config.atr_period,
            "stop_atr_multiple": config.stop_atr_multiple,
            "reward_risk": config.reward_risk,
        },
        "assumptions": {
            "initial_equity_per_dataset": config.initial_equity,
            "risk_per_trade": config.risk_per_trade,
            "max_leverage": config.max_leverage,
            "fee_per_side": config.fee_rate,
            "slippage_per_side": config.slippage_rate,
            "funding_rate_per_8h": config.funding_rate_per_8h,
            "funding_note": "Zero by default; historical Bybit funding series is not yet integrated.",
            "execution": "Signal on close, fill next candle open; stop wins if stop and target touch in same candle.",
        },
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Backtest all six datasets in a Bybit share bundle")
    parser.add_argument("--share-url", required=True)
    parser.add_argument("--equity", type=float, default=10_000.0)
    parser.add_argument("--risk", type=float, default=0.005)
    parser.add_argument("--leverage", type=float, default=3.0)
    parser.add_argument("--fee", type=float, default=0.00055)
    parser.add_argument("--slippage", type=float, default=0.0002)
    parser.add_argument("--funding-8h", type=float, default=0.0)
    parser.add_argument("--output", default="backtest-six-datasets.json")
    args = parser.parse_args()
    report = run_bundle(args)
    Path(args.output).write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps({
        key: {
            "net_return_pct": value["net_return_pct"],
            "max_drawdown_pct": value["max_drawdown_pct"],
            "trade_count": value["trade_count"],
            "win_rate_pct": value["win_rate_pct"],
            "profit_factor": value["profit_factor"],
            "expectancy": value["expectancy"],
        }
        for key, value in report["results"].items()
    }, indent=2, ensure_ascii=False, allow_nan=False))
    print(f"Full report: {args.output}")


if __name__ == "__main__":
    main()
