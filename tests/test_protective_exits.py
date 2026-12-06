from decimal import Decimal

import pytest

from src.backtesting.bybit_market_data import InstrumentMetadata, MarkPriceBar, RiskLimitTier
from src.backtesting.ledger import FillEvent, LedgerConfig, MarkPriceEvent
from src.backtesting.partial_fills import ExecutionMarketBar, LastPriceExecutionBar, PartialFillConfig
from src.backtesting.protective_exits import (
    ProtectiveExitConfig,
    ProtectiveExitState,
    apply_protective_exit_fills_to_ledger,
    run_protective_exit_simulation,
    simulate_protective_exit_candle,
)

D = Decimal
TS = 300_000


def instrument():
    return InstrumentMetadata(
        symbol="BTCUSDT", contract_type="LinearPerpetual", status="Trading",
        base_coin="BTC", quote_coin="USDT", settle_coin="USDT",
        min_price=D("0.1"), max_price=D("1999999.8"), tick_size=D("0.1"),
        min_order_qty=D("0.001"), max_order_qty=D("1500"),
        max_market_order_qty=D("150"), qty_step=D("0.001"),
        min_notional_value=D("5"), min_leverage=D("1"), max_leverage=D("150"),
        leverage_step=D("0.01"), funding_interval_minutes=480,
        upper_funding_rate=D("0.00333"), lower_funding_rate=D("-0.00333"),
        unified_margin_trade=True, exchange_time_ms=1,
    )


def tiers():
    return (
        RiskLimitTier(
            risk_id=1, risk_limit_value=D("300000"),
            maintenance_margin_rate=D("0.0033"), initial_margin_rate=D("0.0066"),
            maintenance_margin_deduction=D("0"), max_leverage=D("150"),
            is_lowest_risk=True,
        ),
        RiskLimitTier(
            risk_id=2, risk_limit_value=D("2000000"),
            maintenance_margin_rate=D("0.005"), initial_margin_rate=D("0.01"),
            maintenance_margin_deduction=D("510"), max_leverage=D("100"),
            is_lowest_risk=False,
        ),
    )


def fill_config(*, rate="0.1", policy="carry", max_candles=3, spread="0", impact="0", fee="0.001"):
    return PartialFillConfig(
        entry_participation_rate=D("0.01"),
        stop_exit_participation_rate=D(rate),
        policy=policy,
        max_candles=max_candles,
        fixed_spread_bps=D(spread),
        impact_bps_at_full_participation=D(impact),
        fee_rate=D(fee),
    )


def bar(timestamp=TS, *, last_open="50000", last_high="51000", last_low="48000",
        last_close="50000", volume="1", mark_open="50000",
        mark_high="51000", mark_low="48000", mark_close="50000"):
    last = LastPriceExecutionBar(
        timestamp, "BTCUSDT", D(last_open), D(last_high), D(last_low),
        D(last_close), D(volume), D(last_close) * D(volume),
    )
    mark = MarkPriceBar(
        timestamp, D(mark_open), D(mark_high), D(mark_low), D(mark_close)
    )
    return ExecutionMarketBar(last, mark)


def test_last_price_stop_executes_in_same_trigger_candle_at_trigger_level():
    row = bar(last_open="50000", last_high="50500", last_low="48800")
    result = simulate_protective_exit_candle(
        side="LONG", open_position_quantity=D("0.050"), market_bar=row,
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        partial_fill=fill_config(), instrument=instrument(),
    )
    assert result.triggered_now is True
    assert result.reason == "stop_loss"
    assert result.execution_reference_price == D("49000")
    assert result.fills[0].timestamp_ms == TS
    assert result.fills[0].execution_price == D("49000.0")
    assert result.remaining_quantity == D("0")
    assert result.status == "filled"


def test_mark_price_trigger_is_clamped_to_last_price_range_for_execution():
    row = bar(last_open="50000", last_high="50500", last_low="49500",
              mark_open="50000", mark_high="50100", mark_low="48900")
    result = simulate_protective_exit_candle(
        side="LONG", open_position_quantity=D("0.010"), market_bar=row,
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="mark_price"
        ),
        partial_fill=fill_config(), instrument=instrument(),
    )
    assert result.triggered_now is True
    assert result.trigger_source == "mark_price"
    assert result.trigger_price == D("49000")
    assert result.execution_reference_price == D("49500")
    assert result.fills[0].execution_price == D("49500.0")


