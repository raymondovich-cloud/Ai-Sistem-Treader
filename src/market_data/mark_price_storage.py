"""Quality validation and reproducible CSV/manifest persistence for Bybit Mark Price."""

from __future__ import annotations

import csv
import hashlib
import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from src.backtesting.bybit_market_data import MarkPriceBar
from src.market_data.timeframes import interval_milliseconds

MARK_PRICE_CSV_COLUMNS = (
    "timestamp", "timestamp_ms", "exchange", "category", "symbol",
    "price_type", "interval", "open", "high", "low", "close",
    "quality_status",
)


@dataclass(frozen=True, slots=True)
class MarkPriceQualityReport:
    total_rows: int
    invalid_ohlc_times_ms: tuple[int, ...]
    misaligned_times_ms: tuple[int, ...]
    out_of_range_times_ms: tuple[int, ...]
    duplicate_times_ms: tuple[int, ...]
    conflicting_duplicate_times_ms: tuple[int, ...]
    missing_times_ms: tuple[int, ...]

    @property
    def is_complete_and_valid(self) -> bool:
        return not any((
            self.invalid_ohlc_times_ms,
            self.misaligned_times_ms,
            self.out_of_range_times_ms,
            self.duplicate_times_ms,
            self.conflicting_duplicate_times_ms,
            self.missing_times_ms,
        ))


def audit_mark_price_bars(
    bars: Iterable[MarkPriceBar],
    interval: str,
    start_time_ms: int,
    end_time_ms_exclusive: int,
) -> MarkPriceQualityReport:
    """Audit an inclusive-start/exclusive-end UTC range without filling gaps."""
    step = interval_milliseconds(interval)
    if start_time_ms < 0 or end_time_ms_exclusive <= start_time_ms:
        raise ValueError("invalid Mark Price audit range")
    if start_time_ms % step or end_time_ms_exclusive % step:
        raise ValueError("Mark Price audit range must be candle-aligned")

    rows = list(bars)
    invalid: set[int] = set()
    misaligned: set[int] = set()
    out_of_range: set[int] = set()
    duplicates: set[int] = set()
    conflicts: set[int] = set()
    seen: dict[int, MarkPriceBar] = {}

    for bar in rows:
        timestamp = bar.timestamp_ms
        if timestamp < start_time_ms or timestamp >= end_time_ms_exclusive:
            out_of_range.add(timestamp)
        if timestamp % step:
            misaligned.add(timestamp)
        if (
            min(bar.open, bar.high, bar.low, bar.close) <= 0
            or bar.high < max(bar.open, bar.close, bar.low)
            or bar.low > min(bar.open, bar.close)
        ):
            invalid.add(timestamp)
        previous = seen.get(timestamp)
        if previous is not None:
            duplicates.add(timestamp)
            if previous != bar:
                conflicts.add(timestamp)
        else:
            seen[timestamp] = bar

    expected = set(range(start_time_ms, end_time_ms_exclusive, step))
    actual = set(seen)
    missing = expected - actual
    return MarkPriceQualityReport(
        total_rows=len(rows),
        invalid_ohlc_times_ms=tuple(sorted(invalid)),
        misaligned_times_ms=tuple(sorted(misaligned)),
        out_of_range_times_ms=tuple(sorted(out_of_range)),
        duplicate_times_ms=tuple(sorted(duplicates)),
        conflicting_duplicate_times_ms=tuple(sorted(conflicts)),
        missing_times_ms=tuple(sorted(missing)),
    )


