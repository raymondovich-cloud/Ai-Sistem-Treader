"""Compare Bitunix LAST/MARK candles with Binance USD-M reference history."""
from __future__ import annotations

import argparse
import asyncio
import httpx
import json
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

from src.exchange.binance_reference_client import download_binance_history
from src.market_data.data_quality import audit_candles, compare_candle_sets
from src.market_data.history_downloader import download_bitunix_history
from src.market_data.watchlist import TIMEFRAMES, WATCHLIST


def parse_utc_ms(value: str) -> int:
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError("Timestamp must include timezone, preferably Z")
    return int(parsed.astimezone(timezone.utc).timestamp() * 1000)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Compare Bitunix LAST_PRICE/MARK_PRICE history with Binance Futures."
    )
    parser.add_argument("--start", required=True, type=parse_utc_ms)
    parser.add_argument("--end", required=True, type=parse_utc_ms)
    parser.add_argument("--symbols", nargs="+", default=list(WATCHLIST))
    parser.add_argument("--intervals", nargs="+", default=list(TIMEFRAMES))
    parser.add_argument("--output", type=Path, default=Path("data/quality_audit/report.json"))
    return parser


def _ohlc_violations(candle) -> list[str]:
    problems = []
    if candle.high < max(candle.open, candle.close):
        problems.append("high_below_open_or_close")
    if candle.low > min(candle.open, candle.close):
        problems.append("low_above_open_or_close")
    if candle.high < candle.low:
        problems.append("high_below_low")
    return problems


def summarize(rows, interval, start, end):
    report = audit_candles(rows, interval, start, end)
    by_time = {c.open_time_ms: c for c in rows}
    invalid_details = []
    for timestamp in report.invalid_ohlc_times_ms[:100]:
        candle = by_time[timestamp]
        invalid_details.append({
            "open_time_ms": timestamp,
            "open": str(candle.open),
            "high": str(candle.high),
            "low": str(candle.low),
            "close": str(candle.close),
            "violations": _ohlc_violations(candle),
        })
    return {
        "candles": report.total,
        "invalid_ohlc": len(report.invalid_ohlc_times_ms),
        "negative_volume": len(report.negative_volume_times_ms),
        "misaligned_timestamps": len(report.misaligned_times_ms),
        "missing_timestamps": len(report.missing_times_ms),
        "invalid_ohlc_details": invalid_details,
        "invalid_ohlc_open_times_ms": list(report.invalid_ohlc_times_ms[:100]),
        "missing_open_times_ms": list(report.missing_times_ms[:100]),
    }


def comparison_summary(left, right):
    result = compare_candle_sets(left, right)
    diffs = [float(value) for _, value in result.close_abs_differences]
    return {
        "common_timestamps": result.common_timestamps,
        "only_left": len(result.only_primary),
        "only_right": len(result.only_reference),
        "close_abs_difference_median": median(diffs) if diffs else None,
        "close_abs_difference_max": max(diffs) if diffs else None,
        "note": "Price differences are diagnostic; venues/price types are not interchangeable.",
    }


async def run(args):
    if args.end <= args.start:
        raise ValueError("--end must be later than --start")
    report = {
        "period": {"start_ms_inclusive": args.start, "end_ms_exclusive": args.end},
        "reference": "Binance USD-M Futures REST /fapi/v1/klines",
        "bitunix_endpoint": "/api/v1/futures/market/kline",
        "results": {},
    }
    for symbol in args.symbols:
        for interval in args.intervals:
            key = f"{symbol.upper()}_{interval}"
            print(f"Auditing {key} ...")
            bitunix_last = await download_bitunix_history(
                symbol, interval, args.start, args.end, price_type="LAST_PRICE"
            )
            bitunix_mark = await download_bitunix_history(
                symbol, interval, args.start, args.end, price_type="MARK_PRICE"
            )
            binance_error = None
            try:
                binance = await download_binance_history(symbol, interval, args.start, args.end)
            except httpx.HTTPError as exc:
                binance = None
                binance_error = {
                    "type": type(exc).__name__,
                    "message": str(exc),
                    "http_status": (
                        exc.response.status_code
                        if isinstance(exc, httpx.HTTPStatusError) else None
                    ),
                }
            report["results"][key] = {
                "bitunix_last_price": summarize(
                    bitunix_last.candles, interval, args.start, args.end
                ),
                "bitunix_mark_price": summarize(
                    bitunix_mark.candles, interval, args.start, args.end
                ),
                "binance_usdm": (
                    summarize(binance, interval, args.start, args.end)
                    if binance is not None
                    else {"status": "unavailable", "error": binance_error}
                ),
                "timestamp_coverage": {
                    "bitunix_last_vs_mark": comparison_summary(
                        bitunix_last.candles, bitunix_mark.candles
                    ),
                    "bitunix_last_vs_binance": (
                        comparison_summary(bitunix_last.candles, binance)
                        if binance is not None else None
                    ),
                },
            }
            print(
                f"  LAST={len(bitunix_last.candles)} MARK={len(bitunix_mark.candles)} "
                f"BINANCE={len(binance) if binance is not None else 'unavailable'}"
            )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Audit report written to {args.output}")


def main():
    args = build_parser().parse_args()
    try:
        asyncio.run(run(args))
    except (ValueError, RuntimeError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
