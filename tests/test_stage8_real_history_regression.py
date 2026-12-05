from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from src.backtesting.bybit_market_data import InstrumentMetadata, MarkPriceBar, RiskLimitTier
from src.backtesting.integrated_simulation import (
    EntryIntent,
    IntegratedSimulationConfig,
    run_integrated_entry_simulation,
)
from src.backtesting.ledger import (
    FundingSettlementEvent,
    LedgerConfig,
    MarkPriceEvent,
    fill_event_from_partial_fill,
)
from src.backtesting.liquidation_execution import (
    LiquidationExecutionConfig,
    simulate_liquidation_execution,
)
from src.backtesting.lifecycle_simulation import run_unified_lifecycle_simulation
from src.backtesting.partial_fills import (
    ExecutionMarketBar,
    LastPriceExecutionBar,
    PartialFillConfig,
)
from src.backtesting.protective_exits import (
    ProtectiveExitConfig,
    run_protective_exit_simulation,
)

D = Decimal
INTERVAL_MS = 15 * 60 * 1000
FIXTURE_PATH = Path(__file__).parent / "fixtures" / "bybit" / "btcusdt-real-15m-regression.json"
FIXTURE = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def _instrument() -> InstrumentMetadata:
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


def _tiers() -> tuple[RiskLimitTier, ...]:
    return (
        RiskLimitTier(
            1, D("300000"), D("0.0033"), D("0.0066"), D("0"), D("150"), True
        ),
        RiskLimitTier(
            2, D("2000000"), D("0.005"), D("0.01"), D("510"), D("100"), False
        ),
    )


def _ledger_config(leverage: str = "10") -> LedgerConfig:
    return LedgerConfig(
        initial_balance=D("10000"),
        leverage=D(leverage),
        taker_fee_rate=D("0.001"),
        instrument=_instrument(),
        risk_tiers=_tiers(),
    )


def _partial_fill_config() -> PartialFillConfig:
    return PartialFillConfig(
        entry_participation_rate=D("1"),
        stop_exit_participation_rate=D("0.000001"),
        policy="carry",
        max_candles=3,
        fixed_spread_bps=D("0"),
        impact_bps_at_full_participation=D("0"),
        fee_rate=D("0.001"),
    )


def _market_bars() -> tuple[ExecutionMarketBar, ...]:
    result = []
    for row in FIXTURE["candles"]:
        timestamp, *values = row
        last = LastPriceExecutionBar(
            timestamp,
            "BTCUSDT",
            *(D(value) for value in values[:6]),
        )
        mark = MarkPriceBar(
            timestamp,
            *(D(value) for value in values[6:10]),
        )
        result.append(ExecutionMarketBar(last, mark))
    return tuple(result)


def _entry_events(entry_result, bars, *, include_final_close: bool):
    events = []
    fills_by_timestamp = {}
    for fill in entry_result.fills:
        fills_by_timestamp.setdefault(fill.timestamp_ms, []).append(fill)

    for index, row in enumerate(bars):
        timestamp = row.last_price.timestamp_ms
        events.append(MarkPriceEvent(
            f"real-entry-mark-open-{timestamp}", timestamp, row.mark_price.open
        ))
        for fill_index, fill in enumerate(fills_by_timestamp.get(timestamp, ()), start=1):
            events.append(fill_event_from_partial_fill(
                fill,
                event_id=f"real-entry-fill-{timestamp}-{fill_index}",
                reason="entry",
            ))
        if include_final_close or index < len(bars) - 1:
            events.append(MarkPriceEvent(
                f"real-entry-mark-close-{timestamp + INTERVAL_MS}",
                timestamp + INTERVAL_MS,
                row.mark_price.close,
            ))
    return tuple(events)


def _entry_config(ledger: LedgerConfig) -> IntegratedSimulationConfig:
    return IntegratedSimulationConfig(
        interval_ms=INTERVAL_MS,
        partial_fill=_partial_fill_config(),
        ledger=ledger,
    )


def test_real_history_fixture_is_paired_continuous_and_provenanced():
    bars = _market_bars()
    provenance = FIXTURE["provenance"]

    assert provenance["exchange"] == "Bybit"
    assert provenance["api_version"] == "V5"
    assert provenance["category"] == "linear"
    assert provenance["symbol"] == "BTCUSDT"
    assert provenance["source_bundle_sha256"] == (
        "29af0c546cf34c8cecfc0443977e2c478fee398702a7d1b9ddcb0b1199efa0af"
    )
    assert len(bars) == 61
    assert all(
        right.last_price.timestamp_ms - left.last_price.timestamp_ms == INTERVAL_MS
        for left, right in zip(bars, bars[1:])
    )
    assert all(
        row.last_price.timestamp_ms == row.mark_price.timestamp_ms
        for row in bars
    )

    crash = bars[2]
    assert crash.last_price.low == D("41706.3")
    assert crash.mark_price.low == D("41815.9")
    assert crash.last_price.low != crash.mark_price.low


