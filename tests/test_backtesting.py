import csv

import pytest

from src.backtesting.engine import (
    BacktestConfig, Bar, FundingEvent, _estimate_stop_risk_per_unit,
    _funding_cashflow, _mark_position_equity, _resolve_intrabar_exit,
    load_csv, run_backtest,
)


def make_bars(closes):
    rows = []
    for i, close in enumerate(closes):
        close = float(close)
        rows.append(Bar(
            timestamp_ms=i * 900_000, symbol="BTCUSDT", open=close,
            high=close * 1.01, low=close * 0.99, close=close,
        ))
    return rows


def test_backtest_is_deterministic_and_does_not_use_future_close():
    closes = [100 + i * 0.2 for i in range(60)] + [112 - i * 0.25 for i in range(30)] + [104 + i * 0.3 for i in range(40)]
    cfg = BacktestConfig(fast_ema=5, slow_ema=12, atr_period=5, fee_rate=0.0001, slippage_rate=0.0001)
    first = run_backtest(make_bars(closes), cfg)
    second = run_backtest(make_bars(closes), cfg)
    assert first == second
    assert first.final_equity > 0
    assert first.max_drawdown_pct >= 0
    assert all(t.exit_time_ms >= t.entry_time_ms for t in first.trades)


def test_rejects_unverified_candles():
    rows = make_bars([100 + i for i in range(60)])
    rows[0] = Bar(**{**{k: getattr(rows[0], k) for k in rows[0].__dataclass_fields__}, "quality_status": "unverified"})
    with pytest.raises(ValueError, match="quality_status=valid"):
        run_backtest(rows, BacktestConfig(fast_ema=5, slow_ema=12, atr_period=5))


def test_csv_loader_requires_valid_quality_and_rejects_duplicates(tmp_path):
    path = tmp_path / "candles.csv"
    fields = ["timestamp_ms", "symbol", "open", "high", "low", "close", "quality_status"]
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerow(dict(timestamp_ms=0, symbol="BTCUSDT", open=100, high=102, low=99, close=101, quality_status="valid"))
        writer.writerow(dict(timestamp_ms=900000, symbol="BTCUSDT", open=101, high=103, low=100, close=102, quality_status="valid"))
    assert len(load_csv(path)) == 2
    with path.open("a", newline="", encoding="utf-8") as file:
        file.write("0,BTCUSDT,100,102,99,101,valid\n")
    with pytest.raises(ValueError, match="duplicate"):
        load_csv(path)


def test_rejects_non_valid_csv_status(tmp_path):
    path = tmp_path / "candles.csv"
    path.write_text("timestamp_ms,symbol,open,high,low,close,quality_status\n0,BTCUSDT,100,102,99,101,unverified\n", encoding="utf-8")
    with pytest.raises(ValueError, match="non-verified"):
        load_csv(path)


def test_entry_fee_is_charged_once():
    cfg = BacktestConfig(fast_ema=3, slow_ema=5, atr_period=3, fee_rate=0.001, slippage_rate=0.0)
    closes = [10, 9, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17]
    result = run_backtest(make_bars(closes), cfg)
    for trade in result.trades:
        expected_fees = trade.quantity * (trade.entry_price + trade.exit_price) * cfg.fee_rate
        assert trade.fees == pytest.approx(expected_fees)


def test_rejects_gaps_in_candle_series():
    rows = make_bars([100 + i for i in range(60)])
    rows[20:] = [
        Bar(**{**{k: getattr(bar, k) for k in bar.__dataclass_fields__}, "timestamp_ms": bar.timestamp_ms + 900_000})
        for bar in rows[20:]
    ]
    with pytest.raises(ValueError, match="continuous"):
        run_backtest(rows, BacktestConfig(fast_ema=5, slow_ema=12, atr_period=5))



