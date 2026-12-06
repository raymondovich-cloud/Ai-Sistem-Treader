"""Isolated Bybit liquidation ladder for BTCUSDT USDT perpetuals.

This is a deterministic OHLC model, not an exchange matching-engine replica.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from typing import Literal, Sequence

from src.backtesting.bybit_market_data import InstrumentMetadata, RiskLimitTier
from src.backtesting.isolated_margin import select_risk_limit_tier
from src.backtesting.ledger import (
    FillEvent, LedgerConfig, LedgerEvent, LedgerResult,
    LiquidationSettlementEvent, MarkPriceEvent, replay_ledger,
)
from src.backtesting.partial_fills import ExecutionMarketBar, Fill

Side = Literal["LONG", "SHORT"]
_ZERO = Decimal("0")
_ONE = Decimal("1")
_BPS = Decimal("10000")


@dataclass(frozen=True, slots=True)
class AdjustedLiquidationPrice:
    """Liquidation threshold based on the position's actual allocated margin."""

    side: Side
    quantity: Decimal
    entry_price: Decimal
    allocated_margin: Decimal
    mark_price: Decimal
    risk_tier_id: int
    liquidation_price: Decimal


def calculate_adjusted_isolated_liquidation_price(
    *,
    side: Side,
    quantity: Decimal,
    entry_price: Decimal,
    allocated_margin: Decimal,
    mark_price: Decimal,
    tiers: Sequence[RiskLimitTier],
) -> AdjustedLiquidationPrice:
    """Calculate the isolated liquidation threshold from current ledger state.

    The Risk Limit tier is selected from quantity * adverse Mark Price.
    Allocated margin is supplied by the Decimal ledger, so funding debits and
    partial position reductions are reflected without duplicating accounting.
    """
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    for value, name in (
        (quantity, "quantity"),
        (entry_price, "entry_price"),
        (allocated_margin, "allocated_margin"),
        (mark_price, "mark_price"),
    ):
        if not isinstance(value, Decimal) or not value.is_finite():
            raise ValueError(f"{name} must be a finite Decimal")
    if quantity <= _ZERO:
        raise ValueError("quantity must be positive")
    if entry_price <= _ZERO or mark_price <= _ZERO:
        raise ValueError("entry_price and mark_price must be positive")
    if allocated_margin < _ZERO:
        raise ValueError("allocated_margin cannot be negative")
    if not tiers:
        raise ValueError("risk tiers are required")

    tier = select_risk_limit_tier(quantity * mark_price, tiers)
    if side == "LONG":
        price = (
            quantity * entry_price
            - allocated_margin
            - tier.maintenance_margin_deduction
        ) / (quantity * (_ONE - tier.maintenance_margin_rate))
    else:
        price = (
            quantity * entry_price
            + allocated_margin
            + tier.maintenance_margin_deduction
        ) / (quantity * (_ONE + tier.maintenance_margin_rate))
    if not price.is_finite() or price <= _ZERO:
        raise ValueError("adjusted liquidation price is not positive")
    return AdjustedLiquidationPrice(
        side=side,
        quantity=quantity,
        entry_price=entry_price,
        allocated_margin=allocated_margin,
        mark_price=mark_price,
        risk_tier_id=tier.risk_id,
        liquidation_price=price,
    )


@dataclass(frozen=True, slots=True)
class LiquidationExecutionConfig:
    ioc_participation_rate: Decimal
    fixed_spread_bps: Decimal
    impact_bps_at_full_participation: Decimal
    fixed_impact_bps: Decimal | None = None

    def __post_init__(self) -> None:
        for name in ("ioc_participation_rate", "fixed_spread_bps", "impact_bps_at_full_participation"):
            value = getattr(self, name)
            if not isinstance(value, Decimal) or not value.is_finite():
                raise ValueError(f"{name} must be a finite Decimal")
        if self.fixed_impact_bps is not None and (
            not isinstance(self.fixed_impact_bps, Decimal) or not self.fixed_impact_bps.is_finite()
        ):
            raise ValueError("fixed_impact_bps must be a finite Decimal")
        if not _ZERO < self.ioc_participation_rate <= _ONE:
            raise ValueError("ioc_participation_rate must be in (0, 1]")
        if (
            self.fixed_spread_bps < _ZERO
            or self.impact_bps_at_full_participation < _ZERO
            or (self.fixed_impact_bps is not None and self.fixed_impact_bps < _ZERO)
        ):
            raise ValueError("slippage components must be non-negative")


@dataclass(frozen=True, slots=True)
class LiquidationExecutionResult:
    status: Literal["position_reduced", "liquidated"]
    side: Side
    risk_tier_id: int
    ioc_requested_quantity: Decimal
    ioc_filled_quantity: Decimal
    ioc_cancelled_quantity: Decimal
    remaining_quantity: Decimal
    fills: tuple[Fill, ...]
    bankruptcy_price: Decimal | None
    ledger: LedgerResult


def _floor_step(value: Decimal, step: Decimal) -> Decimal:
    return (value / step).to_integral_value(rounding=ROUND_FLOOR) * step


def _bankruptcy_price(side: Side, qty: Decimal, entry: Decimal,
                      margin: Decimal, instrument: InstrumentMetadata) -> Decimal:
    raw = entry - margin / qty if side == "LONG" else entry + margin / qty
    rounding = ROUND_CEILING if side == "LONG" else ROUND_FLOOR
    price = (raw / instrument.tick_size).to_integral_value(rounding=rounding) * instrument.tick_size
    if not instrument.min_price <= price <= instrument.max_price:
        raise ValueError("bankruptcy price is outside instrument filters")
    return price


