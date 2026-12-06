"""Deterministic partial-fill simulation using Last Price execution candles.

Mark Price candles are required as a paired input for downstream risk checks, but
are never used to determine simulated execution prices or available volume.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR
from typing import Literal, Sequence

from src.backtesting.bybit_market_data import InstrumentMetadata, MarkPriceBar

NumericInput = Decimal | str | int | float
OrderSide = Literal["BUY", "SELL"]
OrderKind = Literal["entry", "stop_exit"]
ExecutionPolicy = Literal["carry", "cancel"]
FillStatus = Literal["filled", "cancelled", "expired"]

_BPS = Decimal("10000")


def _decimal(value: NumericInput, field: str) -> Decimal:
    """Convert through str so float inputs do not preserve binary artifacts."""
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a finite decimal value") from exc
    if not result.is_finite():
        raise ValueError(f"{field} must be finite")
    return result


def _floor_to_step(value: Decimal, step: Decimal) -> Decimal:
    return (value / step).to_integral_value(rounding=ROUND_FLOOR) * step


def _round_adverse_to_tick(price: Decimal, tick_size: Decimal, side: OrderSide) -> Decimal:
    rounding = ROUND_CEILING if side == "BUY" else ROUND_FLOOR
    return (price / tick_size).to_integral_value(rounding=rounding) * tick_size


@dataclass(frozen=True, slots=True)
class LastPriceExecutionBar:
    """Bybit linear Last Price candle; volume_base is denominated in BTC."""

    timestamp_ms: int
    symbol: str
    open: NumericInput
    high: NumericInput
    low: NumericInput
    close: NumericInput
    volume_base: NumericInput
    turnover_quote: NumericInput | None = None
    quality_status: str = "valid"

    def __post_init__(self) -> None:
        if self.timestamp_ms < 0:
            raise ValueError("Last Price candle timestamp must be non-negative")
        if self.symbol != "BTCUSDT":
            raise ValueError("partial-fill simulation currently supports BTCUSDT only")
        for field in ("open", "high", "low", "close", "volume_base"):
            value = _decimal(getattr(self, field), field)
            object.__setattr__(self, field, value)
        if self.turnover_quote is not None:
            object.__setattr__(
                self, "turnover_quote", _decimal(self.turnover_quote, "turnover_quote")
            )
        prices = (self.open, self.high, self.low, self.close)
        if any(price <= 0 for price in prices):
            raise ValueError("Last Price OHLC values must be positive")
        if self.high < max(self.open, self.close, self.low) or self.low > min(
            self.open, self.close
        ):
            raise ValueError("invalid Last Price OHLC")
        if self.volume_base < 0:
            raise ValueError("Last Price base volume must be non-negative")
        if self.turnover_quote is not None and self.turnover_quote < 0:
            raise ValueError("Last Price quote turnover must be non-negative")
        if self.quality_status != "valid":
            raise ValueError("execution requires quality_status=valid")


@dataclass(frozen=True, slots=True)
class ExecutionMarketBar:
    """Timestamp-aligned Last Price and Mark Price candles for one interval."""

    last_price: LastPriceExecutionBar
    mark_price: MarkPriceBar

    def __post_init__(self) -> None:
        if self.last_price.timestamp_ms != self.mark_price.timestamp_ms:
            raise ValueError("Last Price and Mark Price candle timestamps must match")
        mark_values = tuple(
            _decimal(getattr(self.mark_price, field), f"Mark Price {field}")
            for field in ("open", "high", "low", "close")
        )
        if any(price <= 0 for price in mark_values):
            raise ValueError("Mark Price OHLC values must be positive")
        mark_open, mark_high, mark_low, mark_close = mark_values
        if mark_high < max(mark_open, mark_close, mark_low) or mark_low > min(
            mark_open, mark_close
        ):
            raise ValueError("invalid Mark Price OHLC")


@dataclass(frozen=True, slots=True)
class PartialFillConfig:
    """All execution assumptions are explicit; no calibrated defaults are implied."""

    entry_participation_rate: NumericInput
    stop_exit_participation_rate: NumericInput
    policy: ExecutionPolicy
    max_candles: int
    fixed_spread_bps: NumericInput
    impact_bps_at_full_participation: NumericInput
    fee_rate: NumericInput
    fixed_impact_bps: NumericInput | None = None

    def __post_init__(self) -> None:
        for field in (
            "entry_participation_rate",
            "stop_exit_participation_rate",
            "fixed_spread_bps",
            "impact_bps_at_full_participation",
            "fee_rate",
        ):
            object.__setattr__(self, field, _decimal(getattr(self, field), field))
        if self.fixed_impact_bps is not None:
            object.__setattr__(
                self, "fixed_impact_bps", _decimal(self.fixed_impact_bps, "fixed_impact_bps")
            )
        for field in ("entry_participation_rate", "stop_exit_participation_rate"):
            rate = getattr(self, field)
            if not Decimal("0") < rate <= Decimal("1"):
                raise ValueError(f"{field} must be in (0, 1]")
        if self.policy not in ("carry", "cancel"):
            raise ValueError("policy must be 'carry' or 'cancel'")
        if not isinstance(self.max_candles, int) or self.max_candles < 1:
            raise ValueError("max_candles must be a positive integer")
        if (
            self.fixed_spread_bps < 0
            or self.impact_bps_at_full_participation < 0
            or (self.fixed_impact_bps is not None and self.fixed_impact_bps < 0)
        ):
            raise ValueError("slippage components must be non-negative")
        if not Decimal("0") <= self.fee_rate < Decimal("1"):
            raise ValueError("fee_rate must be in [0, 1)")


@dataclass(frozen=True, slots=True)
class Fill:
    timestamp_ms: int
    order_side: OrderSide
    quantity: Decimal
    reference_open: Decimal
    execution_price: Decimal
    participation_rate: Decimal
    slippage_bps: Decimal
    fee: Decimal
    spread_bps: Decimal = Decimal("0")
    impact_bps: Decimal = Decimal("0")


@dataclass(frozen=True, slots=True)
class PartialFillResult:
    requested_quantity: Decimal
    normalized_quantity: Decimal
    filled_quantity: Decimal
    remaining_quantity: Decimal
    average_fill_price: Decimal | None
    total_fee: Decimal
    status: FillStatus
    candles_used: int
    fills: tuple[Fill, ...]


def quantity_from_usdt_notional(
    notional_usdt: NumericInput,
    reference_price: NumericInput,
    qty_step: NumericInput,
) -> Decimal:
    """Convert a USDT notional to BTC quantity, rounded down to qtyStep."""
    notional = _decimal(notional_usdt, "notional_usdt")
    price = _decimal(reference_price, "reference_price")
    step = _decimal(qty_step, "qty_step")
    if notional <= 0 or price <= 0 or step <= 0:
        raise ValueError("notional_usdt, reference_price and qty_step must be positive")
    return _floor_to_step(notional / price, step)


def _validate_instrument(instrument: InstrumentMetadata) -> None:
    if (
        instrument.symbol != "BTCUSDT"
        or instrument.contract_type != "LinearPerpetual"
        or instrument.status != "Trading"
        or instrument.base_coin != "BTC"
        or instrument.quote_coin != "USDT"
        or instrument.settle_coin != "USDT"
    ):
        raise ValueError("instrument metadata must describe active BTCUSDT linear perpetual")
    positive = (
        instrument.tick_size,
        instrument.min_order_qty,
        instrument.max_market_order_qty,
        instrument.qty_step,
        instrument.min_notional_value,
    )
    if any(not value.is_finite() or value <= 0 for value in positive):
        raise ValueError("instrument tick/quantity/notional filters must be positive")


def simulate_partial_fills(
    *,
    order_quantity: NumericInput,
    order_side: OrderSide,
    order_kind: OrderKind,
    signal_candle_open_ms: int,
    interval_ms: int,
    market_bars: Sequence[ExecutionMarketBar],
    instrument: InstrumentMetadata,
    config: PartialFillConfig,
) -> PartialFillResult:
    """Simulate an order from the open after its signal candle has closed.

    The first executable candle must immediately follow the signal candle.
    'cancel' models immediate remainder cancellation (IOC-like); 'carry' models
    sliced/TWAP-like execution across at most max_candles. This is not a claim
    that a real market order remains resting on the exchange.
    """
    if order_side not in ("BUY", "SELL"):
        raise ValueError("order_side must be BUY or SELL")
    if order_kind not in ("entry", "stop_exit"):
        raise ValueError("order_kind must be 'entry' or 'stop_exit'")
    if signal_candle_open_ms < 0 or interval_ms <= 0:
        raise ValueError("signal timestamp must be non-negative and interval_ms positive")
    _validate_instrument(instrument)

    requested = _decimal(order_quantity, "order_quantity")
    if requested <= 0:
        raise ValueError("order_quantity must be positive")
    normalized = _floor_to_step(requested, instrument.qty_step)
    if normalized < instrument.min_order_qty:
        raise ValueError("order quantity rounds below instrument minOrderQty")

    rows = tuple(market_bars)
    if not rows:
        return PartialFillResult(
            requested, normalized, Decimal("0"), normalized, None, Decimal("0"),
            "expired", 0, (),
        )

    expected_first = signal_candle_open_ms + interval_ms
    previous_timestamp = signal_candle_open_ms
    for row in rows:
        timestamp = row.last_price.timestamp_ms
        if timestamp != previous_timestamp + interval_ms:
            if previous_timestamp == signal_candle_open_ms:
                raise ValueError("first execution candle must follow the signal candle")
            raise ValueError("paired market candles must be continuous from the next candle")
        if timestamp % interval_ms:
            raise ValueError("market candle timestamp is not interval-aligned")
        previous_timestamp = timestamp
    if rows[0].last_price.timestamp_ms != expected_first:
        raise ValueError("first execution candle must follow the signal candle")

    participation_limit = (
        config.entry_participation_rate
        if order_kind == "entry"
        else config.stop_exit_participation_rate
    )
    execution_rows = rows[:1] if config.policy == "cancel" else rows[:config.max_candles]

    remaining = normalized
    fills: list[Fill] = []
    candles_used = 0
    status: FillStatus = "expired"

    for row in execution_rows:
        candles_used += 1
        bar = row.last_price
        reference = bar.open

        # A carried remainder must still satisfy exchange minimums at this candle's open.
        if remaining < instrument.min_order_qty or remaining < instrument.qty_step:
            status = "cancelled"
            break
        if remaining * reference < instrument.min_notional_value:
            status = "cancelled"
            break

        available = bar.volume_base * participation_limit
        slice_quantity = _floor_to_step(
            min(remaining, available, instrument.max_market_order_qty),
            instrument.qty_step,
        )
        if slice_quantity < instrument.min_order_qty:
            if config.policy == "cancel":
                status = "cancelled"
                break
            continue
        if slice_quantity * reference < instrument.min_notional_value:
            if config.policy == "cancel":
                status = "cancelled"
                break
            continue

        participation = slice_quantity / bar.volume_base if bar.volume_base > 0 else Decimal("0")
        impact_bps = (
            config.fixed_impact_bps
            if config.fixed_impact_bps is not None
            else config.impact_bps_at_full_participation * participation
        )
        slippage_bps = config.fixed_spread_bps + impact_bps
        slippage_fraction = slippage_bps / _BPS
        raw_price = reference * (
            Decimal("1") + slippage_fraction
            if order_side == "BUY"
            else Decimal("1") - slippage_fraction
        )
        if raw_price <= 0:
            raise ValueError("slippage model produced a non-positive execution price")
        execution_price = _round_adverse_to_tick(
            raw_price, instrument.tick_size, order_side
        )
        if not instrument.min_price <= execution_price <= instrument.max_price:
            raise ValueError("simulated execution price is outside instrument price filters")

        fee = slice_quantity * execution_price * config.fee_rate
        fills.append(Fill(
            timestamp_ms=bar.timestamp_ms,
            order_side=order_side,
            quantity=slice_quantity,
            reference_open=reference,
            execution_price=execution_price,
            participation_rate=participation,
            slippage_bps=slippage_bps,
            fee=fee,
            spread_bps=config.fixed_spread_bps,
            impact_bps=impact_bps,
        ))
        remaining -= slice_quantity

        if remaining == 0:
            status = "filled"
            break
        if remaining < instrument.min_order_qty or remaining < instrument.qty_step:
            status = "cancelled"
            break
        if remaining * reference < instrument.min_notional_value:
            status = "cancelled"
            break
        if config.policy == "cancel":
            status = "cancelled"
            break

    if remaining > 0 and config.policy == "cancel" and status != "cancelled":
        status = "cancelled"
    elif remaining > 0 and config.policy == "carry" and status != "cancelled":
        status = "expired"

    filled = normalized - remaining
    average = (
        sum((fill.quantity * fill.execution_price for fill in fills), Decimal("0")) / filled
        if filled > 0
        else None
    )
    return PartialFillResult(
        requested_quantity=requested,
        normalized_quantity=normalized,
        filled_quantity=filled,
        remaining_quantity=remaining,
        average_fill_price=average,
        total_fee=sum((fill.fee for fill in fills), Decimal("0")),
        status=status,
        candles_used=candles_used,
        fills=tuple(fills),
    )
