from decimal import Decimal

import pytest

from src.backtesting.bybit_market_data import InstrumentMetadata, MarkPriceBar
from src.backtesting.partial_fills import (
    ExecutionMarketBar,
    LastPriceExecutionBar,
    PartialFillConfig,
    quantity_from_usdt_notional,
    simulate_partial_fills,
)

D = Decimal


def instrument(**overrides):
    values = dict(
        symbol="BTCUSDT",
        contract_type="LinearPerpetual",
        status="Trading",
        base_coin="BTC",
        quote_coin="USDT",
        settle_coin="USDT",
        min_price=D("0.1"),
        max_price=D("1999999.8"),
        tick_size=D("0.1"),
        min_order_qty=D("0.001"),
        max_order_qty=D("1500"),
        max_market_order_qty=D("150"),
        qty_step=D("0.001"),
        min_notional_value=D("5"),
        min_leverage=D("1"),
        max_leverage=D("150"),
        leverage_step=D("0.01"),
        funding_interval_minutes=480,
        upper_funding_rate=D("0.00333"),
        lower_funding_rate=D("-0.00333"),
        unified_margin_trade=True,
        exchange_time_ms=1,
    )
    values.update(overrides)
    return InstrumentMetadata(**values)


def paired_bar(
    timestamp,
    *,
    open_price="50000",
    volume="1",
    mark_open="50001",
    turnover="50000000",
):
    last = LastPriceExecutionBar(
        timestamp, "BTCUSDT", open_price, open_price, open_price,
        open_price, volume, turnover,
    )
    mark = MarkPriceBar(
        timestamp, D(mark_open), D(mark_open), D(mark_open), D(mark_open)
    )
    return ExecutionMarketBar(last, mark)


def config(
    *,
    entry_rate="0.1",
    stop_rate="0.5",
    policy="carry",
    max_candles=2,
    spread="0",
    impact="0",
    fee="0.001",
):
    return PartialFillConfig(
        entry_participation_rate=D(entry_rate),
        stop_exit_participation_rate=D(stop_rate),
        policy=policy,
        max_candles=max_candles,
        fixed_spread_bps=D(spread),
        impact_bps_at_full_participation=D(impact),
        fee_rate=D(fee),
    )


def test_signal_on_candle_n_executes_at_next_candle_open_not_signal_close():
    result = simulate_partial_fills(
        order_quantity="0.002",
        order_side="BUY",
        order_kind="entry",
        signal_candle_open_ms=0,
        interval_ms=300_000,
        market_bars=(paired_bar(300_000, open_price="51000", volume="1"),),
        instrument=instrument(),
        config=config(policy="cancel"),
    )
    assert result.status == "filled"
    assert result.fills[0].timestamp_ms == 300_000
    assert result.fills[0].reference_open == D("51000")
    assert result.average_fill_price == D("51000.0")


def test_carry_policy_splits_fills_across_candles_and_charges_each_fill_fee():
    result = simulate_partial_fills(
        order_quantity="0.15",
        order_side="BUY",
        order_kind="entry",
        signal_candle_open_ms=0,
        interval_ms=300_000,
        market_bars=(
            paired_bar(300_000, open_price="50000", volume="1"),
            paired_bar(600_000, open_price="50100", volume="1"),
        ),
        instrument=instrument(),
        config=config(entry_rate="0.1", max_candles=2, fee="0.001"),
    )
    assert result.status == "filled"
    assert [fill.quantity for fill in result.fills] == [D("0.100"), D("0.050")]
    assert result.filled_quantity == D("0.150")
    assert result.remaining_quantity == D("0")
    assert result.total_fee == D("7.505")
    assert result.average_fill_price == D("50033.33333333333333333333333")


def test_cancel_policy_is_ioc_like_and_does_not_carry_remainder():
    result = simulate_partial_fills(
        order_quantity="0.15",
        order_side="BUY",
        order_kind="entry",
        signal_candle_open_ms=0,
        interval_ms=300_000,
        market_bars=(
            paired_bar(300_000, volume="1"),
            paired_bar(600_000, volume="1"),
        ),
        instrument=instrument(),
        config=config(policy="cancel", entry_rate="0.1", max_candles=2),
    )
    assert result.status == "cancelled"
    assert result.filled_quantity == D("0.100")
    assert result.remaining_quantity == D("0.050")
    assert result.candles_used == 1


