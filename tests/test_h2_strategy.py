from decimal import Decimal

import pytest

from src.backtesting.h2_strategy import (
    INTERVAL_15M_MS,
    build_h2_features,
    evaluate_h2_signal,
)
from src.market_data.models import Candle

D = Decimal


def candle(
    index: int,
    *,
    open_price: str = "100",
    high: str = "101",
    low: str = "99",
    close: str = "100",
    volume: str = "100",
) -> Candle:
    return Candle(
        symbol="BTCUSDT",
        interval="15m",
        open_time_ms=index * INTERVAL_15M_MS,
        open=D(open_price),
        high=D(high),
        low=D(low),
        close=D(close),
        base_volume=D(volume),
        quote_volume=D(volume) * D(close),
    )


def baseline(count: int = 36) -> list[Candle]:
    return [candle(i) for i in range(count)]


def test_h2_long_requires_strict_breakout_close_location_and_volume():
    rows = baseline()
    rows[32] = candle(
        32, open_price="101", high="106", low="100", close="105",
        volume="150",
    )
    validated, features = build_h2_features(rows)
    signal = evaluate_h2_signal(
        candles_15m=validated, features=features, index_15m=32,
    )
    assert signal.decision == "LONG"
    assert signal.reason_code == "donchian_breakout_volume_confirmed"
    assert signal.decision_timestamp_ms == 33 * INTERVAL_15M_MS
    assert signal.prior_high_32 == D("101")
    assert signal.prior_mean_volume_20 == D("100")
    assert signal.volume_ratio == D("1.5")
    assert signal.close_location == D("5") / D("6")


def test_h2_short_uses_prior_low_and_lower_quarter_close():
    rows = baseline()
    rows[32] = candle(
        32, open_price="99", high="100", low="94", close="95",
        volume="150",
    )
    validated, features = build_h2_features(rows)
    signal = evaluate_h2_signal(
        candles_15m=validated, features=features, index_15m=32,
    )
    assert signal.decision == "SHORT"
    assert signal.reason_code == "donchian_breakdown_volume_confirmed"
    assert signal.prior_low_32 == D("99")
    assert signal.close_location == D("1") / D("6")


def test_h2_uses_exact_inclusive_thresholds():
    rows = baseline()
    rows[32] = candle(
        32, open_price="101", high="109", low="100", close="106.75",
        volume="150",
    )
    validated, features = build_h2_features(rows)
    signal = evaluate_h2_signal(
        candles_15m=validated, features=features, index_15m=32,
    )
    assert signal.decision == "LONG"
    assert signal.close_location == D("0.75")

    rows = baseline()
    rows[32] = candle(
        32, open_price="99", high="102", low="94", close="96",
        volume="150",
    )
    validated, features = build_h2_features(rows)
    signal = evaluate_h2_signal(
        candles_15m=validated, features=features, index_15m=32,
    )
    assert signal.decision == "SHORT"
    assert signal.close_location == D("0.25")


def test_h2_rejects_non_strict_breakout_and_insufficient_volume():
    rows = baseline()
    rows[32] = candle(
        32, open_price="100", high="103", low="99", close="101",
        volume="200",
    )
    validated, features = build_h2_features(rows)
    signal = evaluate_h2_signal(
        candles_15m=validated, features=features, index_15m=32,
    )
    assert signal.decision == "NO_TRADE"
    assert signal.reason_code == "no_complete_h2_setup"

    rows[32] = candle(
        32, open_price="101", high="106", low="100", close="105",
        volume="149.999",
    )
    validated, features = build_h2_features(rows)
    signal = evaluate_h2_signal(
        candles_15m=validated, features=features, index_15m=32,
    )
    assert signal.decision == "NO_TRADE"
    assert signal.reason_code == "volume_confirmation_failed"


