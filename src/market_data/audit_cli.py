"""Compare Bitunix history with independent OKX, Binance and Bybit references."""
from __future__ import annotations

import argparse
import asyncio
import httpx
import json
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

from src.exchange.binance_reference_client import download_binance_history
from src.exchange.bybit_reference_client import download_bybit_history
from src.exchange.okx_reference_client import download_okx_history
from src.market_data.data_quality import audit_candles, compare_candle_sets
from src.market_data.history_downloader import download_bitunix_history, recheck_bitunix_history
from src.market_data.watchlist import TIMEFRAMES, WATCHLIST


def parse_utc_ms(value: str) -> int:
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError("Timestamp must include timezone, preferably Z")
    return int(parsed.astimezone(timezone.utc).timestamp() * 1000)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit Bitunix candles against independent OKX, Binance and Bybit futures history."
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
            "open": str(candle.open), "high": str(candle.high),
            "low": str(candle.low), "close": str(candle.close),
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
        "note": "Cross-venue price differences are diagnostic; sources are not interchangeable.",
    }


async def _reference_download(name, downloader, symbol, interval, start, end):
    try:
        rows = await downloader(symbol, interval, start, end)
        return rows, None
    except (httpx.HTTPError, RuntimeError, ValueError) as exc:
        response = getattr(exc, "response", None)
        return None, {
            "type": type(exc).__name__, "message": str(exc),
            "http_status": response.status_code if response is not None else None,
        }


async def run(args):
    if args.end <= args.start:
        raise ValueError("--end must be later than --start")
    report = {
        "period": {"start_ms_inclusive": args.start, "end_ms_exclusive": args.end},
        "sources": {
            "primary": "Bitunix Futures REST /api/v1/futures/market/kline",
            "reference_1": "OKX V5 USDT-SWAP /api/v5/market/history-candles (trade-price candles)",
            "reference_2": "Bybit V5 linear /v5/market/kline (trade-price candles)",
            "reference_3": "Binance USD-M Futures /fapi/v1/klines (trade-price candles)",
        },
        "results": {},
        "policy": "Reference sources are diagnostic only; never merge, fill or replace Bitunix candles.",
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
            okx, okx_error = await _reference_download(
                "okx", download_okx_history, symbol, interval, args.start, args.end
            )
            bybit, bybit_error = await _reference_download(
                "bybit", download_bybit_history, symbol, interval, args.start, args.end
            )
            binance, binance_error = await _reference_download(
                "binance", download_binance_history, symbol, interval, args.start, args.end
            )

            initial_last = summarize(bitunix_last.candles, interval, args.start, args.end)
            initial_mark = summarize(bitunix_mark.candles, interval, args.start, args.end)
            last_recheck = None
            if any(not candle.ohlc_valid for candle in bitunix_last.candles):
                last_recheck = await recheck_bitunix_history(
                    symbol, interval, bitunix_last.candles, price_type="LAST_PRICE"
                )
            mark_recheck = None
            if any(not candle.ohlc_valid for candle in bitunix_mark.candles):
                mark_recheck = await recheck_bitunix_history(
                    symbol, interval, bitunix_mark.candles, price_type="MARK_PRICE"
                )

            final_last = last_recheck.candles if last_recheck else bitunix_last.candles
            final_mark = mark_recheck.candles if mark_recheck else bitunix_mark.candles
            last_summary = summarize(final_last, interval, args.start, args.end)
            mark_summary = summarize(final_mark, interval, args.start, args.end)
            last_summary["initial_invalid_ohlc"] = initial_last["invalid_ohlc"]
            last_summary["initial_invalid_ohlc_details"] = initial_last["invalid_ohlc_details"]
            mark_summary["initial_invalid_ohlc"] = initial_mark["invalid_ohlc"]
            mark_summary["initial_invalid_ohlc_details"] = initial_mark["invalid_ohlc_details"]

            report["results"][key] = {
                "bitunix_last_price": last_summary,
                "bitunix_mark_price": mark_summary,
                "history_recheck": {
                    "last_price": ({
                        "recovered": last_recheck.recovered_count,
                        "unresolved": last_recheck.unresolved_count,
                        "details": last_recheck.details,
                    } if last_recheck else {"status": "not_needed", "recovered": 0, "unresolved": 0}),
                    "mark_price": ({
                        "recovered": mark_recheck.recovered_count,
                        "unresolved": mark_recheck.unresolved_count,
                        "details": mark_recheck.details,
                    } if mark_recheck else {"status": "not_needed", "recovered": 0, "unresolved": 0}),
                },
                "okx_usdt_swap": (
                    summarize(okx, interval, args.start, args.end)
                    if okx is not None else {"status": "unavailable", "error": okx_error}
                ),
                "bybit_linear": (
                    summarize(bybit, interval, args.start, args.end)
                    if bybit is not None else {"status": "unavailable", "error": bybit_error}
                ),
                "binance_usdm": (
                    summarize(binance, interval, args.start, args.end)
                    if binance is not None else {"status": "unavailable", "error": binance_error}
                ),
                "timestamp_coverage": {
                    "bitunix_last_vs_mark": comparison_summary(final_last, final_mark),
                    "bitunix_last_vs_okx": (
                        comparison_summary(final_last, okx) if okx is not None else None
                    ),
                    "bitunix_last_vs_bybit": (
                        comparison_summary(final_last, bybit) if bybit is not None else None
                    ),
                    "bitunix_last_vs_binance": (
                        comparison_summary(final_last, binance) if binance is not None else None
                    ),
                    "okx_vs_bybit": (
                        comparison_summary(okx, bybit)
                        if okx is not None and bybit is not None else None
                    ),
                    "okx_vs_binance": (
                        comparison_summary(okx, binance)
                        if okx is not None and binance is not None else None
                    ),
                    "bybit_vs_binance": (
                        comparison_summary(bybit, binance)
                        if bybit is not None and binance is not None else None
                    ),
                },
            }
            print(
                f"  LAST={len(final_last)} ({last_summary['invalid_ohlc']} invalid), "
                f"MARK={len(final_mark)} ({mark_summary['invalid_ohlc']} invalid), "
                f"BYBIT={len(bybit) if bybit is not None else 'unavailable'}, "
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
