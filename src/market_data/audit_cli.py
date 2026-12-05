"""Audit Bybit USDT-linear history against independent OKX and Binance sources."""
from __future__ import annotations

import argparse
import asyncio
import httpx
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

from src.exchange.binance_reference_client import download_binance_history
from src.exchange.bybit_reference_client import BYBIT_BASE_URL, download_bybit_history
from src.exchange.okx_reference_client import download_okx_history
from src.market_data.data_quality import audit_candles, compare_candle_sets
from src.market_data.watchlist import TIMEFRAMES, WATCHLIST


def parse_utc_ms(value: str) -> int:
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError("Timestamp must include timezone, preferably Z")
    return int(parsed.astimezone(timezone.utc).timestamp() * 1000)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit Bybit linear candles against OKX swaps and Binance USD-M futures."
    )
    parser.add_argument("--start", required=True, type=parse_utc_ms)
    parser.add_argument("--end", required=True, type=parse_utc_ms)
    parser.add_argument("--symbols", nargs="+", default=list(WATCHLIST))
    parser.add_argument("--intervals", nargs="+", default=list(TIMEFRAMES))
    parser.add_argument("--output", type=Path, default=Path("data/quality_audit/report.json"))
    parser.add_argument(
        "--bybit-base-url",
        default=os.getenv("BYBIT_BASE_URL", BYBIT_BASE_URL),
        help="Explicit Bybit public REST host; default is https://api.bybit.com",
    )
    return parser


def summarize(rows, interval, start, end):
    report = audit_candles(rows, interval, start, end)
    by_time = {c.open_time_ms: c for c in rows}
    invalid_details = []
    for timestamp in report.invalid_ohlc_times_ms[:100]:
        candle = by_time[timestamp]
        violations = []
        if candle.high < max(candle.open, candle.close):
            violations.append("high_below_open_or_close")
        if candle.low > min(candle.open, candle.close):
            violations.append("low_above_open_or_close")
        if candle.high < candle.low:
            violations.append("high_below_low")
        invalid_details.append({
            "open_time_ms": timestamp,
            "open": str(candle.open), "high": str(candle.high),
            "low": str(candle.low), "close": str(candle.close),
            "violations": violations,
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
        "only_primary": len(result.only_primary),
        "only_reference": len(result.only_reference),
        "close_abs_difference_median": median(diffs) if diffs else None,
        "close_abs_difference_max": max(diffs) if diffs else None,
        "note": "Cross-venue price differences are diagnostic; sources are not interchangeable.",
    }


def error_diagnostics(exc: Exception) -> dict:
    """Return bounded HTTP diagnostics without dumping arbitrary response headers."""
    response = getattr(exc, "response", None)
    details = {
        "type": type(exc).__name__,
        "message": str(exc)[:1000],
        "http_status": response.status_code if response is not None else None,
    }
    if response is not None:
        details["response_body"] = response.text[:2000]
        allowed_headers = (
            "server", "cf-ray", "retry-after", "x-bapi-limit",
            "x-bapi-limit-status", "x-bapi-limit-reset-timestamp",
        )
        details["response_headers"] = {
            key: response.headers[key]
            for key in allowed_headers if key in response.headers
        }
    return details


async def reference_download(downloader, symbol, interval, start, end, **kwargs):
    try:
        rows = await downloader(symbol, interval, start, end, **kwargs)
        return rows, None
    except (httpx.HTTPError, RuntimeError, ValueError) as exc:
        return None, error_diagnostics(exc)


async def run(args):
    if args.end <= args.start:
        raise ValueError("--end must be later than --start")
    bybit_base_url = getattr(args, "bybit_base_url", BYBIT_BASE_URL)
    report = {
        "period": {"start_ms_inclusive": args.start, "end_ms_exclusive": args.end},
        "sources": {
            "primary": "Bybit V5 linear /v5/market/kline (USDT perpetual trade-price candles)",
            "primary_base_url": bybit_base_url.rstrip("/"),
            "reference_1": "OKX V5 USDT-SWAP /api/v5/market/history-candles",
            "reference_2": "Binance USD-M Futures /fapi/v1/klines",
        },
        "results": {},
        "policy": (
            "Bybit is the sole primary source. OKX and Binance are independent "
            "diagnostic references only; never merge, fill or replace Bybit candles."
        ),
    }
    for symbol in args.symbols:
        for interval in args.intervals:
            key = f"{symbol.upper()}_{interval}"
            print(f"Auditing {key} ...")
            bybit, bybit_error = await reference_download(
                download_bybit_history, symbol, interval, args.start, args.end,
                base_url=bybit_base_url,
            )
            okx, okx_error = await reference_download(
                download_okx_history, symbol, interval, args.start, args.end
            )
            binance, binance_error = await reference_download(
                download_binance_history, symbol, interval, args.start, args.end
            )

            report["results"][key] = {
                "bybit_linear": (
                    summarize(bybit, interval, args.start, args.end)
                    if bybit is not None else {"status": "unavailable", "error": bybit_error}
                ),
                "okx_usdt_swap": (
                    summarize(okx, interval, args.start, args.end)
                    if okx is not None else {"status": "unavailable", "error": okx_error}
                ),
                "binance_usdm": (
                    summarize(binance, interval, args.start, args.end)
                    if binance is not None else {"status": "unavailable", "error": binance_error}
                ),
                "timestamp_coverage": {
                    "bybit_vs_okx": comparison_summary(bybit, okx)
                    if bybit is not None and okx is not None else None,
                    "bybit_vs_binance": comparison_summary(bybit, binance)
                    if bybit is not None and binance is not None else None,
                    "okx_vs_binance": comparison_summary(okx, binance)
                    if okx is not None and binance is not None else None,
                },
            }
            print(
                f"  BYBIT={len(bybit) if bybit is not None else 'unavailable'}, "
                f"OKX={len(okx) if okx is not None else 'unavailable'}, "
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