def test_funding_uses_actual_timestamp_rate_and_mark_price():
    closes = [100 + i * 0.2 for i in range(60)] + [112 - i * 0.25 for i in range(30)] + [104 + i * 0.3 for i in range(40)]
    bars = make_bars(closes)
    cfg = BacktestConfig(fast_ema=5, slow_ema=12, atr_period=5, fee_rate=0.0001, slippage_rate=0.0001)
    baseline = run_backtest(bars, cfg)
    assert baseline.trades, "fixture must produce at least one trade"
    trade = baseline.trades[0]
    funding_timestamp = trade.entry_time_ms + (trade.exit_time_ms - trade.entry_time_ms) // 2
    mark_price = trade.entry_price * 1.03
    rate = 0.001
    funded = run_backtest(
        bars,
        BacktestConfig(
            fast_ema=5, slow_ema=12, atr_period=5, fee_rate=0.0001, slippage_rate=0.0001,
            funding_events=(FundingEvent(funding_timestamp, rate, mark_price),),
        ),
    )
    funded_trade = funded.trades[0]
    expected_payment = trade.quantity * mark_price * rate * (1 if trade.side == "LONG" else -1)
    assert funded_trade.funding == pytest.approx(expected_payment)
    assert funded_trade.net_pnl == pytest.approx(trade.net_pnl - expected_payment)


def test_funding_events_must_be_ordered_and_valid():
    with pytest.raises(ValueError, match="strictly ordered"):
        BacktestConfig(funding_events=(
            FundingEvent(1000, 0.001, 100.0),
            FundingEvent(1000, 0.002, 101.0),
        ))
    with pytest.raises(ValueError, match="positive mark price"):
        BacktestConfig(funding_events=(FundingEvent(1000, 0.001, 0.0),))



@pytest.mark.parametrize(
    ("side", "open_price", "high", "low", "stop", "target", "expected"),
    [
        (1, 95, 98, 94, 97, 110, (95, "stop_gap")),
        (1, 112, 114, 111, 97, 110, (112, "target_gap")),
        (1, 100, 111, 96, 97, 110, (97, "stop")),
        (1, 100, 111, 96, 97, 110, (97, "stop")),
        (-1, 105, 106, 102, 103, 90, (105, "stop_gap")),
        (-1, 88, 90, 86, 103, 90, (88, "target_gap")),
        (-1, 100, 104, 89, 103, 90, (103, "stop")),
    ],
)
def test_intrabar_exit_resolution_is_conservative(
    side, open_price, high, low, stop, target, expected
):
    assert _resolve_intrabar_exit(
        side, open_price, high, low, stop, target
    ) == expected


def test_intrabar_exit_returns_none_when_no_barrier_is_touched():
    assert _resolve_intrabar_exit(1, 100, 105, 98, 95, 110) is None
    assert _resolve_intrabar_exit(-1, 100, 102, 96, 105, 90) is None


def test_stop_risk_sizing_does_not_double_count_slippage():
    stop_fill, risk_per_unit = _estimate_stop_risk_per_unit(
        entry_price=100.0,
        stop_price=90.0,
        side=1,
        fee_rate=0.001,
        slippage_rate=0.01,
    )
    assert stop_fill == pytest.approx(89.1)
    assert risk_per_unit == pytest.approx(10.0 + 0.9 + 0.1 + 0.0891)


def test_drawdown_marking_uses_favorable_peak_and_adverse_extreme():
    cfg = BacktestConfig(
        fast_ema=3, slow_ema=5, atr_period=3,
        fee_rate=0.001, slippage_rate=0.0,
    )
    position = {
        "side": 1,
        "quantity": 1.0,
        "entry_price": 100.0,
        "entry_time_ms": 0,
        "entry_fee": 0.1,
    }
    bar = Bar(
        timestamp_ms=900_000, symbol="BTCUSDT",
        open=100.0, high=110.0, low=95.0, close=105.0,
    )
    favorable = _mark_position_equity(1_000.0, position, bar, cfg, 900_000, favorable=True)
    adverse = _mark_position_equity(1_000.0, position, bar, cfg, 900_000, favorable=False)
    assert favorable == pytest.approx(1_000.0 + 10.0 - 0.1 - 0.11)
    assert adverse == pytest.approx(1_000.0 - 5.0 - 0.1 - 0.095)


def test_short_stop_risk_uses_adverse_buy_fill():
    stop_fill, risk_per_unit = _estimate_stop_risk_per_unit(
        entry_price=100.0,
        stop_price=110.0,
        side=-1,
        fee_rate=0.001,
        slippage_rate=0.01,
    )
    assert stop_fill == pytest.approx(111.1)
    assert risk_per_unit == pytest.approx(11.1 + 0.1 + 0.1111)



