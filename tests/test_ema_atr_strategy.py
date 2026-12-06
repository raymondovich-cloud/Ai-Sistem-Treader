from decimal import Decimal

import pytest

from src.backtesting.ema_atr_strategy import generate_ema_atr_decisions
from src.backtesting.engine import BacktestConfig, Bar, run_backtest
from src.market_data.models import Candle


def make_candles(closes):
    candles = []
    for index, value in enumerate(closes):
        close = Decimal(value)
        candles.append(Candle(
            symbol="BTCUSDT",
            interval="15m",
            open_time_ms=index * 900_000,
            open=close,
            high=close * Decimal("1.01"),
            low=close * Decimal("0.99"),
            close=close,
            base_volume=Decimal("1"),
            quote_volume=Decimal("1"),
        ))
    return tuple(candles)


def legacy_float_reference(candles, fast_period, slow_period, atr_period, stop_multiple):
    """Frozen copy of the pre-extraction legacy indicator/signal semantics."""
    closes = [float(item.close) for item in candles]
    highs = [float(item.high) for item in candles]
    lows = [float(item.low) for item in candles]

    def ema(values, period):
        result = [None] * len(values)
        if len(values) < period:
            return result
        alpha = 2.0 / (period + 1)
        current = sum(values[:period]) / period
        result[period - 1] = current
        for index in range(period, len(values)):
            current = alpha * values[index] + (1 - alpha) * current
            result[index] = current
        return result

    true_ranges = []
    for index in range(len(candles)):
        if index == 0:
            true_ranges.append(highs[index] - lows[index])
        else:
            previous_close = closes[index - 1]
            true_ranges.append(max(
                highs[index] - lows[index],
                abs(highs[index] - previous_close),
                abs(lows[index] - previous_close),
            ))
    atr = [None] * len(candles)
    if len(candles) >= atr_period:
        current = sum(true_ranges[:atr_period]) / atr_period
        atr[atr_period - 1] = current
        for index in range(atr_period, len(candles)):
            current = ((atr_period - 1) * current + true_ranges[index]) / atr_period
            atr[index] = current

    fast = ema(closes, fast_period)
    slow = ema(closes, slow_period)
    output = []
    for index, candle in enumerate(candles[:-1]):
        if any(value is None for value in (
            fast[index - 1] if index else None,
            slow[index - 1] if index else None,
            fast[index], slow[index], atr[index],
        )):
            continue
        previous_diff = fast[index - 1] - slow[index - 1]
        current_diff = fast[index] - slow[index]
        side = None
        if previous_diff <= 0 < current_diff:
            side = "LONG"
        elif previous_diff >= 0 > current_diff:
            side = "SHORT"
        if side:
            output.append((
                candle.open_time_ms,
                candle.open_time_ms + 900_000,
                side,
                atr[index] * stop_multiple,
            ))
    return output


def test_decimal_signal_extraction_preserves_legacy_crossovers_and_atr_distances():
    closes = (
        [str(Decimal("100") + Decimal(index) * Decimal("0.2")) for index in range(60)]
        + [str(Decimal("112") - Decimal(index) * Decimal("0.25")) for index in range(30)]
        + [str(Decimal("104") + Decimal(index) * Decimal("0.3")) for index in range(40)]
    )
    candles = make_candles(closes)
    actual = generate_ema_atr_decisions(
        candles,
        interval_ms=900_000,
        fast_ema=5,
        slow_ema=12,
        atr_period=5,
        stop_atr_multiple=Decimal("2"),
    )
    expected = legacy_float_reference(candles, 5, 12, 5, 2.0)
    assert [
        (item.source_candle_open_ms, item.decision_timestamp_ms, item.decision)
        for item in actual
    ] == [(row[0], row[1], row[2]) for row in expected]
    assert len(actual) >= 2
    for item, reference in zip(actual, expected):
        assert item.stop_distance is not None
        assert float(item.stop_distance) == pytest.approx(reference[3], rel=1e-12)


def test_signal_is_timestamped_at_close_and_never_uses_last_candle_as_entry():
    candles = make_candles(
        [str(Decimal("100") + Decimal(index) * Decimal("0.1")) for index in range(80)]
        + [str(Decimal("108") - Decimal(index) * Decimal("0.2")) for index in range(30)]
    )
    decisions = generate_ema_atr_decisions(
        candles, interval_ms=900_000, fast_ema=5, slow_ema=12, atr_period=5,
    )
    assert all(
        item.decision_timestamp_ms == item.source_candle_open_ms + 900_000
        for item in decisions
    )
    assert all(item.source_candle_open_ms < candles[-1].open_time_ms for item in decisions)


