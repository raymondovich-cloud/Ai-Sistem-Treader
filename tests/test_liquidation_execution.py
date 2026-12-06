from decimal import Decimal

import pytest

from src.backtesting.bybit_market_data import InstrumentMetadata, MarkPriceBar, RiskLimitTier
from src.backtesting.ledger import (
    FillEvent, LedgerConfig, LiquidationSettlementEvent, MarkPriceEvent,
    FundingSettlementEvent, replay_ledger,
)
from src.backtesting.partial_fills import ExecutionMarketBar, LastPriceExecutionBar
from src.backtesting.liquidation_execution import (
    LiquidationExecutionConfig,
    calculate_adjusted_isolated_liquidation_price,
    simulate_liquidation_execution,
)

D = Decimal


@pytest.fixture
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


@pytest.fixture
def tiers():
    return (
        RiskLimitTier(1, D("300000"), D("0.0033"), D("0.0066"), D("0"), D("150"), True),
        RiskLimitTier(2, D("2000000"), D("0.005"), D("0.01"), D("510"), D("100"), False),
        RiskLimitTier(3, D("2600000"), D("0.0056"), D("0.0111"), D("1710"), D("90"), False),
    )


@pytest.fixture
def config(instrument, tiers):
    return LedgerConfig(D("100000"), D("10"), D("0.001"), instrument, tiers)


def bar(volume="10", last_low="44900", last_high="45100", mark_low="44900", mark_high="45100"):
    ts = 2000
    return ExecutionMarketBar(
        LastPriceExecutionBar(ts, "BTCUSDT", D("45000"), D(last_high), D(last_low),
                              D("45000"), D(volume), None),
        MarkPriceBar(ts, D("45000"), D(mark_high), D(mark_low), D("45000")),
    )


def opened(side="BUY", qty="0.010", entry="50000"):
    return (
        MarkPriceEvent("entry-mark", 1000, entry),
        FillEvent("entry-fill", 1000, side, qty, entry, "0.50", "entry"),
    )


def cfg(rate="1", spread="0", impact="0"):
    return LiquidationExecutionConfig(D(rate), D(spread), D(impact))


def test_adjusted_liquidation_price_long_uses_allocated_margin(instrument, tiers):
    result = calculate_adjusted_isolated_liquidation_price(
        side="LONG",
        quantity=D("0.010"),
        entry_price=D("50000"),
        allocated_margin=D("50"),
        mark_price=D("45000"),
        tiers=tiers,
    )
    expected = (D("500") - D("50")) / (D("0.010") * (D("1") - D("0.0033")))
    assert result.liquidation_price == expected
    assert result.risk_tier_id == 1
    assert result.allocated_margin == D("50")


def test_adjusted_liquidation_price_short_uses_allocated_margin(instrument, tiers):
    result = calculate_adjusted_isolated_liquidation_price(
        side="SHORT",
        quantity=D("0.010"),
        entry_price=D("50000"),
        allocated_margin=D("50"),
        mark_price=D("55000"),
        tiers=tiers,
    )
    expected = (D("500") + D("50")) / (D("0.010") * (D("1") + D("0.0033")))
    assert result.liquidation_price == expected
    assert result.risk_tier_id == 1


def test_adjusted_liquidation_price_selects_tier_from_adverse_mark_value(instrument, tiers):
    result = calculate_adjusted_isolated_liquidation_price(
        side="LONG",
        quantity=D("9"),
        entry_price=D("50000"),
        allocated_margin=D("45000"),
        mark_price=D("45000"),
        tiers=tiers,
    )
    expected = (D("450000") - D("45000") - D("510")) / (
        D("9") * (D("1") - D("0.005"))
    )
    assert result.risk_tier_id == 2
    assert result.liquidation_price == expected


