from dataclasses import replace
from decimal import Decimal

import pytest

from src.backtesting.bybit_market_data import InstrumentMetadata, MarkPriceBar, RiskLimitTier
from src.backtesting.integrated_simulation import EntryIntent
from src.backtesting.ema_atr_strategy import generate_ema_atr_decisions
from src.backtesting.engine import BacktestConfig, Bar, FundingEvent, run_backtest
from src.backtesting.risk_sizing import calculate_risk_limited_quantity_for_stop_distance
from src.backtesting.intrabar_arbitration import IntrabarArbitrationPolicy
from src.backtesting.ledger import FundingSettlementEvent, LedgerConfig
from src.backtesting.liquidation_execution import LiquidationExecutionConfig
from src.backtesting.partial_fills import (
    ExecutionMarketBar,
    LastPriceExecutionBar,
    PartialFillConfig,
)
from src.backtesting.protective_exits import ProtectiveExitConfig
from src.market_data.models import Candle
from src.backtesting.lifecycle_simulation import (
    _dynamic_take_profit_config,
    _funding_in_bucket,
    ValidatedExecutionMarketSeries,
    ValidatedFundingSeries,
    run_unified_lifecycle_simulation,
)

D = Decimal
INTERVAL = 300_000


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
        RiskLimitTier(1, D("300000"), D("0.0033"), D("0.0066"), D("0"), D("150"), True),
        RiskLimitTier(2, D("2000000"), D("0.005"), D("0.01"), D("510"), D("100"), False),
    )


def ledger_config(leverage="10", fee_rate="0.001"):
    return LedgerConfig(
        initial_balance=D("10000"), leverage=D(leverage),
        taker_fee_rate=D(fee_rate), instrument=instrument(), risk_tiers=tiers(),
    )


def partial_config(*, entry_rate="1", exit_rate="1", max_candles=3):
    return PartialFillConfig(
        entry_participation_rate=D(entry_rate),
        stop_exit_participation_rate=D(exit_rate),
        policy="carry", max_candles=max_candles,
        fixed_spread_bps=D("0"), impact_bps_at_full_participation=D("0"),
        fee_rate=D("0.001"),
    )


def market_bar(
    timestamp=INTERVAL, *, last_open="50000", last_high="50500",
    last_low="49500", last_close="50000", volume="1",
    mark_open="50000", mark_high="50500", mark_low="49500",
    mark_close="50000",
):
    last = LastPriceExecutionBar(
        timestamp, "BTCUSDT", D(last_open), D(last_high), D(last_low),
        D(last_close), D(volume), None,
    )
    mark = MarkPriceBar(
        timestamp, D(mark_open), D(mark_high), D(mark_low), D(mark_close)
    )
    return ExecutionMarketBar(last, mark)


def run(*, side="LONG", quantity="0.010", bars=None, protective=None,
        partial=None, leverage="10", funding=(), liquidation=None, policy=None,
        one_minute=None, take_profit_r_multiple=None, close_at_end=False,
        prior_mark_price_close=None, stop_distance=None):
    rows = bars or (market_bar(),)
    return run_unified_lifecycle_simulation(
        intent=EntryIntent(
            0, side, D(quantity),
            D(stop_distance) if stop_distance is not None else None,
        ),
        market_bars=rows,
        interval_ms=INTERVAL,
        ledger_config=ledger_config(leverage),
        partial_fill=partial or partial_config(),
        protective=protective or ProtectiveExitConfig(
            take_profit_price=D("1900000"), take_profit_source="last_price"
        ),
        take_profit_r_multiple=take_profit_r_multiple,
        close_at_end=close_at_end,
        prior_mark_price_close=(
            D(prior_mark_price_close)
            if prior_mark_price_close is not None else None
        ),
        liquidation=liquidation or LiquidationExecutionConfig(
            ioc_participation_rate=D("1"),
            fixed_spread_bps=D("0"),
            impact_bps_at_full_participation=D("0"),
        ),
        arbitration_policy=policy or IntrabarArbitrationPolicy(),
        funding_events=funding,
        one_minute_bars_by_timestamp=one_minute,
    )


def test_long_take_profit_closes_position_and_reconciles_ledger():
    result = run(
        protective=ProtectiveExitConfig(
            take_profit_price=D("51000"), take_profit_source="last_price"
        ),
        bars=(market_bar(last_high="51200", last_close="51000",
                         mark_high="51200", mark_close="51000"),),
    )
    assert result.status == "closed"
    assert result.entry_order_status == "filled"
    assert result.filled_entry_quantity == D("0.010")
    assert result.protective_reason == "take_profit"
    assert result.protective_fills[0].execution_price == D("51000")
    assert result.final_position_quantity == D("0")
    assert result.ledger.final.realized_pnl == D("10.000")
    assert result.ledger.final.equity == result.ledger.final.balance
    assert result.ledger.final.balance == D("10008.990000")


def test_short_stop_loss_closes_position():
    result = run(
        side="SHORT",
        protective=ProtectiveExitConfig(
            stop_loss_price=D("51000"), stop_loss_source="last_price"
        ),
        bars=(market_bar(last_high="51200", last_close="51000",
                         mark_high="51200", mark_close="51000"),),
    )
    assert result.status == "closed"
    assert result.protective_reason == "stop_loss"
    assert result.protective_fills[0].order_side == "BUY"
    assert result.final_position_quantity == D("0")
    assert result.ledger.final.realized_pnl == D("-10.000")


def test_long_stop_loss_closes_position():
    result = run(
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        bars=(market_bar(last_low="48000", last_close="49000",
                         mark_low="48000", mark_close="49000"),),
    )
    assert result.status == "closed"
    assert result.protective_reason == "stop_loss"
    assert result.final_position_quantity == D("0")
    assert result.ledger.final.realized_pnl == D("-10.000")


def test_short_take_profit_closes_position():
    result = run(
        side="SHORT",
        protective=ProtectiveExitConfig(
            take_profit_price=D("49000"), take_profit_source="last_price"
        ),
        bars=(market_bar(last_low="48000", last_close="49000",
                         mark_low="48000", mark_close="49000"),),
    )
    assert result.status == "closed"
    assert result.protective_reason == "take_profit"
    assert result.protective_fills[0].order_side == "BUY"
    assert result.final_position_quantity == D("0")
    assert result.ledger.final.realized_pnl == D("10.000")


