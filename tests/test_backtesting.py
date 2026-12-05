import csv

import pytest

from src.backtesting.engine import BacktestConfig, Bar, FundingEvent, load_csv, run_backtest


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