def test_carry_expires_after_configured_max_candles():
    result = simulate_partial_fills(
        order_quantity="0.25",
        order_side="SELL",
        order_kind="entry",
        signal_candle_open_ms=0,
        interval_ms=300_000,
        market_bars=tuple(
            paired_bar(ts, volume="1") for ts in (300_000, 600_000, 900_000)
        ),
        instrument=instrument(),
        config=config(entry_rate="0.1", max_candles=2),
    )
    assert result.status == "expired"
    assert result.filled_quantity == D("0.200")
    assert result.remaining_quantity == D("0.050")
    assert result.candles_used == 2


def test_stop_exit_uses_separate_higher_participation_limit():
    result = simulate_partial_fills(
        order_quantity="0.4",
        order_side="SELL",
        order_kind="stop_exit",
        signal_candle_open_ms=0,
        interval_ms=300_000,
        market_bars=(paired_bar(300_000, volume="1"),),
        instrument=instrument(),
        config=config(policy="cancel", entry_rate="0.1", stop_rate="0.5"),
    )
    assert result.filled_quantity == D("0.4")
    assert result.fills[0].participation_rate == D("0.4")


def test_slippage_is_adverse_and_depends_on_per_fill_participation():
    buy = simulate_partial_fills(
        order_quantity="0.1",
        order_side="BUY",
        order_kind="entry",
        signal_candle_open_ms=0,
        interval_ms=300_000,
        market_bars=(paired_bar(300_000, open_price="50000", volume="1"),),
        instrument=instrument(),
        config=config(policy="cancel", entry_rate="0.1", spread="2", impact="10", fee="0"),
    )
    sell = simulate_partial_fills(
        order_quantity="0.1",
        order_side="SELL",
        order_kind="entry",
        signal_candle_open_ms=0,
        interval_ms=300_000,
        market_bars=(paired_bar(300_000, open_price="50000", volume="1"),),
        instrument=instrument(),
        config=config(policy="cancel", entry_rate="0.1", spread="2", impact="10", fee="0"),
    )
    assert buy.fills[0].participation_rate == D("0.1")
    assert buy.fills[0].slippage_bps == D("3.0")
    assert buy.fills[0].execution_price == D("50015.0")
    assert sell.fills[0].execution_price == D("49985.0")


def test_quantity_from_100_usdt_notional_uses_qty_step():
    assert quantity_from_usdt_notional("100", "50000", "0.001") == D("0.002")
    assert quantity_from_usdt_notional(100.0, 50000.0, 0.001) == D("0.002")


def test_requested_quantity_is_rounded_down_to_qty_step():
    result = simulate_partial_fills(
        order_quantity="0.0029",
        order_side="BUY",
        order_kind="entry",
        signal_candle_open_ms=0,
        interval_ms=300_000,
        market_bars=(paired_bar(300_000),),
        instrument=instrument(),
        config=config(policy="cancel", entry_rate="1"),
    )
    assert result.requested_quantity == D("0.0029")
    assert result.normalized_quantity == D("0.002")
    assert result.filled_quantity == D("0.002")


def test_quantity_below_minimum_is_rejected_after_step_rounding():
    with pytest.raises(ValueError, match="minOrderQty"):
        simulate_partial_fills(
            order_quantity="0.0009",
            order_side="BUY",
            order_kind="entry",
            signal_candle_open_ms=0,
            interval_ms=300_000,
            market_bars=(paired_bar(300_000),),
            instrument=instrument(),
            config=config(policy="cancel"),
        )


def test_residual_below_minimum_notional_is_cancelled():
    result = simulate_partial_fills(
        order_quantity="0.010",
        order_side="BUY",
        order_kind="entry",
        signal_candle_open_ms=0,
        interval_ms=300_000,
        market_bars=(paired_bar(300_000, open_price="1000", volume="0.006"),),
        instrument=instrument(),
        config=config(policy="carry", entry_rate="1", max_candles=2, fee="0"),
    )
    assert result.filled_quantity == D("0.006")
    assert result.remaining_quantity == D("0.004")
    assert result.status == "cancelled"


def test_slice_below_minimum_quantity_is_not_filled():
    result = simulate_partial_fills(
        order_quantity="0.01",
        order_side="BUY",
        order_kind="entry",
        signal_candle_open_ms=0,
        interval_ms=300_000,
        market_bars=(
            paired_bar(300_000, volume="0.0005"),
            paired_bar(600_000, volume="0.01"),
        ),
        instrument=instrument(),
        config=config(policy="carry", entry_rate="0.1", max_candles=2, fee="0"),
    )
    assert result.status == "expired"
    assert result.filled_quantity == D("0.001")
    assert result.remaining_quantity == D("0.009")