def test_configured_protective_tie_break_is_applied():
    result = run(
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price",
            take_profit_price=D("51000"), take_profit_source="last_price",
        ),
        bars=(market_bar(last_high="52000", last_low="48000",
                         mark_high="52000", mark_low="48000"),),
        policy=IntrabarArbitrationPolicy("take_profit_first"),
    )
    assert result.protective_reason == "take_profit"


def test_liquidation_wins_same_candle_conflict_with_protective_exit():
    result = run(
        leverage="150",
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49500"), stop_loss_source="last_price",
            take_profit_price=D("51000"), take_profit_source="last_price",
        ),
        bars=(market_bar(last_high="52000", last_low="48000",
                         mark_high="52000", mark_low="49000"),),
    )
    assert result.status == "liquidated"
    assert result.protective_fills == ()
    assert result.protective_reason is None
    assert result.liquidation_results[0].status == "liquidated"


def test_funding_at_candle_boundary_precedes_next_mark_open_and_entry_fill():
    rows = (
        market_bar(volume="0", mark_close="49900"),
        market_bar(2 * INTERVAL, volume="1", mark_open="50050"),
    )
    result = run(
        bars=rows,
        funding=(FundingSettlementEvent(
            "boundary-funding", 2 * INTERVAL, D("0.001"), D("50050")
        ),),
    )
    assert result.status == "open_at_end"
    assert result.funding_event_ids == ("boundary-funding",)
    assert result.ledger.final.funding_cashflow == D("0")
    assert result.ledger.final.signed_position_quantity == D("0.010")

    event_ids = result.ledger.event_ids
    prior_close_index = event_ids.index(f"lifecycle-mark-close-{2 * INTERVAL}")
    funding_index = event_ids.index("boundary-funding")
    next_open_index = event_ids.index(f"lifecycle-mark-open-{2 * INTERVAL}")
    entry_index = next(
        index for index, event_id in enumerate(event_ids)
        if event_id.startswith("lifecycle-entry-")
    )
    assert prior_close_index < funding_index < next_open_index < entry_index
    assert result.ledger.snapshots[prior_close_index].mark_price == D("49900")
    assert result.ledger.snapshots[funding_index].mark_price == D("50050")
    assert result.ledger.snapshots[next_open_index].mark_price == D("50050")


def test_funding_at_first_execution_open_preserves_full_boundary_order():
    result = run(
        bars=(market_bar(mark_open="50050"),),
        funding=(FundingSettlementEvent(
            "first-open-funding", INTERVAL, D("0.001"), D("50050")
        ),),
        prior_mark_price_close="49900",
    )
    assert result.status == "open_at_end"
    assert result.funding_event_ids == ("first-open-funding",)
    assert result.ledger.final.funding_cashflow == D("0")
    assert result.ledger.final.signed_position_quantity == D("0.010")

    event_ids = result.ledger.event_ids
    prior_close_index = event_ids.index(
        f"lifecycle-prior-mark-close-{INTERVAL}"
    )
    funding_index = event_ids.index("first-open-funding")
    mark_open_index = event_ids.index(f"lifecycle-mark-open-{INTERVAL}")
    entry_index = next(
        index for index, event_id in enumerate(event_ids)
        if event_id.startswith("lifecycle-entry-")
    )
    assert prior_close_index < funding_index < mark_open_index < entry_index
    assert result.ledger.snapshots[prior_close_index].mark_price == D("49900")
    assert result.ledger.snapshots[funding_index].mark_price == D("50050")
    assert result.ledger.snapshots[mark_open_index].mark_price == D("50050")


def test_first_open_funding_fails_closed_without_preceding_mark_close():
    with pytest.raises(ValueError, match="preceding candle Mark Price close"):
        run(
            bars=(market_bar(mark_open="50050"),),
            funding=(FundingSettlementEvent(
                "first-open-funding-missing-close", INTERVAL, D("0.001"), D("50050")
            ),),
        )


def test_funding_at_candle_close_posts_after_protective_exit():
    result = run(
        protective=ProtectiveExitConfig(
            take_profit_price=D("51000"), take_profit_source="last_price"
        ),
        bars=(market_bar(last_high="51200", last_close="51000"),),
        funding=(FundingSettlementEvent(
            "funding-after-tp", 2 * INTERVAL, D("0.001"), D("50000")
        ),),
    )
    assert result.status == "closed"
    assert result.funding_event_ids == ("funding-after-tp",)
    assert result.ledger.final.funding_cashflow == D("0")
    assert result.ledger.final.signed_position_quantity == D("0")


def test_boundary_funding_mark_price_overrides_preceding_candle_close():
    result = run(
        bars=(market_bar(mark_close="49900"),),
        funding=(FundingSettlementEvent(
            "boundary-mark-price", 2 * INTERVAL, D("0.001"), D("50050")
        ),),
    )
    funding_index = result.ledger.event_ids.index("boundary-mark-price")
    assert result.ledger.snapshots[funding_index].mark_price == D("50050")
    assert result.ledger.final.mark_price == D("50050")
    assert result.ledger.final.funding_cashflow == D("-0.500500")


def test_funding_at_candle_close_posts_after_liquidation():
    result = run(
        leverage="150",
        bars=(market_bar(last_low="48900", mark_low="49000"),),
        funding=(FundingSettlementEvent(
            "funding-after-liquidation", 2 * INTERVAL, D("0.001"), D("50000")
        ),),
    )
    assert result.status == "liquidated"
    assert result.funding_event_ids == ("funding-after-liquidation",)
    assert result.ledger.final.funding_cashflow == D("0")
    assert result.ledger.final.signed_position_quantity == D("0")


def test_partial_entry_then_same_candle_exit_cancels_entry_remainder():
    result = run(
        quantity="0.020",
        partial=partial_config(entry_rate="0.5", exit_rate="1"),
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        bars=(market_bar(last_low="48000", mark_low="48000", volume="0.020"),),
    )
    assert result.status == "closed"
    assert result.filled_entry_quantity == D("0.010")
    assert result.unfilled_entry_quantity == D("0.010")
    assert result.entry_order_status == "cancelled"
    assert sum((fill.quantity for fill in result.protective_fills), D("0")) == D("0.010")
    assert result.final_position_quantity == D("0")


