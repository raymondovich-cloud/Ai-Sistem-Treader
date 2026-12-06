"""Shared Decimal position sizing for frozen Stage 9 research assumptions."""
from __future__ import annotations

from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from typing import Literal, Sequence

from src.backtesting.bybit_market_data import InstrumentMetadata, RiskLimitTier

Side = Literal["LONG", "SHORT"]
_ZERO = Decimal("0")
_ONE = Decimal("1")
_BPS = Decimal("10000")


def estimate_adverse_entry_price(
    reference: Decimal,
    side: Side,
    *,
    spread_bps: Decimal,
    impact_bps: Decimal,
    tick_size: Decimal,
) -> Decimal:
    """Estimate adverse entry reference with exchange tick rounding."""
    values = (reference, spread_bps, impact_bps, tick_size)
    if any(not isinstance(value, Decimal) or not value.is_finite() for value in values):
        raise ValueError("entry sizing inputs must be finite Decimals")
    if reference <= _ZERO or tick_size <= _ZERO or spread_bps < _ZERO or impact_bps < _ZERO:
        raise ValueError("entry price and tick must be positive; costs non-negative")
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    fraction = (spread_bps + impact_bps) / _BPS
    raw = reference * (_ONE + fraction if side == "LONG" else _ONE - fraction)
    if raw <= _ZERO:
        raise ValueError("adverse entry estimate is non-positive")
    rounding = ROUND_CEILING if side == "LONG" else ROUND_FLOOR
    return (raw / tick_size).to_integral_value(rounding=rounding) * tick_size


def calculate_risk_limited_quantity_for_stop_distance(
    *,
    equity: Decimal,
    side: Side,
    stop_distance: Decimal,
    entry_reference: Decimal,
    instrument: InstrumentMetadata,
    risk_tiers: Sequence[RiskLimitTier],
    risk_fraction: Decimal = Decimal("0.005"),
    max_leverage: Decimal = Decimal("2"),
    spread_bps: Decimal = Decimal("1"),
    impact_bps: Decimal = Decimal("1"),
) -> tuple[Decimal | None, Decimal | None, Decimal | None, str | None]:
    """Size against an ATR distance anchored to the estimated adverse entry.

    The lifecycle later recomputes the stop from the actual average fill. This
    pre-trade stop is only a sizing estimate; partial fills and realized costs
    can make actual loss differ from the requested risk budget.
    """
    if not isinstance(stop_distance, Decimal) or not stop_distance.is_finite() or stop_distance <= _ZERO:
        raise ValueError("stop_distance must be a finite positive Decimal")
    estimated_entry = estimate_adverse_entry_price(
        entry_reference, side, spread_bps=spread_bps,
        impact_bps=impact_bps, tick_size=instrument.tick_size,
    )
    raw_stop = (
        estimated_entry - stop_distance
        if side == "LONG"
        else estimated_entry + stop_distance
    )
    rounding = ROUND_FLOOR if side == "LONG" else ROUND_CEILING
    stop_price = (raw_stop / instrument.tick_size).to_integral_value(rounding=rounding) * instrument.tick_size
    if not instrument.min_price <= stop_price <= instrument.max_price:
        return None, None, None, "stop_outside_price_filters"
    quantity, entry_estimate, rejection = calculate_risk_limited_quantity(
        equity=equity,
        side=side,
        stop_price=stop_price,
        entry_reference=entry_reference,
        instrument=instrument,
        risk_tiers=risk_tiers,
        risk_fraction=risk_fraction,
        max_leverage=max_leverage,
        spread_bps=spread_bps,
        impact_bps=impact_bps,
    )
    return quantity, entry_estimate, stop_price if rejection is None else None, rejection


def calculate_risk_limited_quantity(
    *,
    equity: Decimal,
    side: Side,
    stop_price: Decimal,
    entry_reference: Decimal,
    instrument: InstrumentMetadata,
    risk_tiers: Sequence[RiskLimitTier],
    risk_fraction: Decimal = Decimal("0.005"),
    max_leverage: Decimal = Decimal("2"),
    spread_bps: Decimal = Decimal("1"),
    impact_bps: Decimal = Decimal("1"),
) -> tuple[Decimal | None, Decimal | None, str | None]:
    """Return qty, adverse entry estimate and rejection code using frozen limits.

    Risk quantity is equity*risk_fraction/stop_distance. It is then capped by
    leverage notional, max market quantity, qtyStep, and the available Bybit
    Risk Limit snapshot. This is a pre-trade sizing estimate, not a guarantee
    that realized loss cannot exceed the risk budget.
    """
    decimals = (equity, stop_price, entry_reference, risk_fraction, max_leverage,
                spread_bps, impact_bps)
    if any(not isinstance(value, Decimal) or not value.is_finite() for value in decimals):
        raise ValueError("risk sizing inputs must be finite Decimals")
    if equity <= _ZERO or entry_reference <= _ZERO or risk_fraction <= _ZERO or max_leverage <= _ZERO:
        raise ValueError("equity, entry reference, risk fraction and leverage must be positive")
    if spread_bps < _ZERO or impact_bps < _ZERO:
        raise ValueError("spread and impact must be non-negative")
    if not risk_tiers:
        return None, None, "risk_tiers_unavailable"
    if not instrument.tick_size > _ZERO or not instrument.qty_step > _ZERO:
        return None, None, "invalid_instrument_steps"
    if max_leverage < instrument.min_leverage or max_leverage > instrument.max_leverage:
        return None, None, "configured_leverage_outside_instrument_limits"
    if not instrument.min_price <= stop_price <= instrument.max_price:
        return None, None, "stop_outside_price_filters"
    if stop_price % instrument.tick_size != _ZERO:
        return None, None, "stop_not_aligned_to_tick_size"

    entry_estimate = estimate_adverse_entry_price(
        entry_reference, side, spread_bps=spread_bps,
        impact_bps=impact_bps, tick_size=instrument.tick_size,
    )
    if not instrument.min_price <= entry_estimate <= instrument.max_price:
        return None, None, "estimated_entry_outside_price_filters"
    protective = stop_price < entry_estimate if side == "LONG" else stop_price > entry_estimate
    if not protective:
        return None, None, "stop_not_protective_vs_estimated_entry"
    risk_distance = abs(entry_estimate - stop_price)
    if risk_distance <= _ZERO:
        return None, None, "zero_stop_distance"

    risk_quantity = equity * risk_fraction / risk_distance
    leverage_quantity = equity * max_leverage / entry_estimate
    raw_quantity = min(risk_quantity, leverage_quantity, instrument.max_market_order_qty)
    quantity = (raw_quantity / instrument.qty_step).to_integral_value(rounding=ROUND_FLOOR) * instrument.qty_step
    if quantity < instrument.min_order_qty:
        return None, None, "quantity_below_minimum"
    if quantity * entry_estimate < instrument.min_notional_value:
        return None, None, "notional_below_minimum"

    notional = quantity * entry_estimate
    ordered_tiers = sorted(risk_tiers, key=lambda tier: tier.risk_limit_value)
    tier = next((item for item in ordered_tiers if notional <= item.risk_limit_value), None)
    if tier is None:
        return None, None, "notional_above_available_risk_limit"
    if tier.max_leverage < max_leverage:
        return None, None, "risk_tier_leverage_below_configured_leverage"
    return quantity, entry_estimate, None
