from decimal import Decimal

import pytest

from src.backtesting.h1_strategy import (
    INTERVAL_15M_MS,
    INTERVAL_1H_MS,
    build_h1_features,
    calculate_ema,
    evaluate_h1_signal,
)
from src.market_data.models import Candle

D = Decimal


def candle(timestamp: int, interval: str, close: str) -> Candle:
    value = D(close)
    return Candle(
        symbol="BTCUSDT",
        interval=interval,
        open_time_ms=timestamp,
        open=value,
        high=value,
        low=value,
        close=value,
        base_volume=D("1"),
        quote_volume=value,
    )


def rising_series():
    hourly = tuple(
        candle(i * INTERVAL_1H_MS, "1h", str(100 + i * 10))
        for i in range(60)
    )
    fifteen = [
        candle(i * INTERVAL_15M_MS, "15m", str(100 + i))
        for i in range(240)
    ]
    # A one-candle pullback followed by a close back above both 15m EMAs.
    fifteen[238] = candle(238 * INTERVAL_15M_MS, "15m", "300")
    fifteen[239] = candle(239 * INTERVAL_15M_MS, "15m", "340")
    return tuple(fifteen), hourly


def falling_series():
    hourly = tuple(
        candle(i * INTERVAL_1H_MS, "1h", str(1000 - i * 10))
        for i in range(60)
    )
    fifteen = [
        candle(i * INTERVAL_15M_MS, "15m", str(1000 - i))
        for i in range(240)
    ]
    fifteen[238] = candle(238 * INTERVAL_15M_MS, "15m", "800")
    fifteen[239] = candle(239 * INTERVAL_15M_MS, "15m", "760")
    return tuple(fifteen), hourly


def test_ema_uses_sma_seed_then_recursive_decimal_updates():
    values = tuple(map(D, ("1", "2", "3", "4")))
    result = calculate_ema(values, 3)
    assert result == (None, None, D("2"), D("3"))

    
def test_ema_rejects_float_and_invalid_period():
    with pytest.raises(ValueError, match="Decimal"):
        calculate_ema((D("1"), 2.0), 2)
    with pytest.raises(ValueError, match="positive integer"):
        calculate_ema((D("1"),), 0)


def test_h1_emits_long_only_after_closed_hourly_uptrend_and_pullback_recapture():
    fifteen, hourly = rising_series()
    rows15, rows1h, features = build_h1_features(fifteen, hourly)
    signal = evaluate_h1_signal(
        candles_15m=rows15, candles_1h=rows1h, features=features,
        index_15m=239,
    )
    assert signal.decision == "LONG"
    assert signal.reason_code == "hourly_uptrend_pullback_recapture"
    assert signal.decision_timestamp_ms == 240 * INTERVAL_15M_MS
    assert signal.source_15m_open_ms == 239 * INTERVAL_15M_MS
    assert signal.source_1h_open_ms == 59 * INTERVAL_1H_MS


def test_h1_emits_short_only_after_closed_hourly_downtrend_and_pullback_recapture():
    fifteen, hourly = falling_series()
    rows15, rows1h, features = build_h1_features(fifteen, hourly)
    signal = evaluate_h1_signal(
        candles_15m=rows15, candles_1h=rows1h, features=features,
        index_15m=239,
    )
    assert signal.decision == "SHORT"
    assert signal.reason_code == "hourly_downtrend_pullback_recapture"


def test_currently_open_hourly_candle_is_never_used_as_context():
    fifteen, hourly = rising_series()
    rows15, rows1h, features = build_h1_features(fifteen, hourly)
    signal = evaluate_h1_signal(
        candles_15m=rows15, candles_1h=rows1h, features=features,
        index_15m=238,
    )
    assert signal.source_1h_open_ms == 58 * INTERVAL_1H_MS
    assert signal.decision_timestamp_ms == 239 * INTERVAL_15M_MS
    assert signal.source_1h_open_ms + INTERVAL_1H_MS <= signal.decision_timestamp_ms


def test_open_position_forces_no_trade():
    fifteen, hourly = rising_series()
    rows15, rows1h, features = build_h1_features(fifteen, hourly)
    signal = evaluate_h1_signal(
        candles_15m=rows15, candles_1h=rows1h, features=features,
        index_15m=239, position_open=True,
    )
    assert signal.decision == "NO_TRADE"
    assert signal.reason_code == "position_already_open"


def test_future_candle_mutation_cannot_change_past_signal():
    fifteen, hourly = rising_series()
    rows15, rows1h, features = build_h1_features(fifteen, hourly)
    original = evaluate_h1_signal(
        candles_15m=rows15, candles_1h=rows1h, features=features,
        index_15m=238,
    )

    changed_15m = list(fifteen)
    changed_15m[239] = candle(
        changed_15m[239].open_time_ms, "15m", "999999"
    )
    changed_1h = list(hourly)
    changed_1h[59] = candle(
        changed_1h[59].open_time_ms, "1h", "1"
    )
    future_rows15, future_rows1h, future_features = build_h1_features(
        changed_15m, changed_1h
    )
    unchanged = evaluate_h1_signal(
        candles_15m=future_rows15, candles_1h=future_rows1h,
        features=future_features, index_15m=238,
    )
    assert unchanged == original


def test_noncontinuous_or_misaligned_data_fails_closed():
    fifteen, hourly = rising_series()
    broken = list(fifteen)
    broken[10] = candle(11 * INTERVAL_15M_MS, "15m", "110")
    with pytest.raises(ValueError, match="continuous"):
        build_h1_features(broken, hourly)
    misaligned = list(hourly)
    misaligned[10] = candle(10 * INTERVAL_1H_MS + 1, "1h", "200")
    with pytest.raises(ValueError, match="misaligned"):
        build_h1_features(fifteen, misaligned)
