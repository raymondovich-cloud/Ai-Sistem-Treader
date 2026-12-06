from decimal import Decimal

import pytest

from src.backtesting.research_baselines import (
    maximum_drawdown,
    run_buy_and_hold_baseline,
    run_no_trade_baseline,
)
from src.market_data.models import Candle

D = Decimal


def candle(timestamp, open_price, high, low, close):
    return Candle(
        symbol="BTCUSDT",
        interval="15m",
        open_time_ms=timestamp,
        open=D(open_price),
        high=D(high),
        low=D(low),
        close=D(close),
        base_volume=D("1"),
        quote_volume=D("50000"),
    )


def test_no_trade_is_exact_cash_control():
    result = run_no_trade_baseline(D("10000"))
    assert result.name == "NO_TRADE"
    assert result.initial_equity == D("10000")
    assert result.final_equity == D("10000")
    assert result.net_pnl == D("0")
    assert result.net_return == D("0")
    assert result.max_drawdown == D("0")
    assert result.max_drawdown_duration_ms == 0
    assert result.completed_trades == 0
    assert result.rejected_trades == result.open_at_end == result.liquidation_count == 0
    assert result.long_trades == result.short_trades == result.exposure_time_ms == 0
    assert result.turnover_usdt == D("0")
    assert result.fees_paid == result.spread_cost == result.impact_cost == D("0")
    assert result.funding_cashflow == D("0")
    assert result.equity_curve == (D("10000"),)


def test_buy_and_hold_hand_calculated_costs_and_return():
    rows = (
        candle(0, "100", "102", "99", "100"),
        candle(900_000, "100", "115", "95", "110"),
        candle(1_800_000, "110", "121", "108", "120"),
    )
    result = run_buy_and_hold_baseline(
        rows,
        initial_capital=D("1000"),
        taker_fee_rate=D("0.001"),
        spread_bps=D("1"),
        impact_bps=D("1"),
    )
    assert result.gross_pnl == D("200")
    assert result.fees_paid == D("2.2")
    assert result.spread_cost == D("0.22")
    assert result.impact_cost == D("0.22")
    assert result.funding_cashflow == D("0")
    assert result.net_pnl == D("197.36")
    assert result.final_equity == D("1197.36")
    assert result.net_return == D("0.19736")
    assert result.completed_trades == 1
    assert result.rejected_trades == result.open_at_end == result.liquidation_count == 0
    assert result.long_trades == 1 and result.short_trades == 0
    assert result.exposure_time_ms == 2_700_000
    assert result.turnover_usdt == D("2200")
    assert result.exposure == "unleveraged_spot_like_price_exposure"


def test_maximum_drawdown_uses_running_peak():
    assert maximum_drawdown((D("100"), D("120"), D("90"), D("108"))) == D("0.25")


def test_buy_and_hold_rejects_non_monotonic_or_wrong_series():
    with pytest.raises(ValueError, match="strictly timestamp-ordered"):
        run_buy_and_hold_baseline((
            candle(900_000, "100", "102", "99", "100"),
            candle(0, "100", "102", "99", "100"),
        ))
    wrong = Candle(
        symbol="BTCUSDT", interval="1h", open_time_ms=0,
        open=D("100"), high=D("102"), low=D("99"), close=D("100"),
        base_volume=D("1"), quote_volume=D("50000"),
    )
    with pytest.raises(ValueError, match="15m"):
        run_buy_and_hold_baseline((wrong, wrong))


def test_drawdown_rejects_invalid_curve():
    with pytest.raises(ValueError):
        maximum_drawdown(())
    with pytest.raises(ValueError):
        maximum_drawdown((D("100"), D("-1")))



def test_buy_and_hold_rejects_gaps_and_non_finite_prices():
    with pytest.raises(ValueError, match="continuous 15m"):
        run_buy_and_hold_baseline((
            candle(0, "100", "102", "99", "100"),
            candle(1_800_000, "100", "102", "99", "100"),
        ))
    bad = Candle(
        symbol="BTCUSDT", interval="15m", open_time_ms=0,
        open=D("NaN"), high=D("102"), low=D("99"), close=D("100"),
        base_volume=D("1"), quote_volume=D("50000"),
    )
    with pytest.raises(ValueError, match="finite positive Decimal"):
        run_buy_and_hold_baseline((bad, candle(900_000, "100", "102", "99", "100")))



def test_buy_and_hold_rejects_unaligned_timestamps():
    with pytest.raises(ValueError, match="align to 15m boundaries"):
        run_buy_and_hold_baseline((
            candle(1, "100", "102", "99", "100"),
            candle(900_001, "100", "102", "99", "100"),
        ))
