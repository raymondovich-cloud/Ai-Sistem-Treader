"""CSV persistence for normalized historical futures candles."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

from src.exchange.bitunix_public_client import Candle
from src.market_data.data_quality import classify_candle

CSV_COLUMNS = (
    "timestamp", "timestamp_ms", "symbol", "interval", "open", "high",
    "low", "close", "base_volume", "quote_volume", "ohlc_valid",
    "quality_status",
)


def _is_backtest_eligible(candle: Candle, *, source_verified: bool = False) -> bool:
    """Only explicitly verified, structurally valid candles may enter backtests."""
    return classify_candle(candle, source_verified=source_verified) == "valid"


def write_candles_csv(
    candles: list[Candle],
    output_path: str | Path,
    *,
    quality_status: str | None = None,
) -> Path:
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
                "quality_status": quality_status or classify_candle(candle),
            })
    return path


def write_quality_split(
    candles: list[Candle],
    output_path: str | Path,
    *,
    verified_timestamps: set[int] | None = None,
) -> tuple[Path, Path | None, Path | None]:
    """Separate verified, unverified and invalid candles into distinct files.

    The default is deliberately conservative: no candle is source-verified
    merely because it passes OHLC checks. Callers must provide timestamps
    backed by explicit same-series verification before rows enter the
    backtest-eligible primary CSV.
    """
    verified = verified_timestamps or set()
    ordered = sorted(candles, key=lambda candle: candle.open_time_ms)
    valid = [
        candle for candle in ordered
        if _is_backtest_eligible(candle, source_verified=candle.open_time_ms in verified)
    ]
    unverified = [
        candle for candle in ordered
        if classify_candle(candle) == "unverified"
        and candle.open_time_ms not in verified
    ]
    invalid = [candle for candle in ordered if classify_candle(candle) == "invalid"]

    clean_path = write_candles_csv(valid, output_path, quality_status="valid")
    path = Path(output_path)
    quarantine_path = path.with_name(f"{path.stem}_quarantine{path.suffix}")
    unverified_path = path.with_name(f"{path.stem}_unverified{path.suffix}")

    if invalid:
        write_candles_csv(invalid, quarantine_path, quality_status="invalid")
    else:
        quarantine_path.unlink(missing_ok=True)

    if unverified:
        write_candles_csv(unverified, unverified_path, quality_status="unverified")
    else:
        unverified_path.unlink(missing_ok=True)

    return (
        clean_path,
        quarantine_path if invalid else None,
        unverified_path if unverified else None,
    )