def test_partial_protective_exit_carries_only_actual_remaining_position():
    rows = (
        market_bar(last_low="48000", mark_low="48000", volume="0.020"),
        market_bar(2 * INTERVAL, last_open="48000", last_high="48500",
                   last_low="47000", last_close="48000", mark_open="48000",
                   mark_high="48500", mark_low="47000", mark_close="48000",
                   volume="0.020"),
        market_bar(3 * INTERVAL, last_open="48000", last_high="48500",
                   last_low="47000", last_close="48000", mark_open="48000",
                   mark_high="48500", mark_low="47000", mark_close="48000",
                   volume="0.020"),
    )
    result = run(
        quantity="0.020",
        partial=partial_config(exit_rate="0.25", max_candles=3),
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        bars=rows,
    )
    assert result.status == "open_at_end"
    assert len(result.protective_fills) == 3
    assert sum((fill.quantity for fill in result.protective_fills), D("0")) == D("0.015")
    assert result.final_position_quantity == D("0.005")
    assert result.protective_state.active is False
    assert result.ledger.final.equity == (
        result.ledger.final.balance + result.ledger.final.unrealized_pnl
    )


def test_mark_price_liquidation_executes_bankruptcy_takeover():
    result = run(
        leverage="150",
        protective=ProtectiveExitConfig(
            take_profit_price=D("1900000"), take_profit_source="last_price"
        ),
        bars=(market_bar(last_low="48900", mark_low="49000"),),
    )
    assert result.status == "liquidated"
    assert len(result.liquidation_results) == 1
    liquidation_result = result.liquidation_results[0]
    assert liquidation_result.status == "liquidated"
    assert liquidation_result.bankruptcy_price is not None
    assert result.ledger.final.liquidated_quantity == D("0.010")
    assert result.final_position_quantity == D("0")


def test_liquidation_ioc_can_restore_safety_and_keep_position_open():
    rows = (
        market_bar(
            last_low="49600", last_high="50100", last_close="50000",
            volume="10", mark_low="49680", mark_high="50100", mark_close="50000",
        ),
        market_bar(
            2 * INTERVAL, last_open="50000", last_high="50100",
            last_low="49900", last_close="50000", volume="10",
            mark_open="50000", mark_high="50100", mark_low="49900",
            mark_close="50000",
        ),
    )
    result = run(
        quantity="10",
        leverage="100",
        bars=rows,
        protective=ProtectiveExitConfig(
            take_profit_price=D("1900000"), take_profit_source="last_price"
        ),
    )
    assert result.status == "open_at_end"
    assert len(result.liquidation_results) == 1
    liquidation_result = result.liquidation_results[0]
    assert liquidation_result.status == "position_reduced"
    assert liquidation_result.ioc_filled_quantity == D("3.961")
    assert liquidation_result.remaining_quantity == D("6.039")
    assert result.final_position_quantity == D("6.039")
    assert result.ledger.final.liquidated_quantity == D("0")


def test_one_minute_refinement_changes_arbitration_without_changing_carry_cadence():
    minutes = (
        market_bar(
            INTERVAL, last_open="50000", last_high="50100", last_low="49900",
            last_close="50050", volume="1", mark_open="50000",
            mark_high="50100", mark_low="49900", mark_close="50050",
        ),
        market_bar(
            INTERVAL + 60_000, last_open="50050", last_high="51000",
            last_low="50000", last_close="50900", volume="1",
            mark_open="50050", mark_high="51000", mark_low="50000",
            mark_close="50900",
        ),
        market_bar(
            INTERVAL + 120_000, last_open="50900", last_high="52000",
            last_low="48000", last_close="49000", volume="1",
            mark_open="50900", mark_high="52000", mark_low="48000",
            mark_close="49000",
        ),
        market_bar(
            INTERVAL + 180_000, last_open="49000", last_high="50000",
            last_low="48500", last_close="49500", volume="1",
            mark_open="49000", mark_high="50000", mark_low="48500",
            mark_close="49500",
        ),
        market_bar(
            INTERVAL + 240_000, last_open="49500", last_high="50100",
            last_low="49000", last_close="50000", volume="1",
            mark_open="49500", mark_high="50100", mark_low="49000",
            mark_close="50000",
        ),
    )
    parent = market_bar(
        INTERVAL, last_open="50000", last_high="52000", last_low="48000",
        last_close="50000", volume="5", mark_open="50000",
        mark_high="52000", mark_low="48000", mark_close="50000",
    )
    protective = ProtectiveExitConfig(
        stop_loss_price=D("49000"), stop_loss_source="last_price",
        take_profit_price=D("51000"), take_profit_source="last_price",
    )
    refined = run(
        bars=(parent,), protective=protective,
        one_minute={INTERVAL: minutes},
    )
    coarse = run(bars=(parent,), protective=protective)

    assert refined.status == "closed"
    assert refined.resolution == "one_minute"
    assert refined.protective_reason == "take_profit"
    # Fills and max_candles remain on the parent interval; 1m only resolves order.
    assert refined.protective_fills[0].timestamp_ms == INTERVAL
    assert coarse.protective_reason == "stop_loss"


def test_liquidation_reduction_continues_to_next_candle_protective_exit():
    rows = (
        market_bar(
            last_low="49600", last_high="50100", last_close="50000",
            volume="10", mark_low="49680", mark_high="50100", mark_close="50000",
        ),
        market_bar(
            2 * INTERVAL, last_open="50000", last_high="50100",
            last_low="49900", last_close="50000", volume="10",
            mark_open="50000", mark_high="50100", mark_low="49900",
            mark_close="50000",
        ),
        market_bar(
            3 * INTERVAL, last_open="50000", last_high="52000",
            last_low="49900", last_close="51000", volume="10",
            mark_open="50000", mark_high="52000", mark_low="49900",
            mark_close="51000",
        ),
    )
    result = run(
        quantity="10",
        leverage="100",
        bars=rows,
        protective=ProtectiveExitConfig(
            take_profit_price=D("51000"), take_profit_source="last_price"
        ),
    )
    assert result.status == "closed"
    assert result.liquidation_results[0].status == "position_reduced"
    assert result.liquidation_results[0].remaining_quantity == D("6.039")
    assert result.protective_reason == "take_profit"
    assert result.protective_fills[0].quantity == D("6.039")
    assert result.final_position_quantity == D("0")


def test_partial_entry_cancel_policy_keeps_only_filled_exposure():
    partial = PartialFillConfig(
        entry_participation_rate=D("1"),
        stop_exit_participation_rate=D("1"),
        policy="cancel",
        max_candles=3,
        fixed_spread_bps=D("0"),
        impact_bps_at_full_participation=D("0"),
        fee_rate=D("0.001"),
    )
    result = run(
        quantity="0.010",
        partial=partial,
        bars=(market_bar(volume="0.005"),),
    )
    assert result.status == "open_at_end"
    assert result.entry_order_status == "cancelled"
    assert result.filled_entry_quantity == D("0.005")
    assert result.unfilled_entry_quantity == D("0.005")
    assert result.final_position_quantity == D("0.005")


