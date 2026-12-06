from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from src.backtesting import h2_backtest
from src.backtesting.bybit_market_data import (
    InstrumentMetadata,
    MarkPriceBar,
    RiskLimitTier,
)
from src.backtesting.h2_backtest import run_h2_validation_backtest
from src.backtesting.ledger import FundingSettlementEvent
from src.backtesting.partial_fills import ExecutionMarketBar, LastPriceExecutionBar
from src.backtesting.research_dataset import FrozenResearchDataset
from src.market_data.models import Candle

D = Decimal
INTERVAL_15M = 900_000
VALIDATION_START = int(
    datetime(2025, 12, 6, tzinfo=timezone.utc).timestamp()
) * 1000


def _candle(timestamp: int, *, open_price: str, high: str, low: str,
            close: str, volume: str = "100") -> Candle:
    return Candle(
        symbol="BTCUSDT", interval="15m", open_time_ms=timestamp,
        open=D(open_price), high=D(high), low=D(low), close=D(close),
        base_volume=D(volume), quote_volume=D(volume) * D(close),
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


def _dataset(side: str = "LONG") -> FrozenResearchDataset:
    start = VALIDATION_START - 40 * INTERVAL_15M
    last_15 = [
        _candle(
            start + index * INTERVAL_15M,
            open_price="100", high="101", low="99", close="100",
        )
        for index in range(44)
    ]
    # Signal at the close immediately preceding Validation. All 32 prior
    # highs are 101 and all prior 20 volumes are 100.
    if side == "LONG":
        last_15[39] = _candle(
            start + 39 * INTERVAL_15M,
            open_price="101", high="106", low="100", close="105",
            volume="150",
        )
        next_bar = ("105", "106", "104", "105")
    elif side == "SHORT":
        last_15[39] = _candle(
            start + 39 * INTERVAL_15M,
            open_price="99", high="100", low="94", close="95",
            volume="150",
        )
        next_bar = ("95", "96", "94", "95")
    else:
        raise ValueError("side must be LONG or SHORT")
    # Next-candle entry reference and subsequent candles remain inside 2R.
    for index in range(40, len(last_15)):
        last_15[index] = _candle(
            start + index * INTERVAL_15M,
            open_price=next_bar[0], high=next_bar[1],
            low=next_bar[2], close=next_bar[3],
        )

    mark_15 = tuple(
        MarkPriceBar(
            timestamp_ms=row.open_time_ms, open=row.open, high=row.high,
            low=row.low, close=row.close,
        )
        for row in last_15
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
        reference_id="synthetic-h2-integration-test",
        archive_sha256="a" * 64, bundle_manifest_sha256="b" * 64,
        start_time_ms=start,
        end_time_ms_exclusive=start + len(last_15) * INTERVAL_15M,
        last_price_15m=tuple(last_15), last_price_1h=(), mark_price_15m=mark_15,
        mark_price_1h=(), paired_15m=paired, funding_events=(),
        instrument=_instrument(), risk_tiers=(tier,),
        instrument_snapshot_retrieved_at="test",
        risk_limit_snapshot_retrieved_at="test",
        candidate_universe_sha256="c" * 64,
    )


@pytest.mark.parametrize(("side", "stop"), [("LONG", "100"), ("SHORT", "100")])
def test_h2_validation_runner_uses_next_open_and_reconciles_lifecycle(side, stop):
    dataset = _dataset(side)
    result = run_h2_validation_backtest(
        dataset, code_revision="test-revision",
        evaluation_start_ms=VALIDATION_START,
        evaluation_end_ms=VALIDATION_START + 4 * INTERVAL_15M,
    )
    repeated = run_h2_validation_backtest(
        dataset, code_revision="test-revision",
        evaluation_start_ms=VALIDATION_START,
        evaluation_end_ms=VALIDATION_START + 4 * INTERVAL_15M,
    )
    assert result == repeated
    assert result["status"] == "COMPLETED"
    assert result["strategy_id"] == "H2"
    assert result["completed_trades"] == 1
    trade = result["trades"][0]
    assert trade["side"] == side
    assert trade["stop_loss_price"] == stop
    assert trade["take_profit_r_multiple"] == "2"
    assert trade["signal_timestamp_ms"] == VALIDATION_START
    assert trade["entry_timestamp_ms"] == VALIDATION_START
    assert trade["entry_timestamp_ms"] >= trade["signal_timestamp_ms"]
    assert trade["terminal_close"] is True
    assert trade["prior_high_32"] == "101"
    assert trade["prior_mean_volume_20"] == "100"
    assert trade["volume_ratio"] == "1.5"
    assert D(result["final_equity"]) == D("10000") + D(trade["net_pnl"])
    assert result["daily_attribution_is_bootstrap_input"] is False


def test_h2_validation_runner_refuses_to_open_final_test():
    with pytest.raises(ValueError, match="Validation"):
        run_h2_validation_backtest(
            _dataset(), code_revision="test-revision",
            evaluation_start_ms=VALIDATION_START,
            evaluation_end_ms=1_780_704_000_000 + INTERVAL_15M,
        )


def test_h2_runner_excludes_funding_at_exclusive_evaluation_end(monkeypatch):
    dataset = _dataset()
    evaluation_end = VALIDATION_START + 4 * INTERVAL_15M
    boundary_event = FundingSettlementEvent(
        event_id="funding-at-exclusive-end",
        timestamp_ms=evaluation_end,
        funding_rate=D("0.001"),
        mark_price=D("105"),
    )
    dataset = replace(dataset, funding_events=(boundary_event,))
    observed = []
    original = h2_backtest.ValidatedFundingSeries

    def capture(events):
        rows = tuple(events)
        observed.append(tuple(event.timestamp_ms for event in rows))
        return original(rows)

    monkeypatch.setattr(h2_backtest, "ValidatedFundingSeries", capture)
    run_h2_validation_backtest(
        dataset, code_revision="test-revision",
        evaluation_start_ms=VALIDATION_START,
        evaluation_end_ms=evaluation_end,
    )
    assert observed == [()]