def simulate_liquidation_execution(
    *,
    side: Side,
    market_bar: ExecutionMarketBar,
    ledger_config: LedgerConfig,
    prior_events: Sequence[LedgerEvent],
    execution_config: LiquidationExecutionConfig,
) -> LiquidationExecutionResult:
    """Perform tier-reduction IOC, then Bankruptcy Price takeover if still unsafe.

    Trigger uses the adverse Mark Price extreme. IOC execution uses the adverse
    Last Price extreme (low for SELL, high for BUY), with explicit slippage and
    volume participation. IOC remainder is cancelled, never carried.
    """
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    instrument = ledger_config.instrument
    if instrument.symbol != "BTCUSDT" or instrument.contract_type != "LinearPerpetual":
        raise ValueError("only BTCUSDT USDT linear perpetual is supported")
    prior = replay_ledger(ledger_config, prior_events)
    signed = prior.final.signed_position_quantity
    if signed == _ZERO or (signed > _ZERO) != (side == "LONG"):
        raise ValueError("prior ledger position does not match liquidation side")
    qty = abs(signed)
    entry = prior.final.average_entry_price
    if entry is None:
        raise ValueError("open position has no average entry price")
    ts = market_bar.last_price.timestamp_ms
    mark = market_bar.mark_price.low if side == "LONG" else market_bar.mark_price.high
    adjusted = calculate_adjusted_isolated_liquidation_price(
        side=side,
        quantity=qty,
        entry_price=entry,
        allocated_margin=prior.final.isolated_position_margin,
        mark_price=mark,
        tiers=ledger_config.risk_tiers,
    )
    lp = adjusted.liquidation_price
    tier_id = adjusted.risk_tier_id
    if not (mark <= lp if side == "LONG" else mark >= lp):
        raise ValueError("Mark Price adverse extreme has not reached adjusted liquidation price")

    tiers = tuple(sorted(ledger_config.risk_tiers, key=lambda x: x.risk_limit_value))
    tier_index = next(i for i, item in enumerate(tiers) if item.risk_id == tier_id)
    requested = _ZERO
    if tier_index > 0:
        lower_limit = tiers[tier_index - 1].risk_limit_value
        requested = min(qty, _floor_step(
            max(_ZERO, qty * mark - lower_limit) / mark, instrument.qty_step
        ))

    events: list[LedgerEvent] = list(prior_events)
    events.append(MarkPriceEvent(f"liquidation-mark-{ts}", ts, mark))
    fills: list[Fill] = []
    filled = _ZERO
    order_side = "SELL" if side == "LONG" else "BUY"
    if requested >= instrument.min_order_qty and requested * mark >= instrument.min_notional_value:
        last = market_bar.last_price
        reference = last.low if order_side == "SELL" else last.high
        volume_cap = last.volume_base * execution_config.ioc_participation_rate
        fill_qty = _floor_step(min(requested, volume_cap, instrument.max_market_order_qty),
                               instrument.qty_step)
        if fill_qty >= instrument.min_order_qty and fill_qty * reference >= instrument.min_notional_value:
            participation = fill_qty / last.volume_base if last.volume_base > _ZERO else _ZERO
            impact_bps = (
                execution_config.fixed_impact_bps
                if execution_config.fixed_impact_bps is not None
                else execution_config.impact_bps_at_full_participation * participation
            )
            slip_bps = execution_config.fixed_spread_bps + impact_bps
            fraction = slip_bps / _BPS
            raw = reference * (_ONE + fraction if order_side == "BUY" else _ONE - fraction)
            if raw <= _ZERO:
                raise ValueError("IOC slippage produced non-positive execution price")
            rounding = ROUND_CEILING if order_side == "BUY" else ROUND_FLOOR
            execution = (raw / instrument.tick_size).to_integral_value(rounding=rounding) * instrument.tick_size
            fee = fill_qty * execution * ledger_config.taker_fee_rate
            fill = Fill(
                ts, order_side, fill_qty, reference, execution, participation,
                slip_bps, fee, execution_config.fixed_spread_bps, impact_bps,
            )
            fills.append(fill)
            filled = fill_qty
            events.append(FillEvent(
                f"liquidation-ioc-{ts}", ts, order_side, fill_qty, execution, fee, "liquidation_ioc"
            ))

    after_ioc = replay_ledger(ledger_config, events)
    remaining = abs(after_ioc.final.signed_position_quantity)
    if remaining == _ZERO:
        return LiquidationExecutionResult(
            "position_reduced", side, tier_id, requested, filled, requested-filled,
            _ZERO, tuple(fills), None, after_ioc
        )

    adjusted_after = calculate_adjusted_isolated_liquidation_price(
        side=side,
        quantity=remaining,
        entry_price=after_ioc.final.average_entry_price or entry,
        allocated_margin=after_ioc.final.isolated_position_margin,
        mark_price=mark,
        tiers=ledger_config.risk_tiers,
    )
    lp_after = adjusted_after.liquidation_price
    tier_after = adjusted_after.risk_tier_id
    still_triggered = mark <= lp_after if side == "LONG" else mark >= lp_after
    if not still_triggered:
        return LiquidationExecutionResult(
            "position_reduced", side, tier_after, requested, filled, requested-filled,
            remaining, tuple(fills), None, after_ioc
        )

    bp = _bankruptcy_price(
        side, remaining, after_ioc.final.average_entry_price or entry,
        after_ioc.final.isolated_position_margin, instrument
    )
    events.append(LiquidationSettlementEvent(f"liquidation-takeover-{ts}", ts, bp))
    settled = replay_ledger(ledger_config, events)
    return LiquidationExecutionResult(
        "liquidated", side, tier_after, requested, filled, requested-filled,
        _ZERO, tuple(fills), bp, settled
    )