def test_flat_funding_event_is_recorded_with_zero_cashflow():
    result = run(
        bars=(market_bar(volume="0"),),
        funding=(FundingSettlementEvent(
            "flat-funding", 2 * INTERVAL, D("0.001"), D("50000")
        ),),
    )
    assert result.status == "expired"
    assert result.funding_event_ids == ("flat-funding",)
    assert result.ledger.final.funding_cashflow == D("0")


def test_duplicate_funding_event_ids_fail_closed():
    with pytest.raises(ValueError, match="funding event IDs must be non-empty and unique"):
        run(funding=(
            FundingSettlementEvent("duplicate", 2 * INTERVAL, D("0.001"), D("50000")),
            FundingSettlementEvent("duplicate", 3 * INTERVAL, D("0.001"), D("50000")),
        ))


def test_missing_parent_candle_fails_closed():
    with pytest.raises(ValueError, match="market candles must be continuous"):
        run(bars=(market_bar(), market_bar(3 * INTERVAL)))


def test_incomplete_one_minute_refinement_fails_closed():
    with pytest.raises(ValueError, match="1m mapping must cover every parent candle"):
        run(bars=(market_bar(),), one_minute={})


def test_funding_is_posted_once_into_the_same_lifecycle_ledger():
    result = run(
        funding=(FundingSettlementEvent("funding-1", 2 * INTERVAL, D("0.001"), D("50000")),),
    )
    assert result.status == "open_at_end"
    assert result.funding_event_ids == ("funding-1",)
    assert result.ledger.final.funding_cashflow == D("-0.500000")
    assert result.ledger.final.equity == (
        result.ledger.final.balance + result.ledger.final.unrealized_pnl
    )


def test_funding_settles_while_carried_protective_order_has_no_fill():
    rows = (
        market_bar(last_low="48000", mark_low="48000", volume="0.010"),
        market_bar(
            2 * INTERVAL, last_open="50000", last_high="50100",
            last_low="49900", last_close="50000", volume="0",
            mark_open="50000", mark_high="50100", mark_low="49900",
            mark_close="50000",
        ),
    )
    result = run(
        bars=rows,
        partial=partial_config(exit_rate="0.000001", max_candles=3),
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        funding=(FundingSettlementEvent(
            "funding-during-carried-exit", 3 * INTERVAL, D("0.001"), D("50000")
        ),),
    )
    assert result.status == "open_at_end"
    assert result.protective_state.active is True
    assert result.protective_fills == ()
    assert result.funding_event_ids == ("funding-during-carried-exit",)
    assert result.ledger.final.funding_cashflow == D("-0.500000")


def test_funding_strictly_inside_candle_is_rejected_even_with_liquidation():
    with pytest.raises(ValueError, match="not aligned to candle boundary"):
        run(
            leverage="150",
            bars=(market_bar(last_low="48900", mark_low="49000"),),
            funding=(FundingSettlementEvent(
                "funding-inside-liquidation", 450_000, D("0.001"), D("50000")
            ),),
        )


def test_funding_strictly_inside_candle_is_rejected_even_with_protective_exit():
    with pytest.raises(ValueError, match="not aligned to candle boundary"):
        run(
            protective=ProtectiveExitConfig(
                take_profit_price=D("51000"), take_profit_source="last_price"
            ),
            bars=(market_bar(last_high="51200", mark_high="51200"),),
            funding=(FundingSettlementEvent(
                "funding-inside-protective", 450_000, D("0.001"), D("50000")
            ),),
        )


def test_zero_fill_at_end_of_data_is_expired_and_reports_unfilled_quantity():
    result = run(
        protective=ProtectiveExitConfig(
            take_profit_price=D("1900000"), take_profit_source="last_price"
        ),
        bars=(market_bar(volume="0"),),
    )
    assert result.status == "expired"
    assert result.entry_order_status == "expired"
    assert result.normalized_entry_quantity == D("0.010")
    assert result.filled_entry_quantity == D("0")
    assert result.unfilled_entry_quantity == D("0.010")
    assert result.final_position_quantity == D("0")



def test_dynamic_two_r_target_uses_weighted_average_actual_entry_fill_long():
    rows = (
        market_bar(
            last_open="50000", last_high="50100", last_low="49900",
            last_close="50000", volume="0.010",
        ),
        market_bar(
            2 * INTERVAL, last_open="51000", last_high="53600",
            last_low="50900", last_close="53500", volume="0.010",
            mark_open="51000", mark_high="53600", mark_low="50900",
            mark_close="53500",
        ),
    )
    result = run(
        quantity="0.010",
        partial=partial_config(entry_rate="0.5", exit_rate="1"),
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        bars=rows,
        take_profit_r_multiple=D("2"),
        close_at_end=True,
    )
    assert result.status == "closed"
    assert result.ledger.final.average_entry_price is None
    assert sum((fill.quantity for fill in result.entry_fills), D("0")) == D("0.010")
    assert result.entry_fills[0].execution_price == D("50000")
    assert result.entry_fills[1].execution_price == D("51000")
    # Average entry 50,500; risk 1,500; 2R target 53,500.
    assert result.protective_reason == "take_profit"
    assert result.protective_fills[0].execution_price == D("53500")
    assert result.terminal_close_fill is None


def test_dynamic_two_r_target_uses_actual_average_entry_short():
    result = run(
        side="SHORT",
        protective=ProtectiveExitConfig(
            stop_loss_price=D("51000"), stop_loss_source="last_price"
        ),
        bars=(market_bar(
            last_open="50000", last_high="50100", last_low="47900",
            last_close="48000", mark_open="50000", mark_high="50100",
            mark_low="47900", mark_close="48000",
        ),),
        take_profit_r_multiple=D("2"),
    )
    assert result.status == "closed"
    assert result.protective_reason == "take_profit"
    # Average entry 50,000; risk 1,000; 2R target 48,000.
    assert result.protective_fills[0].execution_price == D("48000")
    assert result.final_position_quantity == D("0")


