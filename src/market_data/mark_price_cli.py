"""Download and persist closed Bybit BTCUSDT Mark Price candles."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

import httpx

from src.backtesting.bybit_market_data import fetch_mark_price_klines
from src.market_data.mark_price_storage import write_mark_price_dataset
from src.market_data.timeframes import interval_milliseconds

BYBIT_INTERVALS = {"15m": "15", "1h": "60"}


def parse_utc_ms(value: str) -> int:
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid ISO-8601 timestamp: {value}") from exc
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError("Timestamp must include timezone, preferably Z")
    return int(parsed.astimezone(timezone.utc).timestamp() * 1000)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download closed Bybit BTCUSDT Mark Price candles and save CSV + manifest."
    )
    parser.add_argument("--start", required=True, type=parse_utc_ms,
                        help="Inclusive UTC start, e.g. 2026-11-01T00:00:00Z")
    parser.add_argument("--end", required=True, type=parse_utc_ms,
                        help="Exclusive UTC end, aligned to the candle interval")
    parser.add_argument("--interval", choices=tuple(BYBIT_INTERVALS), required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("data/mark_price"))
    return parser


def run(args: argparse.Namespace) -> tuple[Path, Path]:
    interval_ms = interval_milliseconds(args.interval)
    if args.end <= args.start:
        raise ValueError("--end must be later than --start")
    if args.start % interval_ms or args.end % interval_ms:
        raise ValueError("--start and --end must align to the selected interval")

    latest_closed_boundary = (
        int(datetime.now(timezone.utc).timestamp() * 1000) // interval_ms
    ) * interval_ms
    if args.end > latest_closed_boundary:
        raise ValueError(
            "--end must not be later than the latest closed candle boundary "
            f"({datetime.fromtimestamp(latest_closed_boundary / 1000, tz=timezone.utc).isoformat()})"
        )

    bybit_interval = BYBIT_INTERVALS[args.interval]
    # The adapter's end is inclusive; this CLI exposes the standard [start, end) range.
    bars = fetch_mark_price_klines(
        "BTCUSDT",
        bybit_interval,
        args.start,
        args.end - interval_ms,
        require_complete=True,
    )
    output = args.output_dir / f"BTCUSDT_{args.interval}_mark_price.csv"
    csv_path, manifest_path, report = write_mark_price_dataset(
        bars,
        output,
        symbol="BTCUSDT",
        interval=args.interval,
        start_time_ms=args.start,
        end_time_ms_exclusive=args.end,
    )
    print(
        f"BTCUSDT {args.interval} Mark Price: {report.total_rows} candles; "
        f"missing={len(report.missing_times_ms)}, duplicates={len(report.duplicate_times_ms)}, "
        f"invalid={len(report.invalid_ohlc_times_ms)}"
    )
    print(f"CSV -> {csv_path}")
    print(f"Manifest -> {manifest_path}")
    return csv_path, manifest_path


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        run(args)
    except (ValueError, RuntimeError, httpx.HTTPError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
