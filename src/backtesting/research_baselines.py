"""Reference control baselines for Stage 9.3.

Buy & Hold is a descriptive, unleveraged spot-like price series. It is not
modeled as a Bybit perpetual and never receives funding or liquidation events.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Sequence

from src.market_data.models import Candle

_ZERO = Decimal("0")
_ONE = Decimal("1")
_BPS = Decimal("10000")


@dataclass(frozen=True, slots=True)
class BaselineResult:
    name: Literal["NO_TRADE", "BUY_AND_HOLD"]
    initial_equity: Decimal
    final_equity: Decimal
    gross_pnl: Decimal
    fees_paid: Decimal
    spread_cost: Decimal
    impact_cost: Decimal
    funding_cashflow: Decimal
    net_pnl: Decimal
    net_return: Decimal
    max_drawdown: Decimal
    max_drawdown_duration_ms: int
    completed_trades: int
    rejected_trades: int
    open_at_end: int
    liquidation_count: int
    long_trades: int
    short_trades: int
    exposure_time_ms: int
    turnover_usdt: Decimal
    equity_curve: tuple[Decimal, ...]
    exposure: str


def _positive_decimal(value: Decimal, field: str) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite() or value <= _ZERO:
        raise ValueError(f"{field} must be a finite positive Decimal")
    return value


def _non_negative_decimal(value: Decimal, field: str) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite() or value < _ZERO:
        raise ValueError(f"{field} must be a finite non-negative Decimal")
    return value


def maximum_drawdown(equity_curve: Sequence[Decimal]) -> Decimal:
    """Return peak-to-trough drawdown as a fraction of the running equity peak."""
    values = tuple(equity_curve)
    if not values:
        raise ValueError("equity_curve must not be empty")
    peak = _positive_decimal(values[0], "initial equity")
    maximum = _ZERO
    for equity in values:
        _non_negative_decimal(equity, "equity")
        if equity > peak:
            peak = equity
        drawdown = (peak - equity) / peak
        if drawdown > maximum:
            maximum = drawdown
    return maximum


def run_no_trade_baseline(initial_capital: Decimal = Decimal("10000")) -> BaselineResult:
    """Cash-only control: no trades, market exposure, fees or cashflows."""
    capital = _positive_decimal(initial_capital, "initial_capital")
    return BaselineResult(
        name="NO_TRADE",
        initial_equity=capital,
        final_equity=capital,
        gross_pnl=_ZERO,
        fees_paid=_ZERO,
        spread_cost=_ZERO,
        impact_cost=_ZERO,
        funding_cashflow=_ZERO,
        net_pnl=_ZERO,
        net_return=_ZERO,
        max_drawdown=_ZERO,
        max_drawdown_duration_ms=0,
        completed_trades=0,
        rejected_trades=0,
        open_at_end=0,
        liquidation_count=0,
        long_trades=0,
        short_trades=0,
        exposure_time_ms=0,
        turnover_usdt=_ZERO,
        equity_curve=(capital,),
        exposure="cash_only",
    )


def run_buy_and_hold_baseline(
    candles: Sequence[Candle],
    *,
    initial_capital: Decimal = Decimal("10000"),
    taker_fee_rate: Decimal = Decimal("0.00055"),
    spread_bps: Decimal = Decimal("1"),
    impact_bps: Decimal = Decimal("1"),
) -> BaselineResult:
    """Calculate gross and cost-adjusted descriptive BTC buy-and-hold results.

    Quantity is initial_capital / first Last Price open (fractional BTC allowed).
    Costs are itemized separately per entry/exit execution and deducted from
    equity; reference OHLC prices are not altered, so costs are not double-counted.
    No leverage, futures funding, margin, liquidation or Bybit qty filters apply.
    """
    rows = tuple(candles)
    if len(rows) < 2:
        raise ValueError("Buy & Hold requires at least two closed candles")
    previous = -1
    for row in rows:
        if not isinstance(row, Candle):
            raise ValueError("candles must contain normalized Candle values")
        if row.symbol != "BTCUSDT" or row.interval != "15m":
            raise ValueError("Buy & Hold requires BTCUSDT Last Price 15m candles")
        if (
            isinstance(row.open_time_ms, bool)
            or not isinstance(row.open_time_ms, int)
            or row.open_time_ms < 0
        ):
            raise ValueError("Buy & Hold candle timestamp must be a non-negative integer")
        if row.open_time_ms % 900_000:
            raise ValueError("Buy & Hold candle timestamps must align to 15m boundaries")
        if previous >= 0 and row.open_time_ms <= previous:
            raise ValueError("Buy & Hold candles must be strictly timestamp-ordered")
        if previous >= 0 and row.open_time_ms - previous != 900_000:
            raise ValueError("Buy & Hold candles must be continuous 15m timestamps")
        for field in ("open", "high", "low", "close"):
            _positive_decimal(getattr(row, field), f"candle {field}")
        if not row.ohlc_valid:
            raise ValueError("Buy & Hold contains invalid OHLC values")
        previous = row.open_time_ms

    capital = _positive_decimal(initial_capital, "initial_capital")
    fee_rate = _non_negative_decimal(taker_fee_rate, "taker_fee_rate")
    if fee_rate >= _ONE:
        raise ValueError("taker_fee_rate must be below one")
    spread = _non_negative_decimal(spread_bps, "spread_bps") / _BPS
    impact = _non_negative_decimal(impact_bps, "impact_bps") / _BPS

    first_price = rows[0].open
    final_price = rows[-1].close
    quantity = capital / first_price
    entry_notional = quantity * first_price
    exit_notional = quantity * final_price
    gross_pnl = quantity * (final_price - first_price)
    fees = (entry_notional + exit_notional) * fee_rate
    spread_cost = (entry_notional + exit_notional) * spread
    impact_cost = (entry_notional + exit_notional) * impact
    total_costs = fees + spread_cost + impact_cost
    final_equity = capital + gross_pnl - total_costs

    curve: list[Decimal] = [capital]
    entry_costs = entry_notional * (fee_rate + spread + impact)
    for row in rows:
        equity = capital + quantity * (row.close - first_price) - entry_costs
        curve.append(equity)
    curve[-1] -= exit_notional * (fee_rate + spread + impact)
    peak = curve[0]
    peak_index = 0
    maximum_duration_bars = 0
    for index, equity in enumerate(curve[1:], start=1):
        if equity >= peak:
            maximum_duration_bars = max(maximum_duration_bars, index - peak_index)
            peak = equity
            peak_index = index
    maximum_duration_bars = max(maximum_duration_bars, len(curve) - 1 - peak_index)
    return BaselineResult(
        name="BUY_AND_HOLD",
        initial_equity=capital,
        final_equity=final_equity,
        gross_pnl=gross_pnl,
        fees_paid=fees,
        spread_cost=spread_cost,
        impact_cost=impact_cost,
        funding_cashflow=_ZERO,
        net_pnl=gross_pnl - total_costs,
        net_return=(final_equity - capital) / capital,
        max_drawdown=maximum_drawdown(curve),
        max_drawdown_duration_ms=maximum_duration_bars * 900_000,
        completed_trades=1,
        rejected_trades=0,
        open_at_end=0,
        liquidation_count=0,
        long_trades=1,
        short_trades=0,
        exposure_time_ms=(rows[-1].open_time_ms + 900_000 - rows[0].open_time_ms),
        turnover_usdt=entry_notional + exit_notional,
        equity_curve=tuple(curve),
        exposure="unleveraged_spot_like_price_exposure",
    )