def test_dynamic_target_rejects_stop_that_is_not_protective_after_actual_fill():
    with pytest.raises(ValueError, match="Stop Loss non-protective"):
        run(
            protective=ProtectiveExitConfig(
                stop_loss_price=D("50000"), stop_loss_source="last_price"
            ),
            bars=(market_bar(last_open="49900", last_high="50100",
                             last_low="49800", mark_open="49900",
                             mark_high="50100", mark_low="49800"),),
            take_profit_r_multiple=D("2"),
        )


def test_synthetic_end_of_data_close_flattens_long_with_adverse_fixed_costs():
    partial = PartialFillConfig(
        entry_participation_rate=D("1"), stop_exit_participation_rate=D("1"),
        policy="carry", max_candles=3, fixed_spread_bps=D("1"),
        impact_bps_at_full_participation=D("0"), fee_rate=D("0.001"),
        fixed_impact_bps=D("1"),
    )
    result = run(
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        partial=partial,
        bars=(market_bar(last_close="50100", mark_close="50100"),),
        close_at_end=True,
    )
    fill = result.terminal_close_fill
    assert result.status == "closed"
    assert fill is not None
    assert fill.order_side == "SELL"
    assert fill.quantity == D("0.010")
    assert fill.timestamp_ms == 2 * INTERVAL + 1
    assert fill.reference_open == D("50100")
    assert fill.spread_bps == D("1")
    assert fill.impact_bps == D("1")
    assert fill.execution_price == D("50089.9")
    assert result.final_position_quantity == D("0")
    assert result.ledger.final.equity == result.ledger.final.balance
    assert result.transitions[-1].cause == "synthetic_end_of_data_close"


def test_synthetic_end_of_data_close_flattens_short_adversely():
    partial = PartialFillConfig(
        entry_participation_rate=D("1"), stop_exit_participation_rate=D("1"),
        policy="carry", max_candles=3, fixed_spread_bps=D("1"),
        impact_bps_at_full_participation=D("0"), fee_rate=D("0.001"),
        fixed_impact_bps=D("1"),
    )
    result = run(
        side="SHORT",
        protective=ProtectiveExitConfig(
            stop_loss_price=D("51000"), stop_loss_source="last_price"
        ),
        partial=partial,
        bars=(market_bar(last_close="49900", mark_close="49900"),),
        close_at_end=True,
    )
    fill = result.terminal_close_fill
    assert result.status == "closed"
    assert fill is not None
    assert fill.order_side == "BUY"
    assert fill.execution_price == D("49910.0")
    assert result.final_position_quantity == D("0")


def test_dynamic_take_profit_rejects_static_take_profit_configuration():
    with pytest.raises(ValueError, match="dynamic and static"):
        run(
            protective=ProtectiveExitConfig(
                stop_loss_price=D("49000"), stop_loss_source="last_price",
                take_profit_price=D("52000"), take_profit_source="last_price",
            ),
            take_profit_r_multiple=D("2"),
        )


def test_market_bars_start_index_uses_next_execution_candle_without_copying_contract():
    rows = (market_bar(), market_bar(2 * INTERVAL))
    result = run_unified_lifecycle_simulation(
        intent=EntryIntent(0, "LONG", D("0.010")),
        market_bars=rows,
        market_bars_start_index=0,
        interval_ms=INTERVAL,
        ledger_config=ledger_config(),
        partial_fill=partial_config(),
        protective=ProtectiveExitConfig(
            take_profit_price=D("1900000"), take_profit_source="last_price"
        ),
        liquidation=LiquidationExecutionConfig(
            ioc_participation_rate=D("1"),
            fixed_spread_bps=D("0"),
            impact_bps_at_full_participation=D("0"),
        ),
    )
    assert result.filled_entry_quantity == D("0.010")



def test_dynamic_two_r_target_rounds_away_from_entry_for_both_sides():
    long_config = _dynamic_take_profit_config(
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49999.9"), stop_loss_source="last_price"
        ),
        side="LONG",
        average_entry_price=D("50000.05"),
        instrument=instrument(),
        risk_multiple=D("2"),
    )
    short_config = _dynamic_take_profit_config(
        protective=ProtectiveExitConfig(
            stop_loss_price=D("50000.2"), stop_loss_source="last_price"
        ),
        side="SHORT",
        average_entry_price=D("50000.05"),
        instrument=instrument(),
        risk_multiple=D("2"),
    )
    assert long_config.take_profit_price == D("50000.4")
    assert short_config.take_profit_price == D("49999.7")


def test_funding_bucket_uses_open_exclusive_close_inclusive_boundaries():
    events = (
        FundingSettlementEvent("f100", 100, D("0.001"), D("50000")),
        FundingSettlementEvent("f200", 200, D("0.002"), D("50100")),
        FundingSettlementEvent("f300", 300, D("0.003"), D("50200")),
    )
    assert tuple(item.event_id for item in _funding_in_bucket(events, 100, 200)) == ("f200",)
    assert _funding_in_bucket(events, 200, 200) == ()
    assert tuple(item.event_id for item in _funding_in_bucket(events, 0, 300)) == (
        "f100", "f200", "f300"
    )



def test_prevalidated_market_and_funding_windows_reuse_series_without_changing_lifecycle():
    bars = (
        market_bar(INTERVAL),
        market_bar(2 * INTERVAL),
        market_bar(3 * INTERVAL),
    )
    market = ValidatedExecutionMarketSeries(bars, INTERVAL)
    funding = ValidatedFundingSeries((
        FundingSettlementEvent(
            "validated-funding",
            3 * INTERVAL,
            D("0.001"),
            D("50000"),
        ),
    ))
    result = run_unified_lifecycle_simulation(
        intent=EntryIntent(INTERVAL, "LONG", D("0.010")),
        market_bars=market,
        market_bars_start_index=1,
        interval_ms=INTERVAL,
        ledger_config=ledger_config(),
        partial_fill=partial_config(),
        protective=ProtectiveExitConfig(
            take_profit_price=D("1900000"), take_profit_source="last_price"
        ),
        liquidation=LiquidationExecutionConfig(
            ioc_participation_rate=D("1"),
            fixed_spread_bps=D("0"),
            impact_bps_at_full_participation=D("0"),
        ),
        funding_events=funding,
    )
    assert result.status == "open_at_end"
    assert result.funding_event_ids == ("validated-funding",)
    assert result.ledger.final.signed_position_quantity == D("0.010")


def test_prevalidated_market_series_rejects_gaps_and_wrong_intervals():
    with pytest.raises(ValueError, match="continuous"):
        ValidatedExecutionMarketSeries(
            (market_bar(INTERVAL), market_bar(3 * INTERVAL)), INTERVAL
        )
    with pytest.raises(ValueError, match="interval-aligned"):
        ValidatedExecutionMarketSeries((market_bar(INTERVAL + 1),), INTERVAL)