def test_future_candles_do_not_change_prior_ema_atr_decisions():
    candles = make_candles(
        [str(Decimal("100") + Decimal(index) * Decimal("0.2")) for index in range(60)]
        + [str(Decimal("112") - Decimal(index) * Decimal("0.25")) for index in range(30)]
        + [str(Decimal("104") + Decimal(index) * Decimal("0.3")) for index in range(40)]
    )
    full = generate_ema_atr_decisions(
        candles, interval_ms=900_000, fast_ema=5, slow_ema=12, atr_period=5,
    )
    cutoff = 100
    prefix = generate_ema_atr_decisions(
        candles[:cutoff], interval_ms=900_000, fast_ema=5, slow_ema=12, atr_period=5,
    )
    expected = tuple(item for item in full if item.source_candle_open_ms < candles[cutoff - 1].open_time_ms)
    assert prefix == expected


@pytest.mark.parametrize("timestamps", [
    [0, 900_000, 2_700_000, 3_600_000, 4_500_000, 5_400_000],
    [0, 900_000, 900_000, 2_700_000, 3_600_000, 4_500_000],
])
def test_ema_atr_strategy_rejects_gapped_or_duplicate_timestamps(timestamps):
    candles = list(make_candles(["100", "101", "102", "103", "104", "105"]))
    candles = tuple(Candle(
        symbol=item.symbol, interval=item.interval, open_time_ms=timestamp,
        open=item.open, high=item.high, low=item.low, close=item.close,
        base_volume=item.base_volume, quote_volume=item.quote_volume,
    ) for item, timestamp in zip(candles, timestamps))
    with pytest.raises(ValueError, match="continuous"):
        generate_ema_atr_decisions(
            candles, interval_ms=900_000, fast_ema=2, slow_ema=3, atr_period=2,
        )


def test_ema_atr_strategy_rejects_non_decimal_and_invalid_volume():
    candles = list(make_candles(["100", "101", "102", "103", "104", "105"]))
    first = candles[0]
    candles[0] = Candle(
        symbol=first.symbol, interval=first.interval, open_time_ms=first.open_time_ms,
        open=first.open, high=first.high, low=first.low, close=first.close,
        base_volume=Decimal("-1"), quote_volume=first.quote_volume,
    )
    with pytest.raises(ValueError, match="negative volume"):
        generate_ema_atr_decisions(
            tuple(candles), interval_ms=900_000, fast_ema=2, slow_ema=3, atr_period=2,
        )


def test_ema_atr_strategy_rejects_interval_label_mismatch():
    candles = make_candles(["100", "101", "102", "103", "104", "105"])
    with pytest.raises(ValueError, match="interval label"):
        generate_ema_atr_decisions(
            candles, interval_ms=300_000, fast_ema=2, slow_ema=3, atr_period=2,
        )


def test_extracted_signals_match_actual_legacy_engine_trade_entries():
    closes = (
        [str(Decimal("100") + Decimal(index) * Decimal("0.2")) for index in range(60)]
        + [str(Decimal("112") - Decimal(index) * Decimal("0.25")) for index in range(30)]
        + [str(Decimal("104") + Decimal(index) * Decimal("0.3")) for index in range(40)]
    )
    candles = make_candles(closes)
    decisions = generate_ema_atr_decisions(
        candles, interval_ms=900_000, fast_ema=5, slow_ema=12,
        atr_period=5, stop_atr_multiple=Decimal("2"),
    )
    legacy_bars = [Bar(
        timestamp_ms=item.open_time_ms, symbol=item.symbol,
        open=float(item.open), high=float(item.high), low=float(item.low),
        close=float(item.close),
    ) for item in candles]
    legacy = run_backtest(legacy_bars, BacktestConfig(
        fast_ema=5, slow_ema=12, atr_period=5,
        stop_atr_multiple=2.0, reward_risk=2.0,
        fee_rate=0.0, slippage_rate=0.0,
    ))
    # The extracted strategy is stateless and emits both crossovers. The
    # legacy portfolio accepts a new signal only while flat, so its second
    # crossover is suppressed while the first trade remains open.
    suppressed = [
        item for item in decisions
        if any(
            trade.entry_time_ms <= item.source_candle_open_ms < trade.exit_time_ms
            for trade in legacy.trades
        )
    ]
    expected_entries = [
        (item.decision_timestamp_ms, item.decision)
        for item in decisions if item not in suppressed
    ]
    actual_entries = [
        (trade.entry_time_ms, trade.side) for trade in legacy.trades
    ]
    assert actual_entries == expected_entries
    assert len(decisions) == 2
    assert len(suppressed) == 1
    assert len(legacy.trades) == 1
    assert (
        legacy.trades[0].entry_time_ms
        <= suppressed[0].source_candle_open_ms
        < legacy.trades[0].exit_time_ms
    )