def test_real_history_short_entry_funding_and_partial_take_profit_reconcile():
    bars = _market_bars()
    ledger_config = _ledger_config("10")
    entry = run_integrated_entry_simulation(
        intent=EntryIntent(
            bars[0].last_price.timestamp_ms - INTERVAL_MS, "SHORT", D("0.010")
        ),
        market_bars=(bars[0],),
        config=_entry_config(ledger_config),
    )

    assert entry.status == "filled"
    assert entry.filled_quantity == D("0.010")
    assert entry.fills[0].order_side == "SELL"
    assert entry.fills[0].execution_price == D("48125.5")

    prior_events = _entry_events(entry, bars[:1], include_final_close=True)
    bars_by_timestamp = {row.last_price.timestamp_ms: row for row in bars}
    funding_events = tuple(
        FundingSettlementEvent(
            f"real-funding-{timestamp}",
            timestamp,
            D(rate),
            bars_by_timestamp[timestamp].mark_price.open,
        )
        for timestamp, rate in FIXTURE["funding_events"]
    )

    result = run_protective_exit_simulation(
        side="SHORT",
        open_position_quantity=D("0.010"),
        market_bars=bars[1:],
        protective=ProtectiveExitConfig(
            take_profit_price=D("41000"),
            take_profit_source="mark_price",
        ),
        partial_fill=_partial_fill_config(),
        instrument=_instrument(),
        ledger_config=ledger_config,
        prior_events=prior_events,
        funding_events=funding_events,
        interval_ms=INTERVAL_MS,
    )

    assert result.status == "filled"
    assert result.reason == "take_profit"
    assert [fill.timestamp_ms for fill in result.fills] == [
        1796475600000, 1796476500000
    ]
    assert [fill.quantity for fill in result.fills] == [D("0.006"), D("0.004")]
    assert result.remaining_quantity == D("0")
    assert result.funding_event_ids == (
        "real-funding-1796428800000",
        "real-funding-1796457600000",
    )

    expected_funding = (
        D("0.010") * D("45468.6") * D("0.0000364")
        + D("0.010") * D("44829.4") * D("-0.00002943")
    )
    assert result.ledger.final.funding_cashflow == expected_funding
    assert result.ledger.final.signed_position_quantity == D("0")
    assert result.ledger.final.liquidated_quantity == D("0")
    assert result.ledger.final.balance == (
        ledger_config.initial_balance
        + result.ledger.final.realized_pnl
        - result.ledger.final.fees_paid
        + result.ledger.final.funding_cashflow
        + result.ledger.final.external_cashflows
    )
    assert result.ledger.final.equity == (
        result.ledger.final.balance + result.ledger.final.unrealized_pnl
    )
    assert len(result.ledger.event_ids) == len(set(result.ledger.event_ids))


def test_real_history_long_mark_price_liquidation_reaches_bankruptcy_settlement():
    bars = _market_bars()
    ledger_config = _ledger_config("12")
    entry = run_integrated_entry_simulation(
        intent=EntryIntent(
            bars[0].last_price.timestamp_ms - INTERVAL_MS, "LONG", D("0.010")
        ),
        market_bars=bars[:3],
        config=_entry_config(ledger_config),
    )

    assert entry.status == "liquidation_triggered"
    assert entry.liquidation_touch is not None
    assert entry.liquidation_touch.timestamp_ms == bars[2].mark_price.timestamp_ms
    assert entry.liquidation_price is not None
    assert entry.liquidation_price.liquidation_price > bars[2].mark_price.low
    assert entry.ledger.final.signed_position_quantity == D("0.010")
    assert len(entry.fills) == 1
    assert entry.fills[0].order_side == "BUY"

    prior_events = _entry_events(entry, bars[:3], include_final_close=False)
    liquidation = simulate_liquidation_execution(
        side="LONG",
        market_bar=bars[2],
        ledger_config=ledger_config,
        prior_events=prior_events,
        execution_config=LiquidationExecutionConfig(
            ioc_participation_rate=D("1"),
            fixed_spread_bps=D("0"),
            impact_bps_at_full_participation=D("0"),
        ),
    )

    assert liquidation.status == "liquidated"
    assert liquidation.ioc_requested_quantity == D("0")
    assert liquidation.fills == ()
    assert liquidation.bankruptcy_price is not None
    assert liquidation.ledger.final.signed_position_quantity == D("0")
    assert liquidation.ledger.final.liquidated_quantity == D("0.010")
    assert liquidation.ledger.final.liquidation_bankruptcy_price == (
        liquidation.bankruptcy_price
    )
    assert liquidation.ledger.final.isolated_position_margin == D("0")
    assert liquidation.ledger.final.fees_paid == entry.fills[0].fee
    assert liquidation.ledger.final.equity == (
        liquidation.ledger.final.balance + liquidation.ledger.final.unrealized_pnl
    )