def write_mark_price_dataset(
    bars: Iterable[MarkPriceBar],
    output_path: str | Path,
    *,
    symbol: str,
    interval: str,
    start_time_ms: int,
    end_time_ms_exclusive: int,
    retrieved_at: datetime | None = None,
    code_version: str | None = None,
) -> tuple[Path, Path, MarkPriceQualityReport]:
    """Persist only a complete, structurally valid Mark Price series.

    The CSV and JSON manifest are written via temporary files and atomically
    replaced. The manifest hash identifies the exact CSV bytes.
    """
    if symbol != "BTCUSDT":
        raise ValueError("this research dataset currently permits BTCUSDT only")
    step = interval_milliseconds(interval)
    if start_time_ms % step or end_time_ms_exclusive % step:
        raise ValueError("Mark Price range must be candle-aligned")
    rows = list(bars)
    report = audit_mark_price_bars(rows, interval, start_time_ms, end_time_ms_exclusive)
    if not report.is_complete_and_valid:
        raise ValueError("refusing to persist incomplete or invalid Mark Price data")

    ordered = sorted(rows, key=lambda bar: bar.timestamp_ms)
    if len(ordered) != report.total_rows:
        raise ValueError("Mark Price row count changed during normalization")

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path = path.with_suffix(".manifest.json")
    csv_tmp = path.with_name(path.name + ".tmp")
    manifest_tmp = manifest_path.with_name(manifest_path.name + ".tmp")

    retrieved = retrieved_at or datetime.now(timezone.utc)
    if retrieved.tzinfo is None:
        raise ValueError("retrieved_at must be timezone-aware")
    retrieved_utc = retrieved.astimezone(timezone.utc)

    try:
        with csv_tmp.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=MARK_PRICE_CSV_COLUMNS)
            writer.writeheader()
            for bar in ordered:
                timestamp = datetime.fromtimestamp(
                    bar.timestamp_ms / 1000, tz=timezone.utc
                ).isoformat(timespec="milliseconds").replace("+00:00", "Z")
                writer.writerow({
                    "timestamp": timestamp,
                    "timestamp_ms": bar.timestamp_ms,
                    "exchange": "bybit",
                    "category": "linear",
                    "symbol": symbol,
                    "price_type": "MARK_PRICE",
                    "interval": interval,
                    "open": str(bar.open),
                    "high": str(bar.high),
                    "low": str(bar.low),
                    "close": str(bar.close),
                    "quality_status": "valid",
                })

        digest = hashlib.sha256(csv_tmp.read_bytes()).hexdigest()
        manifest = {
            "schema_version": 1,
            "exchange": "bybit",
            "api_version": "V5",
            "endpoint": "/v5/market/mark-price-kline",
            "category": "linear",
            "symbol": symbol,
            "price_type": "MARK_PRICE",
            "interval": interval,
            "range_semantics": "[start_inclusive, end_exclusive)",
            "requested_start_time_ms": start_time_ms,
            "requested_end_time_ms_exclusive": end_time_ms_exclusive,
            "first_candle_open_time_ms": ordered[0].timestamp_ms,
            "last_candle_open_time_ms": ordered[-1].timestamp_ms,
            "retrieved_at_utc": retrieved_utc.isoformat().replace("+00:00", "Z"),
            "code_version": code_version or os.getenv("GITHUB_SHA") or "unknown",
            "row_count": len(ordered),
            "quality": {
                "complete_and_valid": report.is_complete_and_valid,
                "invalid_ohlc_count": len(report.invalid_ohlc_times_ms),
                "misaligned_count": len(report.misaligned_times_ms),
                "out_of_range_count": len(report.out_of_range_times_ms),
                "duplicate_count": len(report.duplicate_times_ms),
                "conflicting_duplicate_count": len(report.conflicting_duplicate_times_ms),
                "missing_count": len(report.missing_times_ms),
            },
            "csv_sha256": digest,
            "source_verification": (
                "Rows were returned by the official Bybit V5 Mark Price Kline endpoint "
                "and passed local structural/range checks; this does not certify "
                "the exchange's historical database as error-free."
            ),
        }
        manifest_tmp.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(csv_tmp, path)
        os.replace(manifest_tmp, manifest_path)
    finally:
        csv_tmp.unlink(missing_ok=True)
        manifest_tmp.unlink(missing_ok=True)

    return path, manifest_path, report
