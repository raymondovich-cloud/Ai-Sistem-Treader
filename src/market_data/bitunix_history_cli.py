"""Download Bitunix USDT-M history to local CSV files."""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
from pathlib import Path

import httpx

from src.exchange.bitunix_history_client import download_bitunix_history
from src.market_data.history_storage import write_quality_split
from src.market_data.timeframes import find_missing_candles
from src.market_data.watchlist import WATCHLIST


def parse_utc_ms(value: str) -> int:
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError("Timestamp must include timezone, preferably Z")
    return int(parsed.astimezone(timezone.utc).timestamp() * 1000)


def build_parser():
    parser = argparse.ArgumentParser(description="Download Bitunix USDT-M K-lines to CSV.")
    parser.add_argument("--start", required=True, type=parse_utc_ms)
    parser.add_argument("--end", required=True, type=parse_utc_ms)
    parser.add_argument("--symbols", nargs="+", default=list(WATCHLIST))
    parser.add_argument("--intervals", nargs="+", default=["15m", "1h"])
    parser.add_argument("--output-dir", type=Path, default=Path("data/bitunix_history"))
    return parser


async def run(args):
    for symbol in args.symbols:
        for interval in args.intervals:
            candles = await download_bitunix_history(symbol, interval, args.start, args.end)
            missing = find_missing_candles(candles, interval, args.start, args.end)
            output = args.output_dir / f"{symbol.upper()}_{interval}.csv"
            verified = {c.open_time_ms for c in candles}
            clean, quarantine, unverified = write_quality_split(
                candles, output, verified_timestamps=verified
            )
            print(
                f"{symbol.upper()} {interval}: {len(candles)} candles; "
                f"{len(missing)} missing; backtest-eligible CSV: {clean}"
            )
            if quarantine:
                print(f"  Structurally invalid rows quarantined: {quarantine}")
            if unverified:
                print(f"  Unverified rows preserved separately: {unverified}")
            if missing:
                print(
                    "  Missing UTC open times (first 20): "
                    + ", ".join(map(str, missing[:20]))
                )


def main():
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