def test_zero_volume_candle_does_not_fill():
    result = simulate_partial_fills(
        order_quantity="0.01",
        order_side="BUY",
        order_kind="entry",
        signal_candle_open_ms=0,
        interval_ms=300_000,
        market_bars=(paired_bar(300_000, volume="0"),),
        instrument=instrument(),
        config=config(policy="carry", entry_rate="0.1", max_candles=1),
    )
    assert result.filled_quantity == D("0")
    assert result.remaining_quantity == D("0.01")
    assert result.status == "expired"


def test_fill_quantity_is_capped_by_instrument_max_market_order_qty():
    result = simulate_partial_fills(
        order_quantity="200",
        order_side="BUY",
        order_kind="entry",
        signal_candle_open_ms=0,
        interval_ms=300_000,
        market_bars=(paired_bar(300_000, volume="300"),),
        instrument=instrument(max_market_order_qty=D("150")),
        config=config(policy="cancel", entry_rate="1", fee="0"),
    )
    assert result.filled_quantity == D("150.000")
    assert result.remaining_quantity == D("50.000")
    assert result.status == "cancelled"


def test_last_and_mark_price_candles_must_be_timestamp_aligned():
    last = LastPriceExecutionBar(
        300_000, "BTCUSDT", "50000", "50000", "50000", "50000", "1"
    )
    mark = MarkPriceBar(600_000, D("50000"), D("50000"), D("50000"), D("50000"))
    with pytest.raises(ValueError, match="timestamps must match"):
        ExecutionMarketBar(last, mark)


def test_market_candles_must_start_on_next_bar_and_be_continuous():
    with pytest.raises(ValueError, match="must follow the signal candle"):
        simulate_partial_fills(
            order_quantity="0.002",
            order_side="BUY",
            order_kind="entry",
            signal_candle_open_ms=0,
            interval_ms=300_000,
            market_bars=(paired_bar(600_000),),
            instrument=instrument(),
            config=config(policy="cancel"),
        )
    with pytest.raises(ValueError, match="must be continuous"):
        simulate_partial_fills(
            order_quantity="0.002",
            order_side="BUY",
            order_kind="entry",
            signal_candle_open_ms=0,
            interval_ms=300_000,
            market_bars=(paired_bar(300_000), paired_bar(900_000)),
            instrument=instrument(),
            config=config(),
        )


@pytest.mark.parametrize(
    "values",
    [
        ("50000", "49999", "49998", "50000"),
        ("50000", "50002", "50001", "50001"),
    ],
)
def test_rejects_invalid_last_price_ohlc(values):
    with pytest.raises(ValueError, match="invalid Last Price OHLC"):
        LastPriceExecutionBar(300_000, "BTCUSDT", *values, "1")


def test_rejects_negative_volume_and_non_finite_values():
    with pytest.raises(ValueError, match="volume"):
        LastPriceExecutionBar(
            300_000, "BTCUSDT", "50000", "50000", "50000", "50000", "-1"
        )
    with pytest.raises(ValueError, match="finite"):
        LastPriceExecutionBar(
            300_000, "BTCUSDT", "NaN", "50000", "50000", "50000", "1"
        )


def test_mark_price_is_required_but_never_used_as_execution_price():
    result = simulate_partial_fills(
        order_quantity="0.002",
        order_side="BUY",
        order_kind="entry",
        signal_candle_open_ms=0,
        interval_ms=300_000,
        market_bars=(paired_bar(300_000, open_price="50000", mark_open="51000"),),
        instrument=instrument(),
        config=config(policy="cancel", fee="0"),
    )
    assert result.average_fill_price == D("50000.0")



def test_fixed_impact_is_constant_per_fill_and_separate_from_spread():
    result = simulate_partial_fills(
        order_quantity="0.1",
        order_side="BUY",
        order_kind="entry",
        signal_candle_open_ms=0,
        interval_ms=300_000,
        market_bars=(paired_bar(300_000, open_price="50000", volume="1"),),
        instrument=instrument(),
        config=PartialFillConfig(
            entry_participation_rate=D("1"),
            stop_exit_participation_rate=D("1"),
            policy="cancel",
            max_candles=1,
            fixed_spread_bps=D("1"),
            impact_bps_at_full_participation=D("99"),
            fee_rate=D("0"),
            fixed_impact_bps=D("1"),
        ),
    )
    assert result.fills[0].participation_rate == D("0.1")
    assert result.fills[0].slippage_bps == D("2")
    assert result.fills[0].spread_bps == D("1")
    assert result.fills[0].impact_bps == D("1")
    assert result.fills[0].execution_price == D("50010.0")
