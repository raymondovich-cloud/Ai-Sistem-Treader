from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from src.backtesting.bybit_market_data import (
    InstrumentMetadata,
    MarkPriceBar,
    RiskLimitTier,
)
from src.backtesting import h1_backtest
from src.backtesting.h1_backtest import run_h1_validation_backtest
from src.backtesting.partial_fills import ExecutionMarketBar, LastPriceExecutionBar
from src.backtesting.ledger import FundingSettlementEvent
from src.backtesting import h1_backtest
from src.backtesting.research_dataset import FrozenResearchDataset
from src.market_data.models import Candle

D = Decimal
INTERVAL_15M = 900_000
INTERVAL_1H = 3_600_000
VALIDATION_START = int(
    datetime(2025, 12, 6, tzinfo=timezone.utc).timestamp()
) * 1000


def _candle(timestamp: int, interval: str, close: Decimal) -> Candle:
    return Candle(
        symbol="BTCUSDT",
        interval=interval,
        open_time_ms=timestamp,
        open=close,
        high=close,
        low=close,
        close=close,
        base_volume=D("100"),
        quote_volume=close * D("100"),
    )


def _instrument() -> InstrumentMetadata:
    return InstrumentMetadata(
        symbol="BTCUSDT", contract_type="LinearPerpetual", status="Trading",
        base_coin="BTC", quote_coin="USDT", settle_coin="USDT",
        min_price=D("0.1"), max_price=D("1000000"), tick_size=D("0.1"),
        min_order_qty=D("0.001"), max_order_qty=D("1000"),
        max_market_order_qty=D("1000"), qty_step=D("0.001"),
        min_notional_value=D("5"), min_leverage=D("1"),
        max_leverage=D("100"), leverage_step=D("0.01"),
        funding_interval_minutes=480, upper_funding_rate=D("0.00375"),
        lower_funding_rate=D("-0.00375"), unified_margin_trade=True,
        exchange_time_ms=VALIDATION_START,
    )


def _dataset() -> FrozenResearchDataset:
    start = VALIDATION_START - 60 * INTERVAL_60M
    last_15 = [
        _candle(start + i * INTERVAL_15M, "15m", D(100 + i))
        for i in range(240)
    ]
    last_15[238] = _candle(start + 238 * INTERVAL_15M, "15m", D("300"))
    last_15[239] = _candle(start + 239 * INTERVAL_15M, "15m", D("340"))
    last_15.append(Candle(
        symbol="BTCUSDT", interval="15m",
        open_time_ms=start + 240 * INTERVAL_15M,
        open=D("350"), high=D("360"), low=D("349"), close=D("355"),
        base_volume=D("100"), quote_volume=D("35500"),
    ))
    last_1h = tuple(
        _candle(start + i * INTERVAL_1H, "1h", D(100 + i * 10))
        for i in range(60)
    )
    mark_15 = tuple(
        MarkPriceBar(
            timestamp_ms=row.open_time_ms, open=row.open, high=row.high,
            low=row.low, close=row.close,
        )
        for row in last_15
    )
    mark_1h = tuple(
        MarkPriceBar(
            timestamp_ms=row.open_time_ms, open=row.open, high=row.high,
            low=row.low, close=row.close,
        )
        for row in last_1h
    )
    paired = tuple(
        ExecutionMarketBar(
            LastPriceExecutionBar(
                timestamp_ms=row.open_time_ms, symbol=row.symbol,
                open=row.open, high=row.high, low=row.low, close=row.close,
                volume_base=row.base_volume, turnover_quote=row.quote_volume,
            ),
            mark,
        )
        for row, mark in zip(last_15, mark_15, strict=True)
    )
    tier = RiskLimitTier(
        risk_id=1, risk_limit_value=D("1000000"),
        maintenance_margin_rate=D("0.005"), initial_margin_rate=D("0.01"),
        maintenance_margin_deduction=D("0"), max_leverage=D("100"),
        is_lowest_risk=True,
    )
    return FrozenResearchDataset(
        reference_id="synthetic-h1-integration-test",
        archive_sha256="a" * 64, bundle_manifest_sha256="b" * 64,
        start_time_ms=start,
        end_time_ms_exclusive=start + len(last_15) * INTERVAL_15M,
        last_price_15m=tuple(last_15), last_price_1h=last_1h,
        mark_price_15m=mark_15, mark_price_1h=mark_1h,
        paired_15m=paired, funding_events=(), instrument=_instrument(),
        risk_tiers=(tier,), instrument_snapshot_retrieved_at="test",
        risk_limit_snapshot_retrieved_at="test",
        candidate_universe_sha256="c" * 64,
    )


INTERVAL_60M = 60 * 60 * 1000


