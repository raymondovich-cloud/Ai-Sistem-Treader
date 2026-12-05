"""Bybit-style isolated liquidation-price estimate for BTCUSDT linear perpetuals.

Scope: Isolated Margin, One-Way mode, fixed leverage, no auto-add margin,
zero extra margin, and no open orders. Uses the user's self-consistent
Mark-Price Risk Limit tier inference; see futures-core documentation.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Sequence

from src.backtesting.bybit_market_data import RiskLimitTier
from src.backtesting.isolated_margin import select_risk_limit_tier

PositionSide = Literal["LONG", "SHORT"]
_ZERO = Decimal("0")
_ONE = Decimal("1")


@dataclass(frozen=True, slots=True)
class LiquidationPriceEstimate:
    side: PositionSide
    quantity: Decimal
    entry_price: Decimal
    current_mark_price: Decimal
    leverage: Decimal
    current_risk_tier_id: int
    liquidation_risk_tier_id: int
    liquidation_position_value: Decimal
    liquidation_price: Decimal
    extra_margin_added: Decimal = _ZERO


def _positive(value: Decimal, name: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite() or value <= _ZERO:
        raise ValueError(f"{name} must be a finite positive Decimal")


def _validate_tiers(tiers: Sequence[RiskLimitTier]) -> tuple[RiskLimitTier, ...]:
    if not tiers:
        raise ValueError("risk-limit tiers are required")
    ordered = tuple(sorted(tiers, key=lambda tier: tier.risk_limit_value))
    if any(
        not tier.risk_limit_value.is_finite()
        or tier.risk_limit_value <= _ZERO
        or not tier.maintenance_margin_rate.is_finite()
        or not (_ZERO <= tier.maintenance_margin_rate < _ONE)
        or not tier.maintenance_margin_deduction.is_finite()
        or tier.maintenance_margin_deduction < _ZERO
        or not tier.max_leverage.is_finite()
        or tier.max_leverage <= _ZERO
        for tier in ordered
    ):
        raise ValueError("risk-limit tier contains invalid financial parameters")
    if any(
        left.risk_limit_value >= right.risk_limit_value
        for left, right in zip(ordered, ordered[1:])
    ):
        raise ValueError("risk-limit thresholds must be strictly increasing")
    return ordered


def _candidate_price(
    *,
    side: PositionSide,
    quantity: Decimal,
    entry_price: Decimal,
    leverage: Decimal,
    tier: RiskLimitTier,
) -> Decimal | None:
    entry_value = quantity * entry_price
    mmr = tier.maintenance_margin_rate
    deduction = tier.maintenance_margin_deduction

    if side == "LONG":
        numerator = entry_value - entry_value / leverage - deduction
        denominator = quantity * (_ONE - mmr)
    else:
        numerator = entry_value + entry_value / leverage + deduction
        denominator = quantity * (_ONE + mmr)

    if denominator <= _ZERO:
        raise ValueError(f"invalid liquidation denominator for risk tier {tier.risk_id}")
    price = numerator / denominator
    if not price.is_finite() or price <= _ZERO:
        return None
    return price


def calculate_isolated_liquidation_price(
    *,
    side: PositionSide,
    quantity: Decimal,
    entry_price: Decimal,
    mark_price: Decimal,
    leverage: Decimal,
    tiers: Sequence[RiskLimitTier],
) -> LiquidationPriceEstimate:
    """Calculate LP using Bybit's isolated USDT formula and a self-consistent tier.

    The current tier is selected from quantity * current Mark Price. A candidate
    LP is then calculated for each tier and retained only when quantity * LP
    lies in that tier's interval: (previous riskLimitValue, current limit].
    This self-consistency rule is a documented model inference, not an
    algorithm explicitly prescribed by Bybit.
    """
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    for value, name in (
        (quantity, "quantity"),
        (entry_price, "entry_price"),
        (mark_price, "mark_price"),
        (leverage, "leverage"),
    ):
        _positive(value, name)

    ordered = _validate_tiers(tiers)
    current_tier = select_risk_limit_tier(quantity * mark_price, ordered)
    if leverage > current_tier.max_leverage:
        raise ValueError(
            f"leverage {leverage} exceeds current risk tier "
            f"{current_tier.risk_id} maximum {current_tier.max_leverage}"
        )

    valid: list[tuple[RiskLimitTier, Decimal, Decimal]] = []
    positive_candidate_found = False
    lower_limit = _ZERO
    for tier in ordered:
        candidate = _candidate_price(
            side=side,
            quantity=quantity,
            entry_price=entry_price,
            leverage=leverage,
            tier=tier,
        )
        if candidate is not None:
            positive_candidate_found = True
            candidate_value = quantity * candidate
            if lower_limit < candidate_value <= tier.risk_limit_value:
                valid.append((tier, candidate, candidate_value))
        lower_limit = tier.risk_limit_value

    if not positive_candidate_found:
        raise ValueError(
            "no positive liquidation price exists under the supplied "
            "isolated-margin assumptions"
        )
    if len(valid) != 1:
        raise ValueError(
            "could not resolve a unique self-consistent liquidation risk tier; "
            f"found {len(valid)} candidates"
        )

    liquidation_tier, liquidation_price, liquidation_value = valid[0]
    return LiquidationPriceEstimate(
        side=side,
        quantity=quantity,
        entry_price=entry_price,
        current_mark_price=mark_price,
        leverage=leverage,
        current_risk_tier_id=current_tier.risk_id,
        liquidation_risk_tier_id=liquidation_tier.risk_id,
        liquidation_position_value=liquidation_value,
        liquidation_price=liquidation_price,
    )
