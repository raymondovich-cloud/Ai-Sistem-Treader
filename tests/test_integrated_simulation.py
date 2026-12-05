from decimal import Decimal

import pytest

from src.backtesting.bybit_market_data import InstrumentMetadata, MarkPriceBar, RiskLimitTier
from src.backtesting.integrated_simulation import (
    EntryIntent,
    IntegratedSimulationConfig,
    run_integrated_entry_simulation,
)
from src.backtesting.ledger import FundingSettlementEvent, LedgerConfig
from src.backtesting.partial_fills import (
    ExecutionMarketBar,
    LastPriceExecutionBar,
    PartialFillConfig,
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


def config(*, policy="carry", max_candles=2, entry_rate="0.1", fee="0.001"):
    return IntegratedSimulationConfig(
        interval_ms=INTERVAL,
        partial_fill=PartialFillConfig(
            entry_participation_rate=D(entry_rate),
            stop_exit_participation_rate=D("0.5"),
            policy=policy,
            max_candles=max_candles,
            fixed_spread_bps=D("0"),
            impact_bps_at_full_participation=D("0"),
            fee_rate=D(fee),
        ),
        ledger=LedgerConfig(
            initial_balance=D("10000"), leverage=D("10"),
            taker_fee_rate=D(fee), instrument=instrument(), risk_tiers=tiers(),
        ),
    )


def market_bar(timestamp, *, last_open="50000", volume="1",
               mark_open="50000", mark_high="50100",
               mark_low="49900", mark_close="50000"):
    last = LastPriceExecutionBar(
        timestamp, "BTCUSDT", D(last_open), D(last_open), D(last_open),
        D(last_open), D(volume), D(last_open) * D(volume),
    )
    mark = MarkPriceBar(
        timestamp, D(mark_open), D(mark_high), D(mark_low), D(mark_close)
    )
    return ExecutionMarketBar(last_price=last, mark_price=mark)


def intent(side="LONG", quantity="0.010"):
    return EntryIntent(0, side, D(quantity))


def test_integrates_next_candle_fill_margin_liquidation_estimate_and_ledger():
    result = run_integrated_entry_simulation(
        intent=intent(),
        market_bars=(market_bar(INTERVAL),),
        config=config(),
    )
    assert result.status == "filled"
    assert result.filled_quantity == D("0.010")
    assert result.remaining_quantity == D("0")
    assert result.fills[0].timestamp_ms == INTERVAL
    assert result.ledger.final.signed_position_quantity == D("0.010")
    assert result.ledger.final.initial_margin > 0
    assert result.ledger.final.maintenance_margin > 0
    assert result.liquidation_price is not None
    assert result.liquidation_price.liquidation_price > 0
    assert result.liquidation_touch is None
    assert result.ledger.final.equity == (
        result.ledger.final.balance + result.ledger.final.unrealized_pnl
    )


@pytest.mark.parametrize(
    ("side", "mark_high", "mark_low"),
    [("LONG", "50100", "44000"), ("SHORT", "56000", "49900")],
)
def test_intrabar_mark_price_trigger_halts_contour_without_fabricating_liquidation_fill(
    side, mark_high, mark_low
):
    bars = (
        market_bar(INTERVAL),
        market_bar(
            2 * INTERVAL, mark_open="50000", mark_high=mark_high,
            mark_low=mark_low, mark_close="50000",
        ),
    )
    result = run_integrated_entry_simulation(
        intent=intent(side=side),
        market_bars=bars,
        config=config(),
    )
    assert result.status == "liquidation_triggered"
    assert result.liquidation_touch is not None
    assert result.ledger.final.signed_position_quantity != 0
    assert not any(fill.order_side == ("SELL" if side == "LONG" else "BUY")
                   for fill in result.fills)
    assert result.ledger.final.equity == (
        result.ledger.final.balance + result.ledger.final.unrealized_pnl
    )


def test_carry_policy_integrates_partial_fills_across_candles():
    result = run_integrated_entry_simulation(
        intent=intent(quantity="0.150"),
        market_bars=(
            market_bar(INTERVAL, volume="1"),
            market_bar(2 * INTERVAL, last_open="50100", volume="1",
                       mark_open="50100", mark_high="50200",
                       mark_low="50000", mark_close="50100"),
        ),
        config=config(max_candles=2),
    )
    assert result.status == "filled"
    assert [fill.quantity for fill in result.fills] == [D("0.100"), D("0.050")]
    assert result.ledger.final.signed_position_quantity == D("0.150")
    assert result.ledger.final.fees_paid == sum(fill.fee for fill in result.fills)


def test_cancel_policy_records_actual_partial_fill_and_unfilled_remainder():
    result = run_integrated_entry_simulation(
        intent=intent(quantity="0.150"),
        market_bars=(
            market_bar(INTERVAL, volume="1"),
            market_bar(2 * INTERVAL, volume="1"),
        ),
        config=config(policy="cancel"),
    )
    assert result.status == "partially_filled"
    assert result.filled_quantity == D("0.100")
    assert result.remaining_quantity == D("0.050")
    assert result.ledger.final.signed_position_quantity == D("0.100")


def test_explicit_funding_event_is_posted_to_integrated_ledger():
    event = FundingSettlementEvent(
        "funding-1", INTERVAL + 120_000, D("0.001"), D("50100")
    )
    result = run_integrated_entry_simulation(
        intent=intent(),
        market_bars=(market_bar(INTERVAL, mark_high="50300", mark_close="50200"),),
        config=config(),
        funding_events=(event,),
    )
    assert result.funding_event_ids == ("funding-1",)
    assert result.ledger.final.funding_cashflow == D("-0.501")
    assert result.ledger.final.equity == (
        result.ledger.final.balance + result.ledger.final.unrealized_pnl
    )


def test_fails_closed_when_funding_and_liquidation_share_one_candle():
    event = FundingSettlementEvent(
        "funding-1", 2 * INTERVAL + 120_000, D("0.001"), D("50100")
    )
    with pytest.raises(ValueError, match="event order is ambiguous"):
        run_integrated_entry_simulation(
            intent=intent(),
            market_bars=(
                market_bar(INTERVAL),
                market_bar(2 * INTERVAL, mark_low="44000"),
            ),
            config=config(),
            funding_events=(event,),
        )


def test_rejects_missing_next_candle_and_gapped_paired_series():
    with pytest.raises(ValueError, match="continuous from the next candle"):
        run_integrated_entry_simulation(
            intent=intent(),
            market_bars=(market_bar(2 * INTERVAL),),
            config=config(),
        )
    with pytest.raises(ValueError, match="continuous from the next candle"):
        run_integrated_entry_simulation(
            intent=intent(),
            market_bars=(
                market_bar(INTERVAL),
                market_bar(3 * INTERVAL),
            ),
            config=config(),
        )


def test_rejects_funding_outside_supplied_market_range():
    event = FundingSettlementEvent("old-funding", 1, D("0.001"), D("50000"))
    with pytest.raises(ValueError, match="outside the supplied market range"):
        run_integrated_entry_simulation(
            intent=intent(),
            market_bars=(market_bar(INTERVAL),),
            config=config(),
            funding_events=(event,),
        )


def test_rejects_non_decimal_entry_quantity():
    with pytest.raises(ValueError, match="Decimal"):
        EntryIntent(0, "LONG", 0.01)


def test_intrabar_adverse_mark_extreme_selects_its_own_risk_tier():
    result = run_integrated_entry_simulation(
        intent=intent(quantity="6.100"),
        market_bars=(
            market_bar(
                INTERVAL, volume="100", mark_open="50000",
                mark_high="51000", mark_low="49000", mark_close="50000",
            ),
        ),
        config=config(entry_rate="1", max_candles=1),
    )
    assert result.status == "filled"
    # The open/close notional is 305,000 USDT (tier 2); the LONG adverse
    # low is 298,900 USDT (tier 1). The LP resolver sees the adverse tier.
    assert result.ledger.final.risk_tier_id == 2
    assert result.liquidation_price is not None
    assert result.liquidation_price.current_risk_tier_id == 1
