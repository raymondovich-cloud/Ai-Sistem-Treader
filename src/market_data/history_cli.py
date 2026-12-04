"""Download Bybit USDT-linear historical candles and split by quality."""

from __future__ import annotations

import argparse
import asyncio
import httpx
from datetime import datetime, timezone
from pathlib import Path

from src.config.settings import settings
from src.exchange.bybit_reference_client import download_bybit_history
from src.market_data.data_quality import classify_candle
from src.market_data.timeframes import find_missing_candles, interval_milliseconds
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
        description="Download Bybit USDT-linear historical candles to CSV."
    )
    parser.add_argument("--start", required=True, type=parse_utc_ms,
                        help="Inclusive UTC start, e.g. 2026-11-01T00:00:00Z")
    parser.add_argument("--end", required=True, type=parse_utc_ms,
                        help="Exclusive UTC end, aligned to candle open time")
    parser.add_argument("--symbols", nargs="+", default=list(WATCHLIST))
    parser.add_argument("--intervals", nargs="+", default=list(TIMEFRAMES))
    parser.add_argument("--output-dir", type=Path, default=Path("data/market_history"))
    return parser


async def run(args: argparse.Namespace) -> None:
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    for interval in args.intervals:
        latest_closed_boundary = (now_ms // interval_milliseconds(interval)) * interval_milliseconds(interval)
        if args.end > latest_closed_boundary:
            raise ValueError(
                f"--end must not be later than the latest closed {interval} candle boundary "
                f"({datetime.fromtimestamp(latest_closed_boundary / 1000, tz=timezone.utc).isoformat()})"
            )
    for symbol in args.symbols:
        for interval in args.intervals:
            candles = await download_bybit_history(
                symbol=symbol,
                interval=interval,
                start_time_ms=args.start,
                end_time_ms=args.end,
                base_url=settings.bybit_base_url,
            )
            missing = find_missing_candles(candles, interval, args.start, args.end)
            statuses = [classify_candle(candle) for candle in candles]
            invalid_count = statuses.count("invalid")
            # The data came directly from Bybit's official V5 endpoint. This
            # records source provenance; it does not claim cross-venue equality.
            source_verified = {
                candle.open_time_ms for candle in candles
                if classify_candle(candle, source_verified=True) == "valid"
            }

            output = args.output_dir / f"{symbol.upper()}_{interval}.csv"
            clean_output, quarantine_output, unverified_output = write_quality_split(
                candles, output, verified_timestamps=source_verified
            )
            print(
                f"{symbol.upper()} {interval}: {len(candles)} candles, "
                f"{len(missing)} missing, {invalid_count} invalid; "
                f"Bybit-source valid CSV -> {clean_output}"
            )
            if missing:
                print("  Missing UTC opens (first 10): " +
                      ", ".join(str(value) for value in missing[:10]))
            if quarantine_output:
                print(f"  Invalid rows quarantined -> {quarantine_output}")
            if unverified_output:
                print(f"  Unverified rows preserved separately -> {unverified_output}")
            if invalid_count:
                print("  Invalid OHLC samples:")
                for candle in [c for c in candles if not c.ohlc_valid][:5]:
                    print(
                        f"    {candle.open_time_ms}: O={candle.open} H={candle.high} "
                        f"L={candle.low} C={candle.close}"
                    )


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if args.end <= args.start:
        parser.error("--end must be later than --start")
    try:
        asyncio.run(run(args))
    except (ValueError, RuntimeError, httpx.HTTPError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