def test_gap_executes_at_last_price_open_not_better_trigger_price():
    row = bar(last_open="48000", last_high="50000", last_low="47500")
    result = simulate_protective_exit_candle(
        side="LONG", open_position_quantity=D("0.010"), market_bar=row,
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        partial_fill=fill_config(), instrument=instrument(),
    )
    assert result.execution_reference_price == D("48000")
    assert result.fills[0].execution_price == D("48000.0")


def test_short_take_profit_can_trigger_on_mark_and_execute_on_last():
    row = bar(last_open="50000", last_high="50300", last_low="49200",
              mark_open="50000", mark_high="50100", mark_low="49000")
    result = simulate_protective_exit_candle(
        side="SHORT", open_position_quantity=D("0.010"), market_bar=row,
        protective=ProtectiveExitConfig(
            take_profit_price=D("49500"), take_profit_source="mark_price"
        ),
        partial_fill=fill_config(), instrument=instrument(),
    )
    assert result.reason == "take_profit"
    assert result.execution_reference_price == D("49500")
    assert result.fills[0].order_side == "BUY"
    assert result.fills[0].execution_price == D("49500.0")


def test_partial_stop_fill_carries_remaining_quantity_to_next_candle_open():
    first = bar(volume="1", last_open="50000", last_high="50500", last_low="48000")
    first_result = simulate_protective_exit_candle(
        side="LONG", open_position_quantity=D("0.200"), market_bar=first,
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        partial_fill=fill_config(rate="0.1"), instrument=instrument(),
    )
    assert first_result.fills[0].quantity == D("0.100")
    assert first_result.remaining_quantity == D("0.100")
    assert first_result.status == "partially_filled"
    assert first_result.state.active is True

    second = bar(2 * TS, last_open="47000", last_high="48000", last_low="46000", last_close="47000")
    second_result = simulate_protective_exit_candle(
        side="LONG", open_position_quantity=first_result.remaining_quantity,
        market_bar=second,
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        partial_fill=fill_config(rate="0.1"), instrument=instrument(),
        state=first_result.state,
    )
    assert second_result.triggered_now is False
    assert second_result.execution_reference_price == D("47000")
    assert second_result.fills[0].quantity == D("0.100")
    assert second_result.remaining_quantity == D("0")
    assert second_result.status == "filled"


def test_exit_quantity_never_exceeds_actual_open_position():
    result = simulate_protective_exit_candle(
        side="LONG", open_position_quantity=D("0.025"),
        market_bar=bar(volume="10"),
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        partial_fill=fill_config(rate="1"), instrument=instrument(),
    )
    assert sum((fill.quantity for fill in result.fills), D("0")) <= D("0.025")
    assert result.remaining_quantity == D("0")


def test_slippage_is_adverse_to_position_and_fee_is_per_actual_fill():
    result = simulate_protective_exit_candle(
        side="LONG", open_position_quantity=D("0.010"),
        market_bar=bar(last_low="48800"),
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        partial_fill=fill_config(spread="2", impact="10", fee="0.001"),
        instrument=instrument(),
    )
    assert result.fills[0].slippage_bps == D("2.1")
    assert result.fills[0].execution_price == D("48989.7")  # adverse SELL tick rounding
    assert result.fills[0].fee == D("0.489897")


def test_both_protective_levels_touched_fail_closed_until_arbitration_stage():
    with pytest.raises(ValueError, match="arbitration is a separate stage"):
        simulate_protective_exit_candle(
            side="LONG", open_position_quantity=D("0.010"),
            market_bar=bar(last_high="51200", last_low="48800"),
            protective=ProtectiveExitConfig(
                stop_loss_price=D("49000"), stop_loss_source="last_price",
                take_profit_price=D("51000"), take_profit_source="last_price",
            ),
            partial_fill=fill_config(), instrument=instrument(),
        )


def test_cancel_policy_cancels_unfilled_remainder():
    result = simulate_protective_exit_candle(
        side="LONG", open_position_quantity=D("0.200"),
        market_bar=bar(volume="1"),
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        partial_fill=fill_config(rate="0.1", policy="cancel"),
        instrument=instrument(),
    )
    assert result.fills[0].quantity == D("0.100")
    assert result.remaining_quantity == D("0.100")
    assert result.status == "cancelled"
    assert result.state.active is False


def test_invalid_protective_configuration_is_rejected():
    with pytest.raises(ValueError, match="configured together"):
        ProtectiveExitConfig(stop_loss_price=D("49000"))
    with pytest.raises(ValueError, match="at least one static protective exit"):
        simulate_protective_exit_candle(
            side="LONG", open_position_quantity=D("0.010"), market_bar=bar(),
            protective=ProtectiveExitConfig(), partial_fill=fill_config(),
            instrument=instrument(),
        )


