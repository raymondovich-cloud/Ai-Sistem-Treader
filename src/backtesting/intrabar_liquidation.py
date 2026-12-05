"""Intrabar liquidation trigger detection from Bybit Mark Price OHLC.

This module deliberately consumes a precomputed liquidation-price scalar.
It does not calculate or modify the liquidation-price formula.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from src.backtesting.bybit_market_data import MarkPriceBar

PositionSide = Literal["LONG", "SHORT"]
_ZERO = Decimal("0")


@dataclass(frozen=True, slots=True)
class IntrabarLiquidationTouch:
    """Observed Mark Price threshold touch; not an execution or fill record."""

    timestamp_ms: int
    side: PositionSide
    liquidation_price: Decimal
    observed_mark_price: Decimal
    triggered_at_open: bool


def _positive_decimal(value: Decimal, name: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite() or value <= _ZERO:
        raise ValueError(f"{name} must be a finite positive Decimal")


def detect_intrabar_liquidation(
    *,
    bar: MarkPriceBar,
    side: PositionSide,
    liquidation_price: Decimal,
) -> IntrabarLiquidationTouch | None:
    """Return a Mark Price liquidation touch, or None when the bar stays safe.

    LONG is touched when Mark Price low <= liquidation price. SHORT is
    touched when Mark Price high >= liquidation price. An opening gap through
    the threshold is identified separately and reports the candle open as the
    first observable price. Otherwise the crossed threshold is reported.

    OHLC cannot identify the exact path, trigger instant, or executable fill.
    """
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    _positive_decimal(liquidation_price, "liquidation_price")
    if not isinstance(bar, MarkPriceBar):
        raise ValueError("bar must be a MarkPriceBar")
    if not isinstance(bar.timestamp_ms, int) or bar.timestamp_ms < 0:
        raise ValueError("bar timestamp must be a non-negative integer")
    for name in ("open", "high", "low", "close"):
        _positive_decimal(getattr(bar, name), f"Mark Price {name}")
    if bar.high < max(bar.open, bar.close, bar.low):
        raise ValueError("invalid Mark Price OHLC: high is below another field")
    if bar.low > min(bar.open, bar.close):
        raise ValueError("invalid Mark Price OHLC: low is above open or close")

    if side == "LONG":
        if bar.low > liquidation_price:
            return None
        at_open = bar.open <= liquidation_price
        observed = bar.open if at_open else liquidation_price
    else:
        if bar.high < liquidation_price:
            return None
        at_open = bar.open >= liquidation_price
        observed = bar.open if at_open else liquidation_price

    return IntrabarLiquidationTouch(
        timestamp_ms=bar.timestamp_ms,
        side=side,
        liquidation_price=liquidation_price,
        observed_mark_price=observed,
        triggered_at_open=at_open,
    )