def test_adjusted_liquidation_price_reflects_funding_debit_to_allocated_margin(
    instrument, tiers
):
    funded_config = LedgerConfig(
        D("4"), D("10"), D("0.001"), instrument, tiers
    )
    ledger = replay_ledger(funded_config, (
        MarkPriceEvent("entry-mark", 1000, D("50000")),
        FillEvent("entry-fill", 1000, "BUY", D("0.010"), D("50000"), D("0.50"), "entry"),
        FundingSettlementEvent("funding", 2000, D("0.001"), D("50000")),
    ))
    assert ledger.final.isolated_position_margin == D("49.5")

    before = calculate_adjusted_isolated_liquidation_price(
        side="LONG", quantity=D("0.010"), entry_price=D("50000"),
        allocated_margin=D("50"), mark_price=D("45000"), tiers=tiers,
    )
    after = calculate_adjusted_isolated_liquidation_price(
        side="LONG", quantity=D("0.010"), entry_price=D("50000"),
        allocated_margin=ledger.final.isolated_position_margin,
        mark_price=D("45000"), tiers=tiers,
    )
    assert after.liquidation_price > before.liquidation_price


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("quantity", D("0"), "quantity must be positive"),
        ("allocated_margin", D("-1"), "allocated_margin cannot be negative"),
        ("mark_price", 45000.0, "mark_price must be a finite Decimal"),
    ],
)
def test_adjusted_liquidation_price_rejects_invalid_inputs(
    instrument, tiers, field, value, message
):
    values = {
        "side": "LONG",
        "quantity": D("0.010"),
        "entry_price": D("50000"),
        "allocated_margin": D("50"),
        "mark_price": D("45000"),
        "tiers": tiers,
    }
    values[field] = value
    with pytest.raises(ValueError, match=message):
        calculate_adjusted_isolated_liquidation_price(**values)


def test_ledger_rejects_liquidation_ioc_fill_after_same_timestamp_settlement(config):
    with pytest.raises(ValueError, match="fills cannot follow liquidation settlement"):
        replay_ledger(config, (
            MarkPriceEvent("entry-mark", 1000, D("50000")),
            FillEvent("entry", 1000, "BUY", D("0.010"), D("50000"), D("0.50"), "entry"),
            MarkPriceEvent("liquidation-mark", 2000, D("45000")),
            LiquidationSettlementEvent("settlement", 2000, D("45000")),
            FillEvent(
                "late-ioc", 2000, "SELL", D("0.001"), D("45000"),
                D("0.045"), "liquidation_ioc"
            ),
        ))


def test_ledger_allocates_and_releases_isolated_position_margin(config):
    result = replay_ledger(config, (
        MarkPriceEvent("m1", 1000, "50000"),
        FillEvent("open", 1000, "BUY", "0.010", "50000", "0.50", "entry"),
        MarkPriceEvent("m2", 2000, "51000"),
        FillEvent("partial", 2000, "SELL", "0.004", "51000", "0.204", "exit"),
    ))
    assert result.snapshots[1].isolated_position_margin == D("50")
    assert result.final.signed_position_quantity == D("0.006")
    assert result.final.isolated_position_margin == D("30")
    assert result.final.equity == result.final.balance + result.final.unrealized_pnl


def test_funding_uses_free_balance_then_reduces_position_margin(instrument, tiers):
    low = LedgerConfig(D("60"), D("10"), D("0.001"), instrument, tiers)
    result = replay_ledger(low, (
        MarkPriceEvent("m1", 1000, "50000"),
        FillEvent("open", 1000, "BUY", "0.010", "50000", "0.50", "entry"),
        FundingSettlementEvent("funding", 2000, "0.02", "50000"),
    ))
    assert result.final.funding_cashflow == D("-10.0000")
    assert result.final.balance == D("49.50")
    assert result.final.isolated_position_margin == D("49.05")


def test_funding_cannot_exceed_free_balance_and_isolated_margin(instrument, tiers):
    low = LedgerConfig(D("60"), D("10"), D("0.001"), instrument, tiers)
    with pytest.raises(ValueError, match="exceeds free balance"):
        replay_ledger(low, (
            MarkPriceEvent("m1", 1000, "50000"),
            FillEvent("open", 1000, "BUY", "0.010", "50000", "0.50", "entry"),
            FundingSettlementEvent("funding", 2000, "0.2", "50000"),
        ))


def test_liquidation_settlement_is_separate_zero_fee_bankruptcy_event(config):
    result = replay_ledger(config, (
        MarkPriceEvent("m1", 1000, "50000"),
        FillEvent("open", 1000, "BUY", "0.010", "50000", "0.50", "entry"),
        MarkPriceEvent("m2", 2000, "45000"),
        LiquidationSettlementEvent("takeover", 2000, "45000"),
    ))
    assert result.final.signed_position_quantity == D("0")
    assert result.final.liquidated_quantity == D("0.010")
    assert result.final.liquidation_bankruptcy_price == D("45000")
    assert result.final.fees_paid == D("0.50")
    assert result.final.isolated_position_margin == D("0")
    assert result.final.realized_pnl == D("-50")


