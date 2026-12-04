"""Data-quality checks and cross-source comparison for futures candles.

Cross-exchange comparisons are diagnostic only: another venue's prices must
never be substituted into Bybit candles or treated as the same market.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable

from src.market_data.models import Candle
from src.market_data.timeframes import find_missing_candles, interval_milliseconds


@dataclass(frozen=True, slots=True)
class CandleQualityReport:
    total: int
    invalid_ohlc_times_ms: tuple[int, ...]
    negative_volume_times_ms: tuple[int, ...]
    misaligned_times_ms: tuple[int, ...]
    missing_times_ms: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class CandleComparison:
    common_timestamps: int
    only_primary: tuple[int, ...]
    only_reference: tuple[int, ...]
    close_abs_differences: tuple[tuple[int, Decimal], ...]


def audit_candles(
    candles: Iterable[Candle],
    interval: str,
    start_time_ms: int,
    end_time_ms: int,
) -> CandleQualityReport:
    rows = list(candles)
    step = interval_milliseconds(interval)
    invalid = tuple(sorted(c.open_time_ms for c in rows if not c.ohlc_valid))
    negative = tuple(sorted(
        c.open_time_ms for c in rows
        if c.base_volume < 0 or c.quote_volume < 0
    ))
    misaligned = tuple(sorted(c.open_time_ms for c in rows if c.open_time_ms % step))
    missing = tuple(find_missing_candles(rows, interval, start_time_ms, end_time_ms))
    return CandleQualityReport(
        total=len(rows),
        invalid_ohlc_times_ms=invalid,
        negative_volume_times_ms=negative,
        misaligned_times_ms=misaligned,
        missing_times_ms=missing,
    )


def compare_candle_sets(
    primary: Iterable[Candle], reference: Iterable[Candle]
) -> CandleComparison:
    primary_by_time = {c.open_time_ms: c for c in primary}
    reference_by_time = {c.open_time_ms: c for c in reference}
    primary_times = set(primary_by_time)
    reference_times = set(reference_by_time)
    common = sorted(primary_times & reference_times)
    differences = tuple(
        (timestamp, abs(primary_by_time[timestamp].close - reference_by_time[timestamp].close))
        for timestamp in common
    )
    return CandleComparison(
        common_timestamps=len(common),
        only_primary=tuple(sorted(primary_times - reference_times)),
        only_reference=tuple(sorted(reference_times - primary_times)),
        close_abs_differences=differences,
    )



def classify_candle(candle: Candle, *, source_verified: bool = False) -> str:
    """Return valid, invalid or unverified without conflating structure and provenance.

    A candle is invalid when its OHLC, volumes or timestamp alignment fail.
    A structurally sound candle remains unverified until its source provenance is
    explicitly accepted by the caller. For the primary Bybit pipeline this means
    the row was parsed from the official V5 endpoint; structural validity does
    not prove that the exchange's historical database is error-free. Cross-venue
    price similarity alone is not source verification.
    """
    step = interval_milliseconds(candle.interval)
    structurally_valid = (
        candle.ohlc_valid
        and candle.base_volume >= 0
        and candle.quote_volume >= 0
        and candle.open_time_ms % step == 0
    )
    if not structurally_valid:
        return "invalid"
    return "valid" if source_verified else "unverified"