def test_real_history_short_full_lifecycle_uses_single_runner():
    bars = _market_bars()
    ledger_config = _ledger_config("10")
    bars_by_timestamp = {row.last_price.timestamp_ms: row for row in bars}
    funding_events = tuple(
        FundingSettlementEvent(
            f"unified-real-funding-{timestamp}",
            timestamp,
            D(rate),
            bars_by_timestamp[timestamp].mark_price.open,
        )
        for timestamp, rate in FIXTURE["funding_events"]
    )

    result = run_unified_lifecycle_simulation(
        intent=EntryIntent(
            bars[0].last_price.timestamp_ms - INTERVAL_MS, "SHORT", D("0.010")
        ),
        market_bars=bars,
        interval_ms=INTERVAL_MS,
        ledger_config=ledger_config,
        partial_fill=_partial_fill_config(),
        protective=ProtectiveExitConfig(
            take_profit_price=D("41000"), take_profit_source="mark_price"
        ),
        liquidation=LiquidationExecutionConfig(
            ioc_participation_rate=D("1"),
            fixed_spread_bps=D("0"),
            impact_bps_at_full_participation=D("0"),
        ),
        funding_events=funding_events,
    )

    assert result.status == "closed"
    assert result.entry_fills[0].execution_price == D("48125.5")
    assert [fill.timestamp_ms for fill in result.protective_fills] == [
        1796475600000, 1796476500000
    ]
    assert [fill.quantity for fill in result.protective_fills] == [
        D("0.006"), D("0.004")
    ]
    assert result.funding_event_ids == (
        "unified-real-funding-1796428800000",
        "unified-real-funding-1796457600000",
    )
    assert result.final_position_quantity == D("0")
    assert result.ledger.final.funding_cashflow == (
        D("0.010") * D("45468.6") * D("0.0000364")
        + D("0.010") * D("44829.4") * D("-0.00002943")
    )
    assert result.ledger.final.equity == result.ledger.final.balance
    assert len(result.ledger.event_ids) == len(set(result.ledger.event_ids))


def test_real_history_long_full_lifecycle_uses_single_runner_for_liquidation():
    bars = _market_bars()[:3]
    ledger_config = _ledger_config("12")

    result = run_unified_lifecycle_simulation(
        intent=EntryIntent(
            bars[0].last_price.timestamp_ms - INTERVAL_MS, "LONG", D("0.010")
        ),
        market_bars=bars,
        interval_ms=INTERVAL_MS,
        ledger_config=ledger_config,
        partial_fill=_entry_config(ledger_config).partial_fill,
        protective=ProtectiveExitConfig(
            take_profit_price=D("1900000"), take_profit_source="last_price"
        ),
        liquidation=LiquidationExecutionConfig(
            ioc_participation_rate=D("1"),
            fixed_spread_bps=D("0"),
            impact_bps_at_full_participation=D("0"),
        ),
    )

    assert result.status == "liquidated"
    assert len(result.entry_fills) == 1
    assert result.entry_fills[0].order_side == "BUY"
    assert len(result.liquidation_results) == 1
    liquidation = result.liquidation_results[0]
    assert liquidation.status == "liquidated"
    assert liquidation.ioc_requested_quantity == D("0")
    assert liquidation.fills == ()
    assert liquidation.bankruptcy_price is not None
    assert result.ledger.final.signed_position_quantity == D("0")
    assert result.ledger.final.liquidated_quantity == D("0.010")
    assert result.ledger.final.liquidation_bankruptcy_price == liquidation.bankruptcy_price
    assert result.ledger.final.isolated_position_margin == D("0")
    assert result.ledger.final.equity == result.ledger.final.balance
