"""CSV persistence for normalized historical futures candles."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

from src.exchange.bitunix_public_client import Candle
from src.market_data.history_downloader import interval_milliseconds

CSV_COLUMNS = (
    "timestamp", "timestamp_ms", "symbol", "interval", "open", "high",
    "low", "close", "base_volume", "quote_volume", "ohlc_valid",
)


def _is_backtest_eligible(candle: Candle) -> bool:
    """Reject malformed OHLC, negative volumes and non-aligned timestamps."""
    return (
        candle.ohlc_valid
        and candle.base_volume >= 0
        and candle.quote_volume >= 0
        and candle.open_time_ms % interval_milliseconds(candle.interval) == 0
    )


def write_candles_csv(candles: list[Candle], output_path: str | Path) -> Path:
    """Write candles in ascending order with an ISO-8601 UTC timestamp."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(candles, key=lambda candle: candle.open_time_ms)

    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for candle in ordered:
            timestamp = datetime.fromtimestamp(
                candle.open_time_ms / 1000, tz=timezone.utc
            ).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            writer.writerow({
                "timestamp": timestamp,
                "timestamp_ms": candle.open_time_ms,
                "symbol": candle.symbol,
                "interval": candle.interval,
                "open": str(candle.open),
                "high": str(candle.high),
                "low": str(candle.low),
                "close": str(candle.close),
                "base_volume": str(candle.base_volume),
                "quote_volume": str(candle.quote_volume),
                "ohlc_valid": str(candle.ohlc_valid).lower(),
            })
    return path


def write_quality_split(
    candles: list[Candle], output_path: str | Path
) -> tuple[Path, Path | None]:
    """Write eligible rows to backtest CSV and preserve every rejected row."""
    ordered = sorted(candles, key=lambda candle: candle.open_time_ms)
    clean = [candle for candle in ordered if _is_backtest_eligible(candle)]
    rejected = [candle for candle in ordered if not _is_backtest_eligible(candle)]

    clean_path = write_candles_csv(clean, output_path)
    path = Path(output_path)
    quarantine_path = path.with_name(f"{path.stem}_quarantine{path.suffix}")
    if not rejected:
        # Do not leave a stale quarantine from an earlier download at this path.
        quarantine_path.unlink(missing_ok=True)
        return clean_path, None

    write_candles_csv(rejected, quarantine_path)
    return clean_path, quarantine_path