def test_prevalidated_funding_series_rejects_duplicate_or_unordered_events():
    with pytest.raises(ValueError, match="unique"):
        ValidatedFundingSeries((
            FundingSettlementEvent("same", INTERVAL, D("0"), D("50000")),
            FundingSettlementEvent("same", 2 * INTERVAL, D("0"), D("50000")),
        ))
    with pytest.raises(ValueError, match="strictly ordered"):
        ValidatedFundingSeries((
            FundingSettlementEvent("later", 2 * INTERVAL, D("0"), D("50000")),
            FundingSettlementEvent("earlier", INTERVAL, D("0"), D("50000")),
        ))



def test_unfilled_entry_stops_at_expiry_without_scanning_later_market_data():
    rows = tuple(
        market_bar(timestamp, volume="0")
        for timestamp in (
            INTERVAL, 2 * INTERVAL, 3 * INTERVAL,
            4 * INTERVAL, 5 * INTERVAL, 6 * INTERVAL,
        )
    )
    funding = (
        FundingSettlementEvent(
            "funding-at-flat-expiry-boundary", 4 * INTERVAL,
            D("0.001"), D("50000"),
        ),
    )
    result = run(
        bars=rows,
        partial=partial_config(max_candles=3),
        funding=funding,
    )
    assert result.status == "expired"
    assert result.entry_order_status == "expired"
    assert result.filled_entry_quantity == D("0")
    assert result.funding_event_ids == ("funding-at-flat-expiry-boundary",)
    assert result.ledger.final.funding_cashflow == D("0")
    assert result.ledger.final.timestamp_ms == 4 * INTERVAL
    assert result.transitions[-1].cause == "entry_order_expired_without_position"


def test_validated_funding_series_uses_the_same_exclusive_inclusive_window():
    from src.backtesting.lifecycle_simulation import ValidatedFundingSeries

    events = ValidatedFundingSeries((
        FundingSettlementEvent("before", INTERVAL, D("0.001"), D("50000")),
        FundingSettlementEvent("inside", 2 * INTERVAL, D("0.001"), D("50000")),
        FundingSettlementEvent("end", 3 * INTERVAL, D("0.001"), D("50000")),
        FundingSettlementEvent("after", 4 * INTERVAL, D("0.001"), D("50000")),
    ))
    window = events.window(
        first_open_ms=INTERVAL, final_close_ms=3 * INTERVAL
    )
    assert tuple(item.event_id for item in window) == ("before", "inside", "end")



def test_prevalidated_series_are_immutable_after_validation():
    market = ValidatedExecutionMarketSeries((market_bar(INTERVAL),), INTERVAL)
    funding = ValidatedFundingSeries((
        FundingSettlementEvent("immutable", INTERVAL, D("0"), D("50000")),
    ))
    with pytest.raises(AttributeError):
        market.interval_ms = 1
    with pytest.raises(AttributeError):
        funding._timestamps = ()


@pytest.mark.parametrize(
    ("side", "stop_distance", "last_high", "last_low", "expected_stop"),
    [
        ("LONG", "1000.05", "50500", "48999.9", D("48999.9")),
        ("SHORT", "1000.05", "51000.1", "49500", D("51000.1")),
    ],
)
def test_dynamic_atr_stop_uses_actual_entry_and_rounds_outward(
    side, stop_distance, last_high, last_low, expected_stop
):
    result = run(
        side=side,
        stop_distance=stop_distance,
        protective=ProtectiveExitConfig(allow_empty=True),
        take_profit_r_multiple=D("2"),
        bars=(market_bar(
            last_high=last_high, last_low=last_low,
            mark_high=last_high, mark_low=last_low,
        ),),
    )
    assert result.status == "closed"
    assert result.protective_reason == "stop_loss"
    assert result.protective_fills[0].reference_open == expected_stop
    assert result.final_position_quantity == D("0")


def test_dynamic_atr_stop_distance_is_carried_by_strategy_contract_to_intent():
    from src.backtesting.strategy_contract import StrategyDecision

    decision = StrategyDecision(
        strategy_id="LEGACY_EMA_ATR", strategy_version="1.0.0",
        decision="LONG", source_candle_open_ms=0,
        decision_timestamp_ms=INTERVAL, reason_code="ema_bullish_cross",
        stop_distance=D("123.45"),
    )
    intent = decision.to_entry_intent(interval_ms=INTERVAL, quantity=D("0.010"))
    assert intent.stop_distance == D("123.45")


def test_dynamic_stop_distance_rejects_conflicting_static_stop():
    with pytest.raises(ValueError, match="dynamic and static Stop Loss"):
        run(
            stop_distance="1000",
            protective=ProtectiveExitConfig(
                stop_loss_price=D("49000"), stop_loss_source="last_price"
            ),
            take_profit_r_multiple=D("2"),
        )


def test_decimal_ema_atr_signal_runs_through_shared_contract_and_lifecycle():
    closes = [
        D(value) for value in (
            "50000", "50100", "50200", "50300", "50400",
            "50300", "50200", "50100", "50000", "49900",
            "49800", "49900", "50000", "50100", "50200",
        )
    ]
    candles = tuple(Candle(
        symbol="BTCUSDT", interval="5m", open_time_ms=index * INTERVAL,
        open=close, high=close + D("100"), low=close - D("100"),
        close=close, base_volume=D("1"), quote_volume=D("50000"),
    ) for index, close in enumerate(closes))
    decisions = generate_ema_atr_decisions(
        candles, interval_ms=INTERVAL, fast_ema=2, slow_ema=3,
        atr_period=2, stop_atr_multiple=D("2"),
    )
    assert decisions
    decision = decisions[-1]
    assert decision.stop_distance is not None
    intent = decision.to_entry_intent(
        interval_ms=INTERVAL, quantity=D("0.010")
    )
    assert intent.stop_distance == decision.stop_distance

    entry_open_ms = decision.source_candle_open_ms + INTERVAL
    result = run_unified_lifecycle_simulation(
        intent=intent,
        market_bars=(market_bar(
            timestamp=entry_open_ms,
            last_open="50000", last_high="52000", last_low="48000",
            last_close="50000", mark_open="50000", mark_high="52000",
            mark_low="48000", mark_close="50000",
        ),),
        interval_ms=INTERVAL,
        ledger_config=ledger_config(),
        partial_fill=partial_config(),
        protective=ProtectiveExitConfig(allow_empty=True),
        liquidation=LiquidationExecutionConfig(
            ioc_participation_rate=D("1"), fixed_spread_bps=D("0"),
            impact_bps_at_full_participation=D("0"),
        ),
        take_profit_r_multiple=D("2"),
    )
    assert result.status == "closed"
    assert result.protective_reason == "stop_loss"
    assert result.protective_fills
    assert result.final_position_quantity == D("0")
    assert result.ledger.final.equity == result.ledger.final.balance


