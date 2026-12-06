from decimal import Decimal

import pytest

from src.backtesting.bybit_market_data import InstrumentMetadata, RiskLimitTier
from src.backtesting.ledger import (
    ExternalCashFlowEvent,
    FillEvent,
    FundingSettlementEvent,
    LedgerConfig,
    LiquidationSettlementEvent,
    fill_event_from_partial_fill,
    MarkPriceEvent,
    replay_ledger,
)

D = Decimal


@pytest.fixture
def instrument():
    return InstrumentMetadata(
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


@pytest.fixture
def tiers():
    return (
        RiskLimitTier(1, D("300000"), D("0.0033"), D("0.0066"), D("0"), D("150"), True),
        RiskLimitTier(2, D("2000000"), D("0.005"), D("0.01"), D("510"), D("100"), False),
        RiskLimitTier(3, D("2600000"), D("0.0056"), D("0.0111"), D("1710"), D("90"), False),
    )


@pytest.fixture
def config(instrument, tiers):
    return LedgerConfig(
        initial_balance=D("1000"),
        leverage=D("10"),
        taker_fee_rate=D("0.001"),
        instrument=instrument,
        risk_tiers=tiers,
    )


def test_long_round_trip_reconciles_balance_equity_fees_and_funding(config):
    result = replay_ledger(config, (
        MarkPriceEvent("mark-open", 1_000, "50000"),
        FillEvent("entry", 1_000, "BUY", "0.010", "50000", "0.50", "entry"),
        MarkPriceEvent("mark-up", 2_000, "51000"),
        FundingSettlementEvent("funding", 3_000, "0.001", "51000"),
        MarkPriceEvent("mark-exit", 4_000, "52000"),
        FillEvent("exit", 4_000, "SELL", "0.010", "52000", "0.52", "exit"),
    ))
    opened = result.snapshots[1]
    marked = result.snapshots[2]
    funded = result.snapshots[3]
    final = result.final

    assert opened.balance == D("999.50")
    assert opened.initial_margin == D("50.4500")
    assert opened.maintenance_margin == D("2.100000")
    assert marked.unrealized_pnl == D("10.000")
    assert marked.equity == D("1009.50")
    assert funded.funding_cashflow == D("-0.510000")
    assert final.signed_position_quantity == D("0")
    assert final.realized_pnl == D("20.000")
    assert final.fees_paid == D("1.02")
    assert final.funding_cashflow == D("-0.510000")
    assert final.balance == D("1018.470000")
    assert final.unrealized_pnl == D("0")
    assert final.equity == final.balance
    assert final.initial_margin == D("0")
    assert final.maintenance_margin == D("0")
    assert final.balance == (
        config.initial_balance + final.realized_pnl - final.fees_paid
        + final.funding_cashflow + final.external_cashflows
    )


def test_short_position_receives_positive_funding_and_realizes_profit(config):
    result = replay_ledger(config, (
        MarkPriceEvent("mark-open", 1_000, "50000"),
        FillEvent("short-entry", 1_000, "SELL", "0.010", "50000", "0.50", "entry"),
        FundingSettlementEvent("funding", 2_000, "0.001", "49000"),
        MarkPriceEvent("mark-close", 3_000, "48000"),
        FillEvent("short-close", 3_000, "BUY", "0.010", "48000", "0.48", "exit"),
    ))
    assert result.final.realized_pnl == D("20.000")
    assert result.final.funding_cashflow == D("0.490000")
    assert result.final.fees_paid == D("0.98")
    assert result.final.balance == D("1019.510000")


def test_negative_funding_rate_reverses_payment_direction(config):
    result = replay_ledger(config, (
        MarkPriceEvent("mark-open", 1_000, "50000"),
        FillEvent("entry", 1_000, "BUY", "0.010", "50000", "0.50", "entry"),
        FundingSettlementEvent("funding", 2_000, "-0.001", "50000"),
    ))
    assert result.final.funding_cashflow == D("0.500000")
    assert result.final.balance == D("1000.000000")


def test_partial_close_keeps_average_entry_and_realizes_only_closed_quantity(config):
    result = replay_ledger(config, (
        MarkPriceEvent("mark", 1_000, "50000"),
        FillEvent("entry", 1_000, "BUY", "0.010", "50000", "0.50", "entry"),
        MarkPriceEvent("mark-next", 2_000, "51000"),
        FillEvent("partial-exit", 2_000, "SELL", "0.004", "51000", "0.204", "exit"),
    ))
    final = result.final
    assert final.signed_position_quantity == D("0.006")
    assert final.average_entry_price == D("50000")
    assert final.realized_pnl == D("4.000")
    assert final.unrealized_pnl == D("6.000")
    assert final.balance == D("1003.296")
    assert final.equity == D("1009.296")


def test_fill_larger_than_position_closes_and_flips_one_way_position(config):
    result = replay_ledger(config, (
        MarkPriceEvent("mark-long", 1_000, "50000"),
        FillEvent("long-entry", 1_000, "BUY", "0.010", "50000", "0.50", "entry"),
        MarkPriceEvent("mark-flip", 2_000, "51000"),
        FillEvent("flip", 2_000, "SELL", "0.012", "51000", "0.612", "other"),
    ))
    final = result.final
    assert final.signed_position_quantity == D("-0.002")
    assert final.position_side == "SHORT"
    assert final.average_entry_price == D("51000")
    assert final.realized_pnl == D("10.000")
    assert final.unrealized_pnl == D("0")


def test_average_entry_is_quantity_weighted_when_adding_to_position(config):
    result = replay_ledger(config, (
        MarkPriceEvent("mark-a", 1_000, "50000"),
        FillEvent("buy-a", 1_000, "BUY", "0.010", "50000", "0.50", "entry"),
        MarkPriceEvent("mark-b", 2_000, "51000"),
        FillEvent("buy-b", 2_000, "BUY", "0.010", "51000", "0.51", "entry"),
    ))
    assert result.final.signed_position_quantity == D("0.020")
    assert result.final.average_entry_price == D("50500")
    assert result.final.unrealized_pnl == D("10.000")


def test_mark_price_update_recalculates_risk_tier_and_margin(config):
    result = replay_ledger(config, (
        MarkPriceEvent("mark-small", 1_000, "50000"),
        FillEvent("entry", 1_000, "BUY", "6.100", "50000", "305", "entry"),
        MarkPriceEvent("mark-tier-2", 2_000, "50000"),
    ))
    assert result.snapshots[1].initial_margin > D("0")
    assert result.final.initial_margin > D("0")
    assert result.final.maintenance_margin > D("0")


def test_mark_price_transition_reselects_risk_tier(config):
    result = replay_ledger(config, (
        MarkPriceEvent("mark-entry", 1_000, "50000"),
        FillEvent("entry", 1_000, "BUY", "6.100", "50000", "305", "entry"),
        MarkPriceEvent("mark-tier-three", 2_000, "400000"),
    ))
    assert result.snapshots[1].risk_tier_id == 2
    assert result.final.risk_tier_id == 3
    assert result.final.maintenance_margin > result.snapshots[1].maintenance_margin


def test_stage_six_fill_adapter_preserves_actual_execution_and_fee(config):
    from src.backtesting.partial_fills import Fill

    fill = Fill(
        timestamp_ms=1_000,
        order_side="BUY",
        quantity=D("0.010"),
        reference_open=D("50000"),
        execution_price=D("50015"),
        participation_rate=D("0.1"),
        slippage_bps=D("3"),
        fee=D("0.50015"),
    )
    event = fill_event_from_partial_fill(fill, event_id="fill-from-stage-six", reason="entry")
    assert event.timestamp_ms == fill.timestamp_ms
    assert event.side == fill.order_side
    assert event.quantity == fill.quantity
    assert event.price == fill.execution_price
    assert event.fee == fill.fee

    result = replay_ledger(config, (
        MarkPriceEvent("mark-for-fill", 1_000, "50000"),
        event,
    ))
    assert result.final.signed_position_quantity == fill.quantity
    assert result.final.fees_paid == fill.fee
    assert result.final.average_entry_price == fill.execution_price


def test_liquidation_fee_is_recorded_only_as_explicit_external_cashflow(config):
    result = replay_ledger(config, (
        MarkPriceEvent("mark", 1_000, "50000"),
        FillEvent("entry", 1_000, "BUY", "0.010", "50000", "0.50", "entry"),
        ExternalCashFlowEvent("liq-fee", 2_000, "-2.50", "liquidation_fee"),
    ))
    assert result.final.external_cashflows == D("-2.50")
    assert result.final.balance == D("997.00")
    assert result.final.signed_position_quantity == D("0.010")


def test_deposit_and_withdrawal_are_explicit_balance_events(config):
    result = replay_ledger(config, (
        ExternalCashFlowEvent("deposit", 1_000, "100", "deposit"),
        ExternalCashFlowEvent("withdraw", 2_000, "-25", "withdrawal"),
    ))
    assert result.final.balance == D("1075")
    assert result.final.external_cashflows == D("75")


def test_funding_without_open_position_has_no_cash_effect(config):
    result = replay_ledger(config, (
        FundingSettlementEvent("funding-flat", 1_000, "0.001", "50000"),
    ))
    assert result.final.funding_cashflow == D("0")
    assert result.final.balance == D("1000")


def test_mark_price_is_required_at_exact_fill_timestamp(config):
    with pytest.raises(ValueError, match="same timestamp"):
        replay_ledger(config, (
            MarkPriceEvent("mark", 1_000, "50000"),
            MarkPriceEvent("later-mark", 2_000, "50100"),
            FillEvent("fill", 3_000, "BUY", "0.010", "50000", "0.50"),
        ))


@pytest.mark.parametrize(
    ("quantity", "price", "fee", "message"),
    [
        ("0", "50000", "0", "positive"),
        ("0.0105", "50000", "0", "qtyStep"),
        ("0.010", "50000.05", "0", "tickSize"),
        ("0.010", "50000", "-1", "negative"),
        ("0.001", "1000", "0", "minNotionalValue"),
        ("151.000", "50000", "0", "maxMktOrderQty"),
    ],
)
def test_invalid_fill_is_rejected(config, quantity, price, fee, message):
    with pytest.raises(ValueError, match=message):
        replay_ledger(config, (
            MarkPriceEvent("mark", 1_000, "50000"),
            FillEvent("fill", 1_000, "BUY", quantity, price, fee),
        ))


def test_rejects_duplicate_event_ids_and_out_of_order_timestamps(config):
    with pytest.raises(ValueError, match="unique"):
        replay_ledger(config, (
            MarkPriceEvent("same", 1_000, "50000"),
            MarkPriceEvent("same", 2_000, "50100"),
        ))
    with pytest.raises(ValueError, match="ordered"):
        replay_ledger(config, (
            MarkPriceEvent("later", 2_000, "50000"),
            MarkPriceEvent("earlier", 1_000, "50100"),
        ))


def test_funding_at_shared_boundary_precedes_new_entry_fill(config):
    result = replay_ledger(config, (
        MarkPriceEvent("mark-entry", 1_000, "50000"),
        FillEvent("entry", 1_000, "BUY", "0.010", "50000", "0.50", "entry"),
        MarkPriceEvent("mark-boundary", 2_000, "50000"),
        FundingSettlementEvent("funding", 2_000, "0.001", "50000"),
        FillEvent("add-entry", 2_000, "BUY", "0.010", "50000", "0.50", "entry"),
    ))
    assert result.final.signed_position_quantity == Decimal("0.020")
    assert result.final.funding_cashflow == Decimal("-0.500000")
    assert result.final.fees_paid == Decimal("1.00")


def test_rejects_fill_before_funding_at_shared_boundary(config):
    with pytest.raises(ValueError, match="funding settlement must precede"):
        replay_ledger(config, (
            MarkPriceEvent("mark-entry", 1_000, "50000"),
            FillEvent("entry", 1_000, "BUY", "0.010", "50000", "0.50", "entry"),
            MarkPriceEvent("mark-boundary", 2_000, "50000"),
            FillEvent("add-entry", 2_000, "BUY", "0.010", "50000", "0.50", "entry"),
            FundingSettlementEvent("funding", 2_000, "0.001", "50000"),
        ))


def test_funding_at_shared_boundary_precedes_liquidation_settlement(config):
    result = replay_ledger(config, (
        MarkPriceEvent("mark-entry", 1_000, "50000"),
        FillEvent("entry", 1_000, "BUY", "0.010", "50000", "0.50", "entry"),
        MarkPriceEvent("mark-boundary", 2_000, "45000"),
        FundingSettlementEvent("funding", 2_000, "0.001", "45000"),
        LiquidationSettlementEvent("takeover", 2_000, "45000"),
    ))
    assert result.final.signed_position_quantity == D("0")
    assert result.final.funding_cashflow == D("-0.450000")
    assert result.final.liquidated_quantity == D("0.010")


def test_external_cashflow_signs_are_validated(config):
    with pytest.raises(ValueError, match="non-negative"):
        replay_ledger(config, (
            ExternalCashFlowEvent("deposit", 1_000, "-10", "deposit"),
        ))
    with pytest.raises(ValueError, match="non-positive"):
        replay_ledger(config, (
            ExternalCashFlowEvent("fee", 1_000, "10", "liquidation_fee"),
        ))


def test_equity_always_reconciles_to_balance_plus_unrealized(config):
    result = replay_ledger(config, (
        MarkPriceEvent("mark-a", 1_000, "50000"),
        FillEvent("entry", 1_000, "BUY", "0.010", "50000", "0.50", "entry"),
        MarkPriceEvent("mark-b", 2_000, "51000"),
        FundingSettlementEvent("funding", 3_000, "0.0005", "50500"),
        MarkPriceEvent("mark-c", 4_000, "49500"),
    ))
    for snapshot in result.snapshots:
        assert snapshot.balance == (
            config.initial_balance + snapshot.realized_pnl - snapshot.fees_paid
            + snapshot.funding_cashflow + snapshot.external_cashflows
        )
        assert snapshot.equity == snapshot.balance + snapshot.unrealized_pnl
        assert snapshot.available_balance == snapshot.balance - snapshot.initial_margin


def test_flat_ledger_has_initial_balance_and_zero_position(config):
    result = replay_ledger(config, ())
    assert result.final.balance == D("1000")
    assert result.final.equity == D("1000")
    assert result.final.signed_position_quantity == D("0")
    assert result.final.initial_margin == D("0")



def test_incremental_session_matches_batch_replay_exactly(config):
    from src.backtesting.ledger import LedgerReplaySession

    events = (
        MarkPriceEvent("mark-open", 1_000, "50000"),
        FillEvent("entry", 1_000, "BUY", "0.010", "50000", "0.50", "entry"),
        MarkPriceEvent("mark-boundary", 2_000, "51000"),
        FundingSettlementEvent("funding", 2_000, "0.001", "51000"),
        FillEvent("add-entry", 2_000, "BUY", "0.010", "51000", "0.51", "entry"),
        ExternalCashFlowEvent("deposit", 3_000, "10", "deposit"),
        MarkPriceEvent("mark-close", 4_000, "52000"),
        FillEvent("close", 4_000, "SELL", "0.020", "52000", "1.04", "exit"),
    )
    session = LedgerReplaySession(config)
    for index, event in enumerate(events, start=1):
        session.append(event)
        assert session.result() == replay_ledger(config, events[:index])
    assert session.result() == replay_ledger(config, events)


@pytest.mark.parametrize(
    ("events", "message"),
    [
        (
            (MarkPriceEvent("mark", 1_000, "50000"), FillEvent("entry", 1_000, "BUY", "0.010", "50000", "0.50", "entry"), FundingSettlementEvent("late-funding", 1_000, "0.001", "50000")),
            "funding settlement must precede",
        ),
        (
            (MarkPriceEvent("mark", 1_000, "50000"), FillEvent("exit", 1_000, "SELL", "0.010", "50000", "0.50", "exit"), LiquidationSettlementEvent("takeover", 1_000, "50000")),
            "only candle-open entry fills",
        ),
        (
            (MarkPriceEvent("mark", 1_000, "50000"), FillEvent("entry", 1_000, "BUY", "0.010", "50000", "0.50", "entry"), LiquidationSettlementEvent("takeover", 1_000, "50000"), FillEvent("late", 1_000, "SELL", "0.010", "50000", "0.50", "liquidation_ioc")),
            "fills cannot follow liquidation settlement",
        ),
    ],
)
def test_incremental_session_enforces_same_timestamp_order(config, events, message):
    from src.backtesting.ledger import LedgerReplaySession
    session = LedgerReplaySession(config)
    with pytest.raises(ValueError, match=message):
        for event in events:
            session.append(event)


def test_incremental_session_rejects_duplicate_ids_and_timestamp_regression(config):
    from src.backtesting.ledger import LedgerReplaySession
    session = LedgerReplaySession(config)
    session.append(MarkPriceEvent("mark", 1_000, "50000"))
    with pytest.raises(ValueError, match="unique"):
        session.append(MarkPriceEvent("mark", 2_000, "50100"))
    with pytest.raises(ValueError, match="ordered"):
        session.append(MarkPriceEvent("older", 999, "50100"))
