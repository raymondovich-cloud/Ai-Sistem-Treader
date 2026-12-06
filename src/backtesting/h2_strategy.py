"""Frozen H2 Donchian breakout with prior-volume confirmation.

Signals are evaluated at completed Last Price 15m closes. Every rolling
feature excludes the decision candle itself. This module is pure Decimal
research logic and does not size or execute orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Sequence

from src.market_data.models import Candle

SignalSide = Literal["LONG", "SHORT", "NO_TRADE"]
INTERVAL_15M_MS = 15 * 60 * 1000
DONCHIAN_LOOKBACK = 32
VOLUME_LOOKBACK = 20
MINIMUM_VOLUME_MULTIPLE = Decimal("1.50")
LONG_CLOSE_LOCATION_MIN = Decimal("0.75")
SHORT_CLOSE_LOCATION_MAX = Decimal("0.25")
_ZERO = Decimal("0")


@dataclass(frozen=True, slots=True)
class H2FeatureSeries:
    """Prior-only rolling features aligned one-to-one with Last Price candles."""

    prior_high_32: tuple[Decimal | None, ...]
    prior_low_32: tuple[Decimal | None, ...]
    prior_mean_volume_20: tuple[Decimal | None, ...]


@dataclass(frozen=True, slots=True)
class H2Signal:
    """One explicit H2 decision made at a completed 15m candle close."""

    strategy_id: str
    strategy_version: str
    decision: SignalSide
    decision_timestamp_ms: int
    source_15m_open_ms: int
    reason_code: str
    close_15m: Decimal
    prior_high_32: Decimal | None
    prior_low_32: Decimal | None
    prior_mean_volume_20: Decimal | None
    volume_ratio: Decimal | None
    close_location: Decimal | None


def _validate_candles(candles: Sequence[Candle]) -> tuple[Candle, ...]:
    rows = tuple(candles)
    if not rows:
        raise ValueError("15m candle series cannot be empty")
    expected: int | None = None
    for row in rows:
        if not isinstance(row, Candle):
            raise ValueError("15m series must contain Candle values")
        if row.symbol != "BTCUSDT" or row.interval != "15m":
            raise ValueError("H2 requires BTCUSDT Last Price 15m candles")
        if (
            isinstance(row.open_time_ms, bool)
            or not isinstance(row.open_time_ms, int)
            or row.open_time_ms < 0
            or row.open_time_ms % INTERVAL_15M_MS
        ):
            raise ValueError("15m candle timestamp is invalid or misaligned")
        if expected is not None and row.open_time_ms != expected:
            raise ValueError("15m candle series must be continuous and ordered")
        prices = (row.open, row.high, row.low, row.close)
        if any(
            not isinstance(value, Decimal) or not value.is_finite() or value <= _ZERO
            for value in prices
        ):
            raise ValueError("15m OHLC prices must be finite positive Decimals")
        volumes = (row.base_volume, row.quote_volume)
        if any(
            not isinstance(value, Decimal) or not value.is_finite() or value < _ZERO
            for value in volumes
        ):
            raise ValueError("15m volumes must be finite non-negative Decimals")
        if not row.ohlc_valid:
            raise ValueError("15m candle has invalid OHLC")
        expected = row.open_time_ms + INTERVAL_15M_MS
    return rows


def build_h2_features(
    candles_15m: Sequence[Candle],
) -> tuple[tuple[Candle, ...], H2FeatureSeries]:
    """Build rolling extrema and volume means from candles strictly before N."""
    rows = _validate_candles(candles_15m)
    prior_highs: list[Decimal | None] = []
    prior_lows: list[Decimal | None] = []
    prior_mean_volumes: list[Decimal | None] = []

    for index in range(len(rows)):
        if index < DONCHIAN_LOOKBACK:
            prior_highs.append(None)
            prior_lows.append(None)
        else:
            window = rows[index - DONCHIAN_LOOKBACK:index]
            prior_highs.append(max(row.high for row in window))
            prior_lows.append(min(row.low for row in window))

        if index < VOLUME_LOOKBACK:
            prior_mean_volumes.append(None)
        else:
            volume_window = rows[index - VOLUME_LOOKBACK:index]
            prior_mean_volumes.append(
                sum((row.base_volume for row in volume_window), _ZERO)
                / Decimal(VOLUME_LOOKBACK)
            )

    return rows, H2FeatureSeries(
        prior_high_32=tuple(prior_highs),
        prior_low_32=tuple(prior_lows),
        prior_mean_volume_20=tuple(prior_mean_volumes),
    )


def evaluate_h2_signal(
    *,
    candles_15m: Sequence[Candle],
    features: H2FeatureSeries,
    index_15m: int,
    position_open: bool = False,
) -> H2Signal:
    """Evaluate one completed candle using only its prior 32/20 observations."""
    if isinstance(index_15m, bool) or not isinstance(index_15m, int):
        raise ValueError("index_15m must be an integer")
    if not 0 <= index_15m < len(candles_15m):
        raise ValueError("index_15m is outside the 15m candle series")
    if not isinstance(position_open, bool):
        raise ValueError("position_open must be a boolean")
    if (
        len(features.prior_high_32) != len(candles_15m)
        or len(features.prior_low_32) != len(candles_15m)
        or len(features.prior_mean_volume_20) != len(candles_15m)
    ):
        raise ValueError("H2 feature arrays must align exactly with the candle series")

    current = candles_15m[index_15m]
    prior_high = features.prior_high_32[index_15m]
    prior_low = features.prior_low_32[index_15m]
    prior_mean_volume = features.prior_mean_volume_20[index_15m]
    decision_timestamp_ms = current.open_time_ms + INTERVAL_15M_MS
    common = dict(
        strategy_id="H2",
        strategy_version="1.0.0",
        decision_timestamp_ms=decision_timestamp_ms,
        source_15m_open_ms=current.open_time_ms,
        close_15m=current.close,
        prior_high_32=prior_high,
        prior_low_32=prior_low,
        prior_mean_volume_20=prior_mean_volume,
    )

    def no_trade(
        reason: str,
        *,
        volume_ratio: Decimal | None = None,
        close_location: Decimal | None = None,
    ) -> H2Signal:
        return H2Signal(
            decision="NO_TRADE", reason_code=reason,
            volume_ratio=volume_ratio, close_location=close_location, **common,
        )

    if position_open:
        return no_trade("position_already_open")
    if prior_high is None or prior_low is None or prior_mean_volume is None:
        return no_trade("warmup_incomplete")
    if current.high == current.low:
        return no_trade("zero_range_signal_candle")
    if prior_mean_volume <= _ZERO:
        return no_trade("prior_mean_volume_zero")

    volume_ratio = current.base_volume / prior_mean_volume
    candle_range = current.high - current.low
    close_from_low = current.close - current.low
    close_location = close_from_low / candle_range
    if not volume_ratio.is_finite() or not close_location.is_finite():
        return no_trade("invalid_volume_or_close_location")

    # Compare against rational thresholds by cross-multiplication. This avoids
    # making a directional decision from a context-rounded Decimal quotient.
    volume_confirmed = (
        current.base_volume * Decimal("2")
        >= prior_mean_volume * Decimal("3")
    )
    if not volume_confirmed:
        return no_trade(
            "volume_confirmation_failed",
            volume_ratio=volume_ratio, close_location=close_location,
        )

    long_close_confirmed = (
        close_from_low * Decimal("4") >= candle_range * Decimal("3")
    )
    short_close_confirmed = (
        close_from_low * Decimal("4") <= candle_range
    )
    long_setup = current.close > prior_high and long_close_confirmed
    short_setup = current.close < prior_low and short_close_confirmed
    if long_setup and short_setup:
        return no_trade(
            "conflicting_directional_rules",
            volume_ratio=volume_ratio, close_location=close_location,
        )
    if long_setup:
        return H2Signal(
            decision="LONG", reason_code="donchian_breakout_volume_confirmed",
            volume_ratio=volume_ratio, close_location=close_location, **common,
        )
    if short_setup:
        return H2Signal(
            decision="SHORT", reason_code="donchian_breakdown_volume_confirmed",
            volume_ratio=volume_ratio, close_location=close_location, **common,
        )
    return no_trade(
        "no_complete_h2_setup",
        volume_ratio=volume_ratio, close_location=close_location,
    )