def test_protective_fill_is_recorded_in_ledger_with_realized_pnl_and_fee():
    ledger_config = LedgerConfig(
        initial_balance=D("10000"), leverage=D("10"),
        taker_fee_rate=D("0.001"), instrument=instrument(), risk_tiers=tiers(),
    )
    prior = (
        MarkPriceEvent("entry-mark", TS, D("50000")),
        FillEvent("entry-fill", TS, "BUY", D("0.010"), D("50000"), D("0.5"), "entry"),
    )
    row = bar(last_open="50000", last_high="50500", last_low="48800")
    result = simulate_protective_exit_candle(
        side="LONG", open_position_quantity=D("0.010"), market_bar=row,
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        partial_fill=fill_config(), instrument=instrument(),
    )
    ledger = apply_protective_exit_fills_to_ledger(
        ledger_config=ledger_config, prior_events=prior,
        market_bar=row, result=result,
    )
    assert ledger.final.signed_position_quantity == D("0")
    assert ledger.final.realized_pnl == D("-10.000")
    assert ledger.final.fees_paid == D("0.990000")
    assert ledger.final.balance == D("9989.010000")
    assert ledger.final.equity == ledger.final.balance



def test_protective_exit_simulation_replays_partial_exit_into_ledger():
    ledger_config = LedgerConfig(
        initial_balance=D("10000"), leverage=D("10"),
        taker_fee_rate=D("0.001"), instrument=instrument(), risk_tiers=tiers(),
    )
    prior = (
        MarkPriceEvent("initial-mark", 0, D("50000")),
        FillEvent("initial-entry", 0, "BUY", D("0.200"), D("50000"), D("10"), "entry"),
    )
    result = run_protective_exit_simulation(
        side="LONG",
        open_position_quantity=D("0.200"),
        market_bars=(
            bar(TS, last_open="50000", last_high="50500", last_low="48800", volume="1"),
            bar(2 * TS, last_open="47000", last_high="48000", last_low="46000", last_close="47000", volume="1"),
        ),
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        partial_fill=fill_config(rate="0.1", max_candles=2),
        instrument=instrument(),
        ledger_config=ledger_config,
        prior_events=prior,
        interval_ms=TS,
    )
    assert result.status == "filled"
    assert [fill.quantity for fill in result.fills] == [D("0.100"), D("0.100")]
    assert result.remaining_quantity == D("0")
    assert result.ledger.final.signed_position_quantity == D("0")
    assert result.ledger.final.realized_pnl == D("-400.000")
    assert result.ledger.final.equity == (
        result.ledger.final.balance + result.ledger.final.unrealized_pnl
    )



def test_trigger_levels_must_align_to_tick_and_respect_position_direction():
    with pytest.raises(ValueError, match="tickSize"):
        simulate_protective_exit_candle(
            side="LONG", open_position_quantity=D("0.010"),
            market_bar=bar(),
            protective=ProtectiveExitConfig(
                stop_loss_price=D("49000.05"), stop_loss_source="last_price"
            ),
            partial_fill=fill_config(), instrument=instrument(),
        )
    with pytest.raises(ValueError, match="must be below"):
        simulate_protective_exit_candle(
            side="LONG", open_position_quantity=D("0.010"),
            market_bar=bar(),
            protective=ProtectiveExitConfig(
                stop_loss_price=D("51000"), stop_loss_source="last_price",
                take_profit_price=D("50000"), take_profit_source="last_price",
            ),
            partial_fill=fill_config(), instrument=instrument(),
        )



def test_integrated_arbitration_liquidation_wins_and_does_not_create_a_fill():
    ledger_config = LedgerConfig(
        initial_balance=D("10000"), leverage=D("10"),
        taker_fee_rate=D("0.001"), instrument=instrument(), risk_tiers=tiers(),
    )
    prior = (
        MarkPriceEvent("entry-mark", TS, D("50000")),
        FillEvent("entry-fill", TS, "BUY", D("0.010"), D("50000"), D("0.5"), "entry"),
    )
    market = bar(
        TS, last_open="50000", last_high="51000", last_low="45000",
        last_close="50000", mark_open="50000", mark_high="51000",
        mark_low="44000", mark_close="50000",
    )
    result = run_protective_exit_simulation(
        side="LONG",
        open_position_quantity=D("0.010"),
        market_bars=(market,),
        protective=ProtectiveExitConfig(
            stop_loss_price=D("46000"), stop_loss_source="last_price"
        ),
        partial_fill=fill_config(),
        instrument=instrument(),
        ledger_config=ledger_config,
        prior_events=prior,
        interval_ms=TS,
    )
    assert result.status == "liquidation_triggered"
    assert result.arbitration is not None
    assert result.arbitration.winner == "liquidation"
    assert result.fills == ()
    assert result.ledger.final.signed_position_quantity == D("0.010")
    assert result.ledger.final.fees_paid == D("0.5")
    assert result.remaining_quantity == D("0.010")