def test_dynamic_atr_stop_reanchors_after_partial_entry_vwap_changes():
    rows = (
        market_bar(
            last_open="50000", last_high="50200", last_low="49800",
            last_close="50000", volume="0.020",
            mark_open="50000", mark_high="50200", mark_low="49800", mark_close="50000",
        ),
        market_bar(
            2 * INTERVAL,
            last_open="51000", last_high="51200", last_low="49400",
            last_close="50500", volume="0.020",
            mark_open="51000", mark_high="51200", mark_low="49400", mark_close="50500",
        ),
    )
    result = run(
        quantity="0.020", stop_distance="1000", bars=rows,
        partial=partial_config(entry_rate="0.5", exit_rate="1"),
        protective=ProtectiveExitConfig(allow_empty=True),
        take_profit_r_multiple=D("2"),
    )
    assert result.status == "closed"
    assert result.filled_entry_quantity == D("0.020")
    assert result.protective_reason == "stop_loss"
    assert result.protective_fills[0].reference_open == D("49500")
    assert result.final_position_quantity == D("0")


@pytest.mark.parametrize(
    ("fee_rate", "risk_fraction"),
    [("0", "0.005"), ("0.00055", "0.00510945")],
)
def test_legacy_and_decimal_lifecycle_match_single_trade_event_ledger_on_controlled_fixture(
    fee_rate, risk_fraction
):
    # Three flat closes establish the slow EMA. The fourth candle creates one
    # bullish crossover; the fifth candle fills at 102 and reaches the 2R target.
    closes = (D("100"), D("100"), D("100"), D("102"), D("102"))
    candles = tuple(Candle(
        symbol="BTCUSDT", interval="5m", open_time_ms=index * INTERVAL,
        open=close,
        high=(D("113") if index == 4 else close + D("1")),
        low=close - D("1"), close=close,
        base_volume=D("100"), quote_volume=D("10000"),
    ) for index, close in enumerate(closes))
    decisions = generate_ema_atr_decisions(
        candles, interval_ms=INTERVAL, fast_ema=2, slow_ema=3,
        atr_period=2, stop_atr_multiple=D("2"),
    )
    assert len(decisions) == 1
    decision = decisions[0]
    assert decision.decision == "LONG"
    assert decision.source_candle_open_ms == 3 * INTERVAL
    assert decision.stop_distance == D("5")

    legacy_bars = tuple(Bar(
        timestamp_ms=row.open_time_ms, symbol=row.symbol,
        open=float(row.open), high=float(row.high),
        low=float(row.low), close=float(row.close),
    ) for row in candles)
    legacy = run_backtest(legacy_bars, BacktestConfig(
        initial_equity=10_000.0, risk_per_trade=float(risk_fraction), max_leverage=3.0,
        fee_rate=float(fee_rate), slippage_rate=0.0, fast_ema=2, slow_ema=3,
        atr_period=2, stop_atr_multiple=2.0, reward_risk=2.0,
    ))
    assert len(legacy.trades) == 1
    legacy_trade = legacy.trades[0]
    assert legacy_trade.side == "LONG"
    assert legacy_trade.entry_time_ms == 4 * INTERVAL
    assert legacy_trade.exit_time_ms == 4 * INTERVAL
    assert legacy_trade.entry_price == 102.0
    assert legacy_trade.exit_price == 112.0
    assert legacy_trade.quantity == 10.0
    assert legacy_trade.exit_reason == "target"

    # On the zero-fee vector, independently verify Decimal risk sizing.
    if D(fee_rate) == D("0"):
        sized_quantity, estimated_entry, sizing_stop, rejection = (
            calculate_risk_limited_quantity_for_stop_distance(
                equity=D("10000"), side="LONG", stop_distance=decision.stop_distance,
                entry_reference=D("102"), instrument=instrument(), risk_tiers=tiers(),
                risk_fraction=D("0.005"), max_leverage=D("3"),
                spread_bps=D("0"), impact_bps=D("0"),
            )
        )
        assert (sized_quantity, estimated_entry, sizing_stop, rejection) == (
            D("10"), D("102"), D("97"), None
        )
        assert sized_quantity == D(str(legacy_trade.quantity))
    else:
        sized_quantity = D(str(legacy_trade.quantity))

    # Use the legacy quantity to isolate event and accounting parity.
    intent = decision.to_entry_intent(
        interval_ms=INTERVAL, quantity=sized_quantity
    )
    paired_bar = market_bar(
        timestamp=4 * INTERVAL, last_open="102", last_high="113",
        last_low="101", last_close="102", volume="100",
        mark_open="102", mark_high="113", mark_low="101", mark_close="102",
    )
    result = run_unified_lifecycle_simulation(
        intent=intent, market_bars=(paired_bar,), interval_ms=INTERVAL,
        ledger_config=ledger_config(leverage="1.5", fee_rate=fee_rate),
        partial_fill=PartialFillConfig(
            entry_participation_rate=D("1"), stop_exit_participation_rate=D("1"),
            policy="carry", max_candles=1, fixed_spread_bps=D("0"),
            impact_bps_at_full_participation=D("0"), fee_rate=D(fee_rate),
        ),
        protective=ProtectiveExitConfig(allow_empty=True),
        liquidation=LiquidationExecutionConfig(
            ioc_participation_rate=D("1"), fixed_spread_bps=D("0"),
            impact_bps_at_full_participation=D("0"),
        ),
        take_profit_r_multiple=D("2"),
    )

    assert result.status == "closed"
    assert result.protective_reason == "take_profit"
    assert result.entry_fills[0].timestamp_ms == legacy_trade.entry_time_ms
    assert result.entry_fills[0].execution_price == D(str(legacy_trade.entry_price))
    assert result.entry_fills[0].quantity == D(str(legacy_trade.quantity))
    assert result.protective_fills[0].timestamp_ms == legacy_trade.exit_time_ms
    assert result.protective_fills[0].reference_open == D(str(legacy_trade.exit_price))
    assert result.protective_fills[0].execution_price == D(str(legacy_trade.exit_price))
    assert result.ledger.final.realized_pnl == D(str(legacy_trade.gross_pnl))
    assert result.ledger.final.fees_paid == D(str(legacy_trade.fees))
    assert result.ledger.final.funding_cashflow == D(str(legacy_trade.funding)) == D("0")
    assert result.ledger.final.balance == D("10000") + D(str(legacy_trade.net_pnl))
    assert result.ledger.final.balance == D(str(legacy.final_equity))
    assert result.ledger.final.equity == result.ledger.final.balance
    assert result.final_position_quantity == D("0")