def test_h1_validation_runner_executes_only_at_next_candle_open_and_reconciles():
    dataset = _dataset()
    result = run_h1_validation_backtest(
        dataset, code_revision="test-revision",
        evaluation_start_ms=VALIDATION_START,
        evaluation_end_ms=VALIDATION_START + INTERVAL_15M,
    )
    repeated = run_h1_validation_backtest(
        dataset, code_revision="test-revision",
        evaluation_start_ms=VALIDATION_START,
        evaluation_end_ms=VALIDATION_START + INTERVAL_15M,
    )
    assert result == repeated
    assert result["status"] == "COMPLETED"
    assert result["completed_trades"] == 1
    assert result["winning_trades"] + result["losing_trades"] + result["breakeven_trades"] == 1
    assert result["profit_factor_status"] in {"DEFINED", "NO_LOSING_TRADES"}
    trade = result["trades"][0]
    assert trade["side"] == "LONG"
    assert trade["signal_timestamp_ms"] == VALIDATION_START
    assert trade["entry_timestamp_ms"] == VALIDATION_START
    assert trade["entry_timestamp_ms"] >= trade["signal_timestamp_ms"]
    assert trade["terminal_close"] is True
    assert D(result["final_equity"]) == D("10000") + D(trade["net_pnl"])
    assert result["daily_attribution_is_bootstrap_input"] is False
    assert len(result["daily_trade_closure_attribution"]) == 1
    assert result["daily_trade_closure_attribution"][0]["completed_trades"] == 1


def test_h1_validation_runner_refuses_to_open_final_test():
    with pytest.raises(ValueError, match="Validation"):
        run_h1_validation_backtest(
            _dataset(), code_revision="test-revision",
            evaluation_start_ms=VALIDATION_START,
            evaluation_end_ms=1_780_704_000_000 + INTERVAL_15M,
        )


def test_validation_runner_does_not_pass_post_boundary_candles_to_feature_builder(monkeypatch):
    dataset = _dataset()
    future_open = dataset.end_time_ms_exclusive
    future_last = Candle(
        symbol="BTCUSDT", interval="15m", open_time_ms=future_open,
        open=D("999999"), high=D("999999"), low=D("999999"),
        close=D("999999"), base_volume=D("100"), quote_volume=D("99999900"),
    )
    future_mark = MarkPriceBar(
        timestamp_ms=future_open, open=D("999999"), high=D("999999"),
        low=D("999999"), close=D("999999"),
    )
    future_pair = ExecutionMarketBar(
        LastPriceExecutionBar(
            timestamp_ms=future_open, symbol="BTCUSDT",
            open=D("999999"), high=D("999999"), low=D("999999"),
            close=D("999999"), volume_base=D("100"),
            turnover_quote=D("99999900"),
        ),
        future_mark,
    )
    future_hour_open = VALIDATION_START
    future_hour = _candle(future_hour_open, "1h", D("999999"))
    future_hour_mark = MarkPriceBar(
        timestamp_ms=future_hour_open, open=D("999999"), high=D("999999"),
        low=D("999999"), close=D("999999"),
    )
    extended = replace(
        dataset,
        end_time_ms_exclusive=future_open + INTERVAL_15M,
        last_price_15m=dataset.last_price_15m + (future_last,),
        last_price_1h=dataset.last_price_1h + (future_hour,),
        mark_price_15m=dataset.mark_price_15m + (future_mark,),
        mark_price_1h=dataset.mark_price_1h + (future_hour_mark,),
        paired_15m=dataset.paired_15m + (future_pair,),
    )

    baseline_result = run_h1_validation_backtest(
        dataset, code_revision="test-revision",
        evaluation_start_ms=VALIDATION_START,
        evaluation_end_ms=VALIDATION_START + INTERVAL_15M,
    )
    observed = {}
    original = h1_backtest.build_h1_features

    def inspect_inputs(candles_15m, candles_1h):
        observed["last_15m_open"] = candles_15m[-1].open_time_ms
        observed["last_1h_open"] = candles_1h[-1].open_time_ms
        return original(candles_15m, candles_1h)

    monkeypatch.setattr(h1_backtest, "build_h1_features", inspect_inputs)
    extended_result = run_h1_validation_backtest(
        extended, code_revision="test-revision",
        evaluation_start_ms=VALIDATION_START,
        evaluation_end_ms=VALIDATION_START + INTERVAL_15M,
    )
    assert extended_result == baseline_result
    assert observed["last_15m_open"] < VALIDATION_START + INTERVAL_15M
    assert observed["last_1h_open"] < VALIDATION_START + INTERVAL_15M



def test_validation_excludes_funding_event_at_exclusive_end(monkeypatch):
    dataset = _dataset()
    evaluation_end = VALIDATION_START + INTERVAL_15M
    boundary_event = FundingSettlementEvent(
        event_id="funding-at-exclusive-validation-end",
        timestamp_ms=evaluation_end,
        funding_rate=D("0.001"),
        mark_price=D("355"),
    )
    dataset = replace(dataset, funding_events=(boundary_event,))
    observed = []
    original = h1_backtest.ValidatedFundingSeries

    def capture(events):
        rows = tuple(events)
        observed.append(tuple(event.timestamp_ms for event in rows))
        return original(rows)

    monkeypatch.setattr(h1_backtest, "ValidatedFundingSeries", capture)
    run_h1_validation_backtest(
        dataset, code_revision="test-revision",
        evaluation_start_ms=VALIDATION_START,
        evaluation_end_ms=evaluation_end,
    )
    assert observed == [()]