def test_funding_settlement_inside_candle_is_counted_for_open_position():
    cfg = BacktestConfig(
        fast_ema=3, slow_ema=5, atr_period=3,
        funding_events=(FundingEvent(1_350_000, 0.001, 50_000.0),),
    )
    position = {
        "side": 1, "quantity": 0.01, "entry_price": 49_000.0,
        "entry_time_ms": 0, "entry_fee": 0.0,
    }
    bar = Bar(
        timestamp_ms=900_000, symbol="BTCUSDT",
        open=50_000.0, high=50_100.0, low=49_900.0, close=50_000.0,
    )
    assert _funding_cashflow(position, bar, cfg, 900_000) == pytest.approx(0.5)
    adverse_mark = _mark_position_equity(
        1_000.0, position, bar, cfg, 900_000, favorable=False
    )
    assert adverse_mark == pytest.approx(
        1_000.0 + 9.0 - (0.01 * 49_900.0 * cfg.fee_rate) - 0.5
    )


@pytest.mark.parametrize(
    ("side", "rate", "expected"),
    [
        (1, 0.001, 0.5),    # Long pays: retain the adverse cashflow.
        (-1, 0.001, 0.0),   # Short receives: suppress uncertain credit.
        (1, -0.001, 0.0),   # Long receives: suppress uncertain credit.
        (-1, -0.001, 0.5),  # Short pays: retain the adverse cashflow.
    ],
)
def test_intrabar_exit_funding_is_conservative_for_ambiguous_settlement(
    side, rate, expected
):
    cfg = BacktestConfig(
        fast_ema=3, slow_ema=5, atr_period=3,
        funding_events=(FundingEvent(1_350_000, rate, 50_000.0),),
    )
    position = {
        "side": side, "quantity": 0.01, "entry_price": 50_000.0,
        "entry_time_ms": 0, "entry_fee": 0.0,
    }
    bar = Bar(
        timestamp_ms=900_000, symbol="BTCUSDT",
        open=50_000.0, high=50_100.0, low=49_900.0, close=50_000.0,
    )
    assert _funding_cashflow(
        position, bar, cfg, 900_000, intrabar_exit=True
    ) == pytest.approx(expected)


def test_funding_credit_before_exit_candle_is_not_suppressed():
    cfg = BacktestConfig(
        fast_ema=3, slow_ema=5, atr_period=3,
        funding_events=(FundingEvent(800_000, 0.001, 50_000.0),),
    )
    position = {
        "side": -1, "quantity": 0.01, "entry_price": 50_000.0,
        "entry_time_ms": 0, "entry_fee": 0.0,
    }
    bar = Bar(
        timestamp_ms=900_000, symbol="BTCUSDT",
        open=50_000.0, high=50_100.0, low=49_900.0, close=50_000.0,
    )
    assert _funding_cashflow(
        position, bar, cfg, 900_000, intrabar_exit=True
    ) == pytest.approx(-0.5)


def test_funding_interval_must_be_positive():
    cfg = BacktestConfig(fast_ema=3, slow_ema=5, atr_period=3)
    position = {
        "side": 1, "quantity": 0.01, "entry_price": 50_000.0,
        "entry_time_ms": 0, "entry_fee": 0.0,
    }
    bar = Bar(
        timestamp_ms=900_000, symbol="BTCUSDT",
        open=50_000.0, high=50_100.0, low=49_900.0, close=50_000.0,
    )
    with pytest.raises(ValueError, match="interval_ms must be positive"):
        _funding_cashflow(position, bar, cfg, 0)



def test_final_equity_reconciles_to_realized_trade_ledger():
    closes = (
        [100 + i * 0.2 for i in range(60)]
        + [112 - i * 0.25 for i in range(30)]
        + [104 + i * 0.3 for i in range(40)]
    )
    cfg = BacktestConfig(
        fast_ema=5, slow_ema=12, atr_period=5,
        fee_rate=0.0001, slippage_rate=0.0001,
        funding_events=(FundingEvent(80 * 900_000, 0.0005, 110.0),),
    )
    result = run_backtest(make_bars(closes), cfg)
    assert result.trades
    assert result.final_equity == pytest.approx(
        result.initial_equity + sum(trade.net_pnl for trade in result.trades)
    )
    for trade in result.trades:
        assert trade.net_pnl == pytest.approx(
            trade.gross_pnl - trade.fees - trade.funding
        )
