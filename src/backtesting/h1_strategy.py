"""Frozen H1 EMA pullback-recapture signal model.

Signals are evaluated only at completed 15m closes. The hourly context is
selected by its completed close timestamp, never by its candle-open label.
This module is pure Decimal research logic; it does not size or execute orders.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Sequence

from src.market_data.models import Candle

SignalSide = Literal["LONG", "SHORT", "NO_TRADE"]
INTERVAL_15M_MS = 15 * 60 * 1000
INTERVAL_1H_MS = 60 * 60 * 1000
_ZERO = Decimal("0")
_ONE = Decimal("1")


@dataclass(frozen=True, slots=True)
class H1FeatureSeries:
    """Causal EMA values aligned one-to-one with the source candle arrays."""

    ema20_15m: tuple[Decimal | None, ...]
    ema50_15m: tuple[Decimal | None, ...]
    ema20_1h: tuple[Decimal | None, ...]
    ema50_1h: tuple[Decimal | None, ...]
    hourly_close_times_ms: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class H1Signal:
    """One explicit H1 decision at the close of a 15m candle."""

    strategy_id: str
    strategy_version: str
    decision: SignalSide
    decision_timestamp_ms: int
    source_15m_open_ms: int
    source_1h_open_ms: int | None
    reason_code: str
    close_15m: Decimal
    ema20_15m: Decimal | None
    ema50_15m: Decimal | None
    previous_close_15m: Decimal | None
    previous_ema20_15m: Decimal | None
    close_1h: Decimal | None
    ema20_1h: Decimal | None
    ema50_1h: Decimal | None


def _validate_candles(
    candles: Sequence[Candle], *, interval: str, interval_ms: int,
) -> tuple[Candle, ...]:
    rows = tuple(candles)
    if not rows:
        raise ValueError(f"{interval} candle series cannot be empty")
    expected: int | None = None
    for row in rows:
        if not isinstance(row, Candle):
            raise ValueError(f"{interval} series must contain Candle values")
        if row.symbol != "BTCUSDT" or row.interval != interval:
            raise ValueError(f"{interval} series contains the wrong symbol or interval")
        if (
            isinstance(row.open_time_ms, bool)
            or not isinstance(row.open_time_ms, int)
            or row.open_time_ms < 0
            or row.open_time_ms % interval_ms
        ):
            raise ValueError(f"{interval} candle timestamp is invalid or misaligned")
        if expected is not None and row.open_time_ms != expected:
            raise ValueError(f"{interval} candle series must be continuous and ordered")
        prices = (row.open, row.high, row.low, row.close)
        if any(not isinstance(value, Decimal) or not value.is_finite() or value <= _ZERO for value in prices):
            raise ValueError(f"{interval} candle prices must be finite positive Decimals")
        if not row.ohlc_valid:
            raise ValueError(f"{interval} candle has invalid OHLC")
        expected = row.open_time_ms + interval_ms
    return rows


def calculate_ema(closes: Sequence[Decimal], period: int) -> tuple[Decimal | None, ...]:
    """EMA with SMA seed at observation N and recursive updates thereafter."""
    if isinstance(period, bool) or not isinstance(period, int) or period < 1:
        raise ValueError("EMA period must be a positive integer")
    values = tuple(closes)
    for value in values:
        if not isinstance(value, Decimal) or not value.is_finite() or value <= _ZERO:
            raise ValueError("EMA closes must be finite positive Decimal values")
    if len(values) < period:
        return (None,) * len(values)

    alpha = Decimal("2") / Decimal(period + 1)
    seed = sum(values[:period], _ZERO) / Decimal(period)
    result: list[Decimal | None] = [None] * (period - 1)
    result.append(seed)
    previous = seed
    for close in values[period:]:
        previous = alpha * close + (_ONE - alpha) * previous
        result.append(previous)
    return tuple(result)


def build_h1_features(
    candles_15m: Sequence[Candle], candles_1h: Sequence[Candle],
) -> tuple[tuple[Candle, ...], tuple[Candle, ...], H1FeatureSeries]:
    """Validate both causal series and calculate their fixed EMA20/EMA50."""
    rows_15m = _validate_candles(
        candles_15m, interval="15m", interval_ms=INTERVAL_15M_MS,
    )
    rows_1h = _validate_candles(
        candles_1h, interval="1h", interval_ms=INTERVAL_1H_MS,
    )
    features = H1FeatureSeries(
        ema20_15m=calculate_ema(tuple(row.close for row in rows_15m), 20),
        ema50_15m=calculate_ema(tuple(row.close for row in rows_15m), 50),
        ema20_1h=calculate_ema(tuple(row.close for row in rows_1h), 20),
        ema50_1h=calculate_ema(tuple(row.close for row in rows_1h), 50),
        hourly_close_times_ms=tuple(
            row.open_time_ms + INTERVAL_1H_MS for row in rows_1h
        ),
    )
    return rows_15m, rows_1h, features


def evaluate_h1_signal(
    *,
    candles_15m: Sequence[Candle],
    candles_1h: Sequence[Candle],
    features: H1FeatureSeries,
    index_15m: int,
    position_open: bool = False,
) -> H1Signal:
    """Evaluate one completed 15m candle using only completed hourly context."""
    if isinstance(index_15m, bool) or not isinstance(index_15m, int):
        raise ValueError("index_15m must be an integer")
    if not 0 <= index_15m < len(candles_15m):
        raise ValueError("index_15m is outside the 15m candle series")
    if not isinstance(position_open, bool):
        raise ValueError("position_open must be a boolean")
    if (
        len(features.ema20_15m) != len(candles_15m)
        or len(features.ema50_15m) != len(candles_15m)
        or len(features.ema20_1h) != len(candles_1h)
        or len(features.ema50_1h) != len(candles_1h)
    ):
        raise ValueError("feature arrays must align exactly with their candle series")

    current = candles_15m[index_15m]
    decision_ms = current.open_time_ms + INTERVAL_15M_MS
    if len(features.hourly_close_times_ms) != len(candles_1h):
        raise ValueError("hourly close-time index must align with 1h candles")
    hourly_index = bisect_right(features.hourly_close_times_ms, decision_ms) - 1
    hourly = candles_1h[hourly_index] if hourly_index >= 0 else None

    current_ema20 = features.ema20_15m[index_15m]
    current_ema50 = features.ema50_15m[index_15m]
    previous = candles_15m[index_15m - 1] if index_15m > 0 else None
    previous_ema20 = (
        features.ema20_15m[index_15m - 1] if index_15m > 0 else None
    )
    hourly_ema20 = features.ema20_1h[hourly_index] if hourly_index >= 0 else None
    hourly_ema50 = features.ema50_1h[hourly_index] if hourly_index >= 0 else None

    common = dict(
        strategy_id="H1",
        strategy_version="1.0.0",
        decision_timestamp_ms=decision_ms,
        source_15m_open_ms=current.open_time_ms,
        source_1h_open_ms=hourly.open_time_ms if hourly else None,
        close_15m=current.close,
        ema20_15m=current_ema20,
        ema50_15m=current_ema50,
        previous_close_15m=previous.close if previous else None,
        previous_ema20_15m=previous_ema20,
        close_1h=hourly.close if hourly else None,
        ema20_1h=hourly_ema20,
        ema50_1h=hourly_ema50,
    )

    def no_trade(reason: str) -> H1Signal:
        return H1Signal(decision="NO_TRADE", reason_code=reason, **common)

    if position_open:
        return no_trade("position_already_open")
    if (
        previous is None
        or current_ema20 is None
        or current_ema50 is None
        or previous_ema20 is None
        or hourly is None
        or hourly_ema20 is None
        or hourly_ema50 is None
    ):
        return no_trade("warmup_or_closed_hourly_context_incomplete")

    long_context = hourly_ema20 > hourly_ema50 and hourly.close > hourly_ema20
    short_context = hourly_ema20 < hourly_ema50 and hourly.close < hourly_ema20
    long_setup = (
        long_context
        and previous.close <= previous_ema20
        and current.close > current_ema20
        and current.close > current_ema50
    )
    short_setup = (
        short_context
        and previous.close >= previous_ema20
        and current.close < current_ema20
        and current.close < current_ema50
    )

    if long_setup and short_setup:
        return no_trade("conflicting_directional_rules")
    if long_setup:
        return H1Signal(decision="LONG", reason_code="hourly_uptrend_pullback_recapture", **common)
    if short_setup:
        return H1Signal(decision="SHORT", reason_code="hourly_downtrend_pullback_recapture", **common)
    return no_trade("no_complete_h1_setup")