def test_runner_uses_validated_one_minute_bars_for_exit_order_and_partial_slices():
    ledger_config = LedgerConfig(
        initial_balance=D("10000"), leverage=D("10"),
        taker_fee_rate=D("0.001"), instrument=instrument(), risk_tiers=tiers(),
    )
    prior = (
        MarkPriceEvent("entry-mark", TS, D("50000")),
        FillEvent("entry-fill", TS, "BUY", D("0.200"), D("50000"), D("10"), "entry"),
    )
    minutes = (
        bar(TS, last_open="50000", last_high="50500", last_low="49500",
            last_close="50000", volume="0.5", mark_open="50000",
            mark_high="50500", mark_low="49500", mark_close="50000"),
        bar(TS + 60_000, last_open="50000", last_high="50500", last_low="48800",
            last_close="50000", volume="0.5", mark_open="50000",
            mark_high="50500", mark_low="48800", mark_close="50000"),
        bar(TS + 120_000, last_open="48000", last_high="49000", last_low="47500",
            last_close="48000", volume="0.5", mark_open="48000",
            mark_high="49000", mark_low="47500", mark_close="48000"),
        bar(TS + 180_000, last_open="47000", last_high="48000", last_low="46500",
            last_close="47000", volume="0.5", mark_open="47000",
            mark_high="48000", mark_low="46500", mark_close="47000"),
        bar(TS + 240_000, last_open="46000", last_high="47000", last_low="45500",
            last_close="46000", volume="0.5", mark_open="46000",
            mark_high="47000", mark_low="45500", mark_close="46000"),
    )
    parent_last = LastPriceExecutionBar(
        TS, "BTCUSDT", D("50000"), D("50500"), D("45500"), D("46000"),
        D("2.5"), None,
    )
    parent_mark = MarkPriceBar(
        TS, D("50000"), D("50500"), D("45500"), D("46000")
    )
    parent = ExecutionMarketBar(parent_last, parent_mark)

    result = run_protective_exit_simulation(
        side="LONG",
        open_position_quantity=D("0.200"),
        market_bars=(parent,),
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        partial_fill=fill_config(rate="0.1", max_candles=5),
        instrument=instrument(),
        ledger_config=ledger_config,
        prior_events=prior,
        interval_ms=5 * 60_000,
        one_minute_bars_by_timestamp={TS: minutes},
    )
    assert result.status == "filled"
    assert [fill.timestamp_ms for fill in result.fills] == [
        TS + 60_000, TS + 120_000, TS + 180_000, TS + 240_000
    ]
    assert [fill.quantity for fill in result.fills] == [
        D("0.050"), D("0.050"), D("0.050"), D("0.050")
    ]
    assert result.arbitration is not None
    assert result.arbitration.resolution == "one_minute"
    assert result.ledger.final.signed_position_quantity == D("0")



def test_protective_exit_uses_fixed_impact_and_exposes_cost_components():
    market = bar(
        last_open="50000", last_high="50100", last_low="48900",
        mark_open="50000", mark_high="50100", mark_low="48900",
    )
    config = PartialFillConfig(
        entry_participation_rate=D("1"),
        stop_exit_participation_rate=D("1"),
        policy="cancel",
        max_candles=1,
        fixed_spread_bps=D("1"),
        impact_bps_at_full_participation=D("99"),
        fee_rate=D("0"),
        fixed_impact_bps=D("1"),
    )
    result = simulate_protective_exit_candle(
        side="LONG",
        open_position_quantity=D("0.010"),
        market_bar=market,
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        partial_fill=config,
        instrument=instrument(),
    )
    assert result.fills[0].slippage_bps == D("2")
    assert result.fills[0].spread_bps == D("1")
    assert result.fills[0].impact_bps == D("1")
    assert result.fills[0].reference_open == D("49000")
