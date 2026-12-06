"""Decimal EMA-crossover / ATR-stop signal generation for the legacy baseline.

This module emits strategy decisions only. It does not size positions, create
fills, calculate PnL, or simulate account state.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Sequence

from src.backtesting.strategy_contract import StrategyDecision
from src.market_data.models import Candle

_ZERO = Decimal("0")
_ONE = Decimal("1")
_TWO = Decimal("2")
_INTERVAL_MS = {
    "1m": 60_000,
    "3m": 180_000,
    "5m": 300_000,
    "15m": 900_000,
    "30m": 1_800_000,
    "1h": 3_600_000,
    "2h": 7_200_000,
    "4h": 14_400_000,
    "6h": 21_600_000,
    "12h": 43_200_000,
    "1d": 86_400_000,
}


def _ema(values: Sequence[Decimal], period: int) -> tuple[Decimal | None, ...]:
    result: list[Decimal | None] = [None] * len(values)
    if len(values) < period:
        return tuple(result)
    current = sum(values[:period], _ZERO) / Decimal(period)
    result[period - 1] = current
    alpha = _TWO / Decimal(period + 1)
    for index in range(period, len(values)):
        current = alpha * values[index] + (_ONE - alpha) * current
        result[index] = current
    return tuple(result)


def _atr(candles: Sequence[Candle], period: int) -> tuple[Decimal | None, ...]:
    true_ranges: list[Decimal] = []
    for index, candle in enumerate(candles):
        if index == 0:
            true_ranges.append(candle.high - candle.low)
            continue
        previous_close = candles[index - 1].close
        true_ranges.append(max(
            candle.high - candle.low,
            abs(candle.high - previous_close),
            abs(candle.low - previous_close),
        ))
    result: list[Decimal | None] = [None] * len(candles)
    if len(candles) < period:
        return tuple(result)
    current = sum(true_ranges[:period], _ZERO) / Decimal(period)
    result[period - 1] = current
    for index in range(period, len(candles)):
        current = (
            Decimal(period - 1) * current + true_ranges[index]
        ) / Decimal(period)
        result[index] = current
    return tuple(result)



def generate_ema_atr_decisions(
    candles: Sequence[Candle],
    *,
    interval_ms: int,
    fast_ema: int = 20,
    slow_ema: int = 50,
    atr_period: int = 14,
    stop_atr_multiple: Decimal = Decimal("2"),
) -> tuple[StrategyDecision, ...]:
    """Return all completed-candle EMA crosses with ATR-derived stop distance."""
    if isinstance(interval_ms, bool) or not isinstance(interval_ms, int) or interval_ms <= 0:
        raise ValueError("interval_ms must be a positive integer")
    if any(isinstance(period, bool) or not isinstance(period, int) or period < 2
           for period in (fast_ema, slow_ema, atr_period)):
        raise ValueError("indicator periods must be integers >= 2")
    if slow_ema <= fast_ema:
        raise ValueError("slow_ema must be greater than fast_ema")
    if not isinstance(stop_atr_multiple, Decimal) or not stop_atr_multiple.is_finite() or stop_atr_multiple <= _ZERO:
        raise ValueError("stop_atr_multiple must be a positive finite Decimal")
    if len(candles) < max(slow_ema, atr_period) + 2:
        raise ValueError("not enough candles for configured indicators")

    symbol = candles[0].symbol
    previous_timestamp: int | None = None
    expected_interval = candles[0].interval
    if _INTERVAL_MS.get(expected_interval) != interval_ms:
        raise ValueError("candle interval label does not match interval_ms")
    for candle in candles:
        if candle.symbol != symbol:
            raise ValueError("EMA/ATR strategy accepts exactly one symbol")
        if not isinstance(candle.interval, str) or not candle.interval:
            raise ValueError("candle interval must be present")
        if candle.interval != expected_interval:
            raise ValueError("all candles must use the same interval")
        if (isinstance(candle.open_time_ms, bool) or not isinstance(candle.open_time_ms, int)
                or candle.open_time_ms < 0 or candle.open_time_ms % interval_ms):
            raise ValueError("candle timestamp must be a non-negative aligned integer")
        if previous_timestamp is not None and candle.open_time_ms - previous_timestamp != interval_ms:
            raise ValueError("candles must form a continuous, evenly spaced time series")
        values = (
            candle.open, candle.high, candle.low, candle.close,
            candle.base_volume, candle.quote_volume,
        )
        if any(not isinstance(value, Decimal) or not value.is_finite() for value in values):
            raise ValueError(f"non-finite or non-Decimal candle value at {candle.open_time_ms}")
        if min(candle.open, candle.high, candle.low, candle.close) <= _ZERO:
            raise ValueError(f"non-positive OHLC at {candle.open_time_ms}")
        if candle.high < max(candle.open, candle.close, candle.low) or candle.low > min(candle.open, candle.close, candle.high):
            raise ValueError(f"invalid OHLC at {candle.open_time_ms}")
        if candle.base_volume < _ZERO or candle.quote_volume < _ZERO:
            raise ValueError(f"negative volume at {candle.open_time_ms}")
        previous_timestamp = candle.open_time_ms

    closes = tuple(candle.close for candle in candles)
    fast = _ema(closes, fast_ema)
    slow = _ema(closes, slow_ema)
    atr = _atr(candles, atr_period)
    decisions: list[StrategyDecision] = []

    for index, candle in enumerate(candles[:-1]):
        if (
            index == 0
            or fast[index - 1] is None
            or slow[index - 1] is None
            or fast[index] is None
            or slow[index] is None
            or atr[index] is None
        ):
            continue
        previous_diff = fast[index - 1] - slow[index - 1]
        current_diff = fast[index] - slow[index]
        side = None
        reason = ""
        if previous_diff <= _ZERO < current_diff:
            side = "LONG"
            reason = "ema_bullish_cross"
        elif previous_diff >= _ZERO > current_diff:
            side = "SHORT"
            reason = "ema_bearish_cross"
        if side is None:
            continue
        decisions.append(StrategyDecision(
            strategy_id="LEGACY_EMA_ATR",
            strategy_version="1.0.0",
            decision=side,
            source_candle_open_ms=candle.open_time_ms,
            decision_timestamp_ms=candle.open_time_ms + interval_ms,
            reason_code=reason,
            stop_distance=atr[index] * stop_atr_multiple,
        ))
    return tuple(decisions)