def test_lowest_tier_skips_ioc_and_settles_at_bankruptcy_price(config):
    result = simulate_liquidation_execution(
        side="LONG", market_bar=bar(mark_low="44000"),
        ledger_config=config, prior_events=opened(),
        execution_config=cfg(),
    )
    assert result.status == "liquidated"
    assert result.ioc_requested_quantity == D("0")
    assert result.fills == ()
    assert result.bankruptcy_price == D("45000")
    assert result.ledger.final.liquidated_quantity == D("0.010")
    assert result.ledger.final.fees_paid == D("0.50")


def test_above_lowest_tier_submits_ioc_then_rechecks_and_takes_over(config):
    prior = opened(qty="9")
    result = simulate_liquidation_execution(
        side="LONG", market_bar=bar(mark_low="45000"),
        ledger_config=config, prior_events=prior, execution_config=cfg(),
    )
    assert result.ioc_requested_quantity == D("2.333")
    assert result.ioc_filled_quantity == D("2.333")
    assert result.fills[0].order_side == "SELL"
    assert result.status == "liquidated"
    assert result.ledger.final.signed_position_quantity == D("0")
    assert result.ledger.final.liquidation_bankruptcy_price == result.bankruptcy_price


def test_ioc_unfilled_remainder_is_cancelled_not_carried(config):
    result = simulate_liquidation_execution(
        side="LONG", market_bar=bar(volume="0.1", mark_low="45000"),
        ledger_config=config, prior_events=opened(qty="9"),
        execution_config=cfg(rate="0.1"),
    )
    assert result.ioc_requested_quantity == D("2.333")
    assert result.ioc_filled_quantity == D("0.010")
    assert result.ioc_cancelled_quantity == D("2.323")
    assert result.status == "liquidated"


def test_short_lowest_tier_uses_bankruptcy_price_rounded_down(config):
    result = simulate_liquidation_execution(
        side="SHORT",
        market_bar=ExecutionMarketBar(
            LastPriceExecutionBar(2000, "BTCUSDT", D("55000"), D("55100"), D("54900"), D("55000"), D("10"), None),
            MarkPriceBar(2000, D("55000"), D("56000"), D("54900"), D("55000")),
        ),
        ledger_config=config, prior_events=opened(side="SELL"),
        execution_config=cfg(),
    )
    assert result.status == "liquidated"
    assert result.fills == ()
    assert result.bankruptcy_price == D("55000")
    assert result.ledger.final.liquidated_quantity == D("0.010")


def test_non_triggered_mark_price_fails_closed(config):
    with pytest.raises(ValueError, match="has not reached"):
        simulate_liquidation_execution(
            side="LONG", market_bar=ExecutionMarketBar(
                LastPriceExecutionBar(2000, "BTCUSDT", D("50000"), D("50100"), D("49900"), D("50000"), D("10"), None),
                MarkPriceBar(2000, D("50000"), D("50100"), D("49000"), D("50000")),
            ),
            ledger_config=config, prior_events=opened(), execution_config=cfg(),
        )


def test_liquidation_settlement_before_funding_at_same_timestamp_is_rejected(config):
    with pytest.raises(ValueError, match="funding settlement must precede"):
        replay_ledger(config, (
            MarkPriceEvent("m1", 1000, "50000"),
            FillEvent("open", 1000, "BUY", "0.010", "50000", "0.50", "entry"),
            MarkPriceEvent("m2", 2000, "45000"),
            LiquidationSettlementEvent("takeover", 2000, "45000"),
            FundingSettlementEvent("funding", 2000, "0.001", "45000"),
        ))



def test_liquidation_ioc_supports_fixed_impact_per_execution(config):
    result = simulate_liquidation_execution(
        side="LONG",
        market_bar=bar(),
        ledger_config=config,
        prior_events=opened(qty="9"),
        execution_config=LiquidationExecutionConfig(
            ioc_participation_rate=D("1"),
            fixed_spread_bps=D("1"),
            impact_bps_at_full_participation=D("99"),
            fixed_impact_bps=D("1"),
        ),
    )
    assert result.fills
    assert result.fills[0].slippage_bps == D("2")
    assert result.fills[0].spread_bps == D("1")
    assert result.fills[0].impact_bps == D("1")