def test_h2_warmup_zero_range_zero_volume_and_open_position_fail_closed():
    rows = baseline()
    validated, features = build_h2_features(rows)
    assert evaluate_h2_signal(
        candles_15m=validated, features=features, index_15m=31,
    ).reason_code == "warmup_incomplete"

    rows[32] = candle(
        32, open_price="100", high="100", low="100", close="100",
        volume="200",
    )
    validated, features = build_h2_features(rows)
    assert evaluate_h2_signal(
        candles_15m=validated, features=features, index_15m=32,
    ).reason_code == "zero_range_signal_candle"

    rows = baseline()
    for index in range(12, 32):
        rows[index] = candle(index, volume="0")
    rows[32] = candle(
        32, open_price="101", high="106", low="100", close="105",
        volume="200",
    )
    validated, features = build_h2_features(rows)
    assert evaluate_h2_signal(
        candles_15m=validated, features=features, index_15m=32,
    ).reason_code == "prior_mean_volume_zero"

    rows = baseline()
    validated, features = build_h2_features(rows)
    assert evaluate_h2_signal(
        candles_15m=validated, features=features, index_15m=32,
        position_open=True,
    ).reason_code == "position_already_open"


def test_h2_features_exclude_signal_candle_and_future_candles():
    rows = baseline()
    rows[32] = candle(
        32, open_price="101", high="106", low="100", close="105",
        volume="150",
    )
    validated, features = build_h2_features(rows)
    original = evaluate_h2_signal(
        candles_15m=validated, features=features, index_15m=32,
    )

    changed_signal_candle = list(rows)
    changed_signal_candle[32] = candle(
        32, open_price="101", high="1000", low="1", close="999",
        volume="999999",
    )
    changed_rows, changed_features = build_h2_features(changed_signal_candle)
    # The signal candle changes the signal inputs, but cannot contaminate its
    # own prior-only Donchian and volume reference features.
    assert changed_features.prior_high_32[32] == features.prior_high_32[32]
    assert changed_features.prior_low_32[32] == features.prior_low_32[32]
    assert changed_features.prior_mean_volume_20[32] == features.prior_mean_volume_20[32]
    assert changed_features.prior_high_32[32] == D("101")
    assert changed_features.prior_mean_volume_20[32] == D("100")

    changed_future = list(rows)
    changed_future[33] = candle(
        33, open_price="100", high="2000", low="1", close="1500",
        volume="999999",
    )
    future_rows, future_features = build_h2_features(changed_future)
    future_signal = evaluate_h2_signal(
        candles_15m=future_rows, features=future_features, index_15m=32,
    )
    assert future_signal == original


def test_h2_rejects_gaps_wrong_symbol_invalid_volume_and_misaligned_data():
    rows = baseline()
    rows[10] = candle(11)
    with pytest.raises(ValueError, match="continuous"):
        build_h2_features(rows)

    rows = baseline()
    rows[10] = Candle(
        symbol="ETHUSDT", interval="15m", open_time_ms=10 * INTERVAL_15M_MS,
        open=D("100"), high=D("101"), low=D("99"), close=D("100"),
        base_volume=D("100"), quote_volume=D("10000"),
    )
    with pytest.raises(ValueError, match="BTCUSDT"):
        build_h2_features(rows)

    rows = baseline()
    rows[10] = Candle(
        symbol="BTCUSDT", interval="15m", open_time_ms=10 * INTERVAL_15M_MS,
        open=D("100"), high=D("101"), low=D("99"), close=D("100"),
        base_volume=D("-1"), quote_volume=D("10000"),
    )
    with pytest.raises(ValueError, match="volumes"):
        build_h2_features(rows)

    rows = baseline()
    rows[10] = Candle(
        symbol="BTCUSDT", interval="15m", open_time_ms=10 * INTERVAL_15M_MS + 1,
        open=D("100"), high=D("101"), low=D("99"), close=D("100"),
        base_volume=D("100"), quote_volume=D("10000"),
    )
    with pytest.raises(ValueError, match="misaligned"):
        build_h2_features(rows)
