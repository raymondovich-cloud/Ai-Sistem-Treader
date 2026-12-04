"""CLI for downloading a bounded range of Bitunix futures history."""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
from pathlib import Path

from src.config.settings import settings
from src.market_data.history_downloader import (
    download_bitunix_history,
    recheck_bitunix_history,
)
from src.market_data.history_storage import write_quality_split
from src.market_data.watchlist import TIMEFRAMES, WATCHLIST


def parse_utc_ms(value: str) -> int:
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError("Timestamp must include timezone, preferably Z")
    return int(parsed.astimezone(timezone.utc).timestamp() * 1000)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download closed Bitunix USDT-M futures candles to CSV."
    )
    parser.add_argument("--start", required=True, type=parse_utc_ms,
                        help="Inclusive UTC start, e.g. 2025-01-01T00:00:00Z")
    parser.add_argument("--end", required=True, type=parse_utc_ms,
                        help="Exclusive UTC end, aligned to candle open time")
    parser.add_argument("--symbols", nargs="+", default=list(WATCHLIST))
    parser.add_argument("--intervals", nargs="+", default=list(TIMEFRAMES))
    parser.add_argument("--output-dir", type=Path, default=Path("data/market_history"))
    return parser


async def run(args: argparse.Namespace) -> None:
    for symbol in args.symbols:
        for interval in args.intervals:
            result = await download_bitunix_history(
                symbol=symbol,
                interval=interval,
                start_time_ms=args.start,
                end_time_ms=args.end,
                base_url=settings.bitunix_base_url,
            )
            recheck = None
            if any(not candle.ohlc_valid for candle in result.candles):
                recheck = await recheck_bitunix_history(
                    symbol, interval, result.candles,
                    base_url=settings.bitunix_base_url,
                    price_type="LAST_PRICE",
                )
                result_candles = recheck.candles
            else:
                result_candles = result.candles

            output = args.output_dir / f"{symbol.upper()}_{interval}.csv"
            clean_output, quarantine_output, unverified_output = write_quality_split(result_candles, output)
            invalid_count = sum(not candle.ohlc_valid or candle.base_volume < 0 or candle.quote_volume < 0 or candle.open_time_ms % (900_000 if interval == "15m" else 3_600_000) != 0 for candle in result_candles)
            unverified_count = len(result_candles) - invalid_count
            print(
                f"{symbol.upper()} {interval}: {len(result_candles)} candles, "
                f"{result.request_count} HTTP attempts, {result.duplicate_count} duplicates, "
                f"{len(result.missing_open_times_ms)} missing, "
                f"{invalid_count} invalid; {unverified_count} structurally sound but unverified; "
                f"backtest-eligible CSV -> {clean_output}"
            )
            if recheck:
                print(
                    f"  Isolated recheck: recovered={recheck.recovered_count}, "
                    f"still_invalid={recheck.unresolved_count}"
                )
            if result.missing_open_times_ms:
                print(
                    "  Missing UTC opens (first 10): "
                    + ", ".join(str(value) for value in result.missing_open_times_ms[:10])
                )
            if quarantine_output:
                print(f"  Invalid rows quarantined -> {quarantine_output}")
            if unverified_output:
                print(f"  Unverified rows preserved separately -> {unverified_output}")
            if not clean_output.stat().st_size or clean_output.read_text(encoding="utf-8").count("\\n") <= 1:
                print("  No source-verified candles are eligible for backtesting yet.")

            invalid_candles = [candle for candle in result_candles if not candle.ohlc_valid]
            for candle in invalid_candles[:5]:
                print(
                    f"  Invalid OHLC at {candle.open_time_ms}: "
                    f"O={candle.open} H={candle.high} L={candle.low} C={candle.close}"
                )


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if args.end <= args.start:
        parser.error("--end must be later than --start")
    try:
        asyncio.run(run(args))
    except (ValueError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