def test_legacy_and_decimal_lifecycle_reconcile_slippage_and_boundary_funding():
    fee_rate = 0.00055
    slippage_rate = 0.001
    entry_reference = 102.0
    stop_distance = 5.0
    expected_entry = entry_reference * (1 + slippage_rate)
    expected_stop_fill = (
        expected_entry - stop_distance
    ) * (1 - slippage_rate)
    risk_per_unit = (
        abs(expected_entry - expected_stop_fill)
        + expected_entry * fee_rate
        + expected_stop_fill * fee_rate
    )
    risk_fraction = 10.0 * risk_per_unit / 10_000.0

    closes = (D("100"), D("100"), D("100"), D("102"), D("102"), D("102"))
    candles = tuple(Candle(
        symbol="BTCUSDT",
        interval="5m",
        open_time_ms=index * INTERVAL,
        open=close,
        high=D("113") if index == 5 else close + D("1"),
        low=close - D("1"),
        close=close,
        base_volume=D("100"),
        quote_volume=D("10000"),
    ) for index, close in enumerate(closes))
    decisions = generate_ema_atr_decisions(
        candles,
        interval_ms=INTERVAL,
        fast_ema=2,
        slow_ema=3,
        atr_period=2,
        stop_atr_multiple=D("2"),
    )
    assert len(decisions) == 1
    decision = decisions[0]
    assert decision.decision == "LONG"
    assert decision.source_candle_open_ms == 3 * INTERVAL
    assert decision.stop_distance == D("5")

    funding_timestamp = 5 * INTERVAL
    legacy = run_backtest(
        tuple(Bar(
            timestamp_ms=row.open_time_ms,
            symbol=row.symbol,
            open=float(row.open),
            high=float(row.high),
            low=float(row.low),
            close=float(row.close),
        ) for row in candles),
        BacktestConfig(
            initial_equity=10_000.0,
            risk_per_trade=risk_fraction,
            max_leverage=3.0,
            fee_rate=fee_rate,
            slippage_rate=slippage_rate,
            fast_ema=2,
            slow_ema=3,
            atr_period=2,
            stop_atr_multiple=2.0,
            reward_risk=2.0,
            funding_events=(
                FundingEvent(funding_timestamp, 0.001, 102.0),
            ),
        ),
    )
    assert len(legacy.trades) == 1
    legacy_trade = legacy.trades[0]
    assert legacy_trade.quantity == pytest.approx(10.0, abs=1e-10)
    assert legacy_trade.entry_time_ms == 4 * INTERVAL
    assert legacy_trade.exit_time_ms == funding_timestamp
    assert legacy_trade.funding == pytest.approx(1.02, abs=1e-10)

    fine_tick_instrument = replace(instrument(), tick_size=D("0.000001"))
    lifecycle = run_unified_lifecycle_simulation(
        intent=decision.to_entry_intent(
            interval_ms=INTERVAL,
            quantity=D(str(legacy_trade.quantity)),
        ),
        market_bars=(
            market_bar(
                4 * INTERVAL,
                last_open="102", last_high="103", last_low="101",
                last_close="102", volume="100",
                mark_open="102", mark_high="103", mark_low="101",
                mark_close="102",
            ),
            market_bar(
                5 * INTERVAL,
                last_open="102", last_high="113", last_low="101",
                last_close="102", volume="100",
                mark_open="102", mark_high="113", mark_low="101",
                mark_close="102",
            ),
        ),
        interval_ms=INTERVAL,
        ledger_config=LedgerConfig(
            initial_balance=D("10000"),
            leverage=D("1.5"),
            taker_fee_rate=D(str(fee_rate)),
            instrument=fine_tick_instrument,
            risk_tiers=tiers(),
        ),
        partial_fill=PartialFillConfig(
            entry_participation_rate=D("1"),
            stop_exit_participation_rate=D("1"),
            policy="carry",
            max_candles=2,
            fixed_spread_bps=D("10"),
            impact_bps_at_full_participation=D("0"),
            fee_rate=D(str(fee_rate)),
        ),
        protective=ProtectiveExitConfig(allow_empty=True),
        liquidation=LiquidationExecutionConfig(
            ioc_participation_rate=D("1"),
            fixed_spread_bps=D("0"),
            impact_bps_at_full_participation=D("0"),
        ),
        take_profit_r_multiple=D("2"),
        funding_events=(
            FundingSettlementEvent(
                "legacy-parity-funding",
                funding_timestamp,
                D("0.001"),
                D("102"),
            ),
        ),
    )

    tolerance = D("0.00000001")
    assert lifecycle.status == "closed"
    assert lifecycle.entry_fills[0].timestamp_ms == legacy_trade.entry_time_ms
    assert abs(
        lifecycle.entry_fills[0].execution_price
        - D(str(legacy_trade.entry_price))
    ) <= tolerance
    assert lifecycle.protective_fills[0].timestamp_ms == legacy_trade.exit_time_ms
    assert abs(
        lifecycle.protective_fills[0].reference_open
        - D(str(legacy_trade.exit_price)) / (D("1") - D(str(slippage_rate)))
    ) <= tolerance
    assert abs(
        lifecycle.protective_fills[0].execution_price
        - D(str(legacy_trade.exit_price))
    ) <= tolerance
    assert abs(
        lifecycle.ledger.final.realized_pnl - D(str(legacy_trade.gross_pnl))
    ) <= tolerance
    assert abs(
        lifecycle.ledger.final.fees_paid - D(str(legacy_trade.fees))
    ) <= tolerance
    assert abs(
        lifecycle.ledger.final.funding_cashflow + D(str(legacy_trade.funding))
    ) <= tolerance
    assert abs(
        lifecycle.ledger.final.balance
        - (D("10000") + D(str(legacy_trade.net_pnl)))
    ) <= tolerance
    assert lifecycle.final_position_quantity == D("0")
