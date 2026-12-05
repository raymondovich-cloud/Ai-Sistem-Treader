"""Deterministic isolated-margin calculations for Bybit BTCUSDT linear perpetuals.

Scope: one-way mode, no auto-add margin, fixed leverage, no open orders.
All monetary arithmetic is Decimal. Exchange I/O is deliberately absent.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Sequence

from src.backtesting.bybit_market_data import RiskLimitTier

PositionSide = Literal["LONG", "SHORT"]


@dataclass(frozen=True, slots=True)
class MarginBreakdown:
    side: PositionSide
    quantity: Decimal
    entry_price: Decimal
    mark_price: Decimal
    leverage: Decimal
    position_value_at_entry: Decimal
    position_value_at_mark: Decimal
    risk_tier_id: int
    initial_margin: Decimal
    maintenance_margin_base: Decimal
    estimated_close_fee: Decimal
    maintenance_margin: Decimal


def _positive(value: Decimal, name: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
        raise ValueError(f"{name} must be a finite positive Decimal")


def select_risk_limit_tier(
    position_value: Decimal, tiers: Sequence[RiskLimitTier]
) -> RiskLimitTier:
    """Select the first tier whose inclusive riskLimitValue covers mark notional."""
    _positive(position_value, "position_value")
    if not tiers:
        raise ValueError("risk-limit tiers are required")
    ordered = tuple(sorted(tiers, key=lambda tier: tier.risk_limit_value))
    if any(a.risk_limit_value >= b.risk_limit_value for a, b in zip(ordered, ordered[1:])):
        raise ValueError("risk-limit thresholds must be strictly increasing")
    for tier in ordered:
        if position_value <= tier.risk_limit_value:
            return tier
    raise ValueError("position value exceeds the highest Bybit risk-limit tier")


def _estimated_close_fee(
    quantity: Decimal,
    entry_price: Decimal,
    leverage: Decimal,
    side: PositionSide,
    taker_fee_rate: Decimal,
) -> Decimal:
    factor = Decimal("1") - Decimal("1") / leverage if side == "LONG" else Decimal("1") + Decimal("1") / leverage
    return quantity * entry_price * factor * taker_fee_rate


def calculate_isolated_margin(
    *,
    side: PositionSide,
    quantity: Decimal,
    entry_price: Decimal,
    mark_price: Decimal,
    leverage: Decimal,
    tiers: Sequence[RiskLimitTier],
    taker_fee_rate: Decimal,
) -> MarginBreakdown:
    """Calculate Bybit-style position IM/MM for isolated one-way USDT contracts.

    IM = entry-price notional / leverage + estimated taker close fee.
    MM = mark notional * tier MMR - tier mmDeduction + estimated taker close fee.

    Tier is selected by current mark-price position value. The tier's max
    leverage is enforced. RiskLimit initialMargin rate is not substituted for
    the user's selected leverage; it corresponds to the tier's max leverage.
    """
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    for value, name in (
        (quantity, "quantity"), (entry_price, "entry_price"),
        (mark_price, "mark_price"), (leverage, "leverage"),
    ):
        _positive(value, name)
    if not isinstance(taker_fee_rate, Decimal) or not taker_fee_rate.is_finite() or taker_fee_rate < 0:
        raise ValueError("taker_fee_rate must be a finite non-negative Decimal")
    tier = select_risk_limit_tier(quantity * mark_price, tiers)
    if leverage > tier.max_leverage:
        raise ValueError(
            f"leverage {leverage} exceeds risk tier {tier.risk_id} maximum {tier.max_leverage}"
        )

    entry_value = quantity * entry_price
    mark_value = quantity * mark_price
    close_fee = _estimated_close_fee(quantity, entry_price, leverage, side, taker_fee_rate)
    initial_margin = entry_value / leverage + close_fee
    mm_base = mark_value * tier.maintenance_margin_rate - tier.maintenance_margin_deduction
    if mm_base < 0:
        raise ValueError("calculated base maintenance margin is negative")
    maintenance_margin = mm_base + close_fee
    return MarginBreakdown(
        side=side,
        quantity=quantity,
        entry_price=entry_price,
        mark_price=mark_price,
        leverage=leverage,
        position_value_at_entry=entry_value,
        position_value_at_mark=mark_value,
        risk_tier_id=tier.risk_id,
        initial_margin=initial_margin,
        maintenance_margin_base=mm_base,
        estimated_close_fee=close_fee,
        maintenance_margin=maintenance_margin,
    )
