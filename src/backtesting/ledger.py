"""Event-based Decimal ledger for isolated, one-way BTCUSDT simulation.

This module records simulated fills, fees, funding settlements, Mark Price
updates, and explicit external cashflows. It does not place orders or simulate
liquidation execution.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Literal, Sequence

from src.backtesting.bybit_market_data import InstrumentMetadata, RiskLimitTier
from src.backtesting.isolated_margin import MarginBreakdown, calculate_isolated_margin
from src.backtesting.partial_fills import Fill

NumericInput = Decimal | str | int | float
FillSide = Literal["BUY", "SELL"]
FillReason = Literal["entry", "exit", "stop", "liquidation", "liquidation_ioc", "other"]
CashFlowCategory = Literal["deposit", "withdrawal", "liquidation_fee", "other"]

_ZERO = Decimal("0")
_ONE = Decimal("1")


def _decimal(value: NumericInput, field: str) -> Decimal:
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a finite decimal value") from exc
    if not result.is_finite():
        raise ValueError(f"{field} must be finite")
    return result


def _positive(value: Decimal, field: str) -> None:
    if not value.is_finite() or value <= _ZERO:
        raise ValueError(f"{field} must be finite and positive")


def _is_step_multiple(value: Decimal, step: Decimal) -> bool:
    return value % step == _ZERO


@dataclass(frozen=True, slots=True)
class LedgerConfig:
    initial_balance: NumericInput
    leverage: NumericInput
    taker_fee_rate: NumericInput
    instrument: InstrumentMetadata
    risk_tiers: Sequence[RiskLimitTier]

    def __post_init__(self) -> None:
        for field in ("initial_balance", "leverage", "taker_fee_rate"):
            object.__setattr__(self, field, _decimal(getattr(self, field), field))
        if self.initial_balance <= _ZERO:
            raise ValueError("initial_balance must be positive")
        if self.leverage <= _ZERO:
            raise ValueError("leverage must be positive")
        if not _ZERO <= self.taker_fee_rate < _ONE:
            raise ValueError("taker_fee_rate must be in [0, 1)")
        instrument = self.instrument
        if (
            instrument.symbol != "BTCUSDT"
            or instrument.contract_type != "LinearPerpetual"
            or instrument.status != "Trading"
            or instrument.base_coin != "BTC"
            or instrument.quote_coin != "USDT"
            or instrument.settle_coin != "USDT"
        ):
            raise ValueError("ledger supports active BTCUSDT USDT linear perpetual only")
        if not self.risk_tiers:
            raise ValueError("risk_tiers are required")
        if self.leverage < instrument.min_leverage or self.leverage > instrument.max_leverage:
            raise ValueError("leverage is outside instrument limits")


@dataclass(frozen=True, slots=True)
class MarkPriceEvent:
    event_id: str
    timestamp_ms: int
    mark_price: NumericInput


@dataclass(frozen=True, slots=True)
class FillEvent:
    event_id: str
    timestamp_ms: int
    side: FillSide
    quantity: NumericInput
    price: NumericInput
    fee: NumericInput
    reason: FillReason = "other"


@dataclass(frozen=True, slots=True)
class FundingSettlementEvent:
    event_id: str
    timestamp_ms: int
    funding_rate: NumericInput
    mark_price: NumericInput


@dataclass(frozen=True, slots=True)
class LiquidationSettlementEvent:
    """Close the entire remaining isolated position at Bankruptcy Price."""

    event_id: str
    timestamp_ms: int
    bankruptcy_price: NumericInput


@dataclass(frozen=True, slots=True)
class ExternalCashFlowEvent:
    event_id: str
    timestamp_ms: int
    amount: NumericInput
    category: CashFlowCategory


LedgerEvent = (
    MarkPriceEvent | FillEvent | FundingSettlementEvent
    | LiquidationSettlementEvent | ExternalCashFlowEvent
)


@dataclass(frozen=True, slots=True)
class LedgerSnapshot:
    timestamp_ms: int | None
    balance: Decimal
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    equity: Decimal
    fees_paid: Decimal
    funding_cashflow: Decimal
    external_cashflows: Decimal
    signed_position_quantity: Decimal
    position_side: Literal["LONG", "SHORT"] | None
    average_entry_price: Decimal | None
    mark_price: Decimal | None
    initial_margin: Decimal
    maintenance_margin: Decimal
    available_balance: Decimal
    risk_tier_id: int | None
    isolated_position_margin: Decimal
    liquidation_bankruptcy_price: Decimal | None
    liquidated_quantity: Decimal


@dataclass(frozen=True, slots=True)
class LedgerResult:
    initial_balance: Decimal
    final: LedgerSnapshot
    snapshots: tuple[LedgerSnapshot, ...]
    event_ids: tuple[str, ...]


def _snapshot(
    *,
    config: LedgerConfig,
    timestamp_ms: int | None,
    realized_pnl: Decimal,
    fees_paid: Decimal,
    funding_cashflow: Decimal,
    external_cashflows: Decimal,
    signed_quantity: Decimal,
    average_entry_price: Decimal | None,
    mark_price: Decimal | None,
    isolated_position_margin: Decimal,
    liquidation_bankruptcy_price: Decimal | None,
    liquidated_quantity: Decimal,
) -> LedgerSnapshot:
    balance = (
        config.initial_balance + realized_pnl - fees_paid
        + funding_cashflow + external_cashflows
    )
    unrealized = _ZERO
    initial_margin = _ZERO
    maintenance_margin = _ZERO
    side: Literal["LONG", "SHORT"] | None = None
    risk_tier_id: int | None = None

    if signed_quantity != _ZERO:
        if average_entry_price is None or mark_price is None:
            raise ValueError("open position requires entry price and Mark Price")
        side = "LONG" if signed_quantity > _ZERO else "SHORT"
        unrealized = signed_quantity * (mark_price - average_entry_price)
        breakdown: MarginBreakdown = calculate_isolated_margin(
            side=side,
            quantity=abs(signed_quantity),
            entry_price=average_entry_price,
            mark_price=mark_price,
            leverage=config.leverage,
            tiers=config.risk_tiers,
            taker_fee_rate=config.taker_fee_rate,
        )
        initial_margin = breakdown.initial_margin
        maintenance_margin = breakdown.maintenance_margin
        risk_tier_id = breakdown.risk_tier_id
    elif average_entry_price is not None:
        raise ValueError("flat position cannot retain an average entry price")

    equity = balance + unrealized
    return LedgerSnapshot(
        timestamp_ms=timestamp_ms,
        balance=balance,
        realized_pnl=realized_pnl,
        unrealized_pnl=unrealized,
        equity=equity,
        fees_paid=fees_paid,
        funding_cashflow=funding_cashflow,
        external_cashflows=external_cashflows,
        signed_position_quantity=signed_quantity,
        position_side=side,
        average_entry_price=average_entry_price,
        mark_price=mark_price,
        initial_margin=initial_margin,
        maintenance_margin=maintenance_margin,
        available_balance=balance - max(initial_margin, isolated_position_margin),
        risk_tier_id=risk_tier_id,
        isolated_position_margin=isolated_position_margin,
        liquidation_bankruptcy_price=liquidation_bankruptcy_price,
        liquidated_quantity=liquidated_quantity,
    )


def fill_event_from_partial_fill(
    fill: Fill,
    *,
    event_id: str,
    reason: FillReason = "other",
) -> FillEvent:
    """Adapt one Stage 6 fill without recomputing its execution price or fee."""
    return FillEvent(
        event_id=event_id,
        timestamp_ms=fill.timestamp_ms,
        side=fill.order_side,
        quantity=fill.quantity,
        price=fill.execution_price,
        fee=fill.fee,
        reason=reason,
    )



class LedgerReplaySession:
    """Incremental ledger processor. Batch replay remains the independent oracle."""

    def __init__(self, config: LedgerConfig) -> None:
        self.config = config
        self.events: list[LedgerEvent] = []
        self.event_ids: set[str] = set()
        self.previous_timestamp = -1
        self.current_timestamp: int | None = None
        self.post_funding_seen = False
        self.liquidation_settlement_seen = False
        self.first_ioc_seen = False
        self.fill_reasons: list[str] = []
        self.realized_pnl = _ZERO
        self.fees_paid = _ZERO
        self.funding_cashflow = _ZERO
        self.external_cashflows = _ZERO
        self.signed_quantity = _ZERO
        self.average_entry_price: Decimal | None = None
        self.mark_price: Decimal | None = None
        self.mark_timestamp_ms: int | None = None
        self.isolated_position_margin = _ZERO
        self.liquidation_bankruptcy_price: Decimal | None = None
        self.liquidated_quantity = _ZERO
        self.snapshots: list[LedgerSnapshot] = []

    def append(self, event: LedgerEvent) -> None:
        if not event.event_id or event.event_id in self.event_ids:
            raise ValueError("event_id values must be non-empty and unique")
        if not isinstance(event.timestamp_ms, int) or event.timestamp_ms < 0:
            raise ValueError("event timestamp must be a non-negative integer")
        if event.timestamp_ms < self.previous_timestamp:
            raise ValueError("ledger events must be ordered by timestamp")
        if event.timestamp_ms != self.current_timestamp:
            self.current_timestamp = event.timestamp_ms
            self.post_funding_seen = False
            self.liquidation_settlement_seen = False
            self.first_ioc_seen = False
            self.fill_reasons = []
        if isinstance(event, FundingSettlementEvent):
            if self.post_funding_seen:
                raise ValueError("funding settlement must precede fills and liquidation settlement at the same timestamp")
        elif isinstance(event, FillEvent):
            if self.liquidation_settlement_seen:
                raise ValueError("fills cannot follow liquidation settlement at the same timestamp")
            if event.reason == "liquidation_ioc":
                self.first_ioc_seen = True
            self.fill_reasons.append(event.reason)
            self.post_funding_seen = True
        elif isinstance(event, LiquidationSettlementEvent):
            if any(reason not in ("entry", "liquidation_ioc") for reason in self.fill_reasons):
                raise ValueError("only candle-open entry fills and liquidation IOC fills may precede settlement at the same timestamp")
            if self.first_ioc_seen:
                first_ioc = self.fill_reasons.index("liquidation_ioc")
                if any(reason == "entry" for reason in self.fill_reasons[first_ioc + 1:]):
                    raise ValueError("entry fills cannot follow liquidation IOC fills at the same timestamp")
            self.liquidation_settlement_seen = True
            self.post_funding_seen = True
        # Apply the same Decimal transition logic as replay_ledger, but once.
        if isinstance(event, MarkPriceEvent):
            price = _decimal(event.self.mark_price, "self.mark_price")
            _positive(price, "self.mark_price")
            if not self.config.instrument.min_price <= price <= self.config.instrument.max_price:
                raise ValueError("Mark Price is outside instrument price filters")
            self.mark_price = price
            self.mark_timestamp_ms = event.timestamp_ms

        elif isinstance(event, FillEvent):
            if event.side not in ("BUY", "SELL"):
                raise ValueError("fill side must be BUY or SELL")
            if event.reason not in (
                "entry", "exit", "stop", "liquidation", "liquidation_ioc", "other"
            ):
                raise ValueError("unsupported fill reason")
            if self.mark_price is None or self.mark_timestamp_ms != event.timestamp_ms:
                raise ValueError("fill requires a Mark Price update at the same timestamp")

            quantity = _decimal(event.quantity, "fill quantity")
            price = _decimal(event.price, "fill price")
            fee = _decimal(event.fee, "fill fee")
            _positive(quantity, "fill quantity")
            _positive(price, "fill price")
            if fee < _ZERO:
                raise ValueError("fill fee cannot be negative")
            if quantity < self.config.instrument.min_order_qty:
                raise ValueError("fill quantity is below minOrderQty")
            if quantity > self.config.instrument.max_market_order_qty:
                raise ValueError("fill quantity exceeds maxMktOrderQty")
            if not _is_step_multiple(quantity, self.config.instrument.qty_step):
                raise ValueError("fill quantity is not aligned to qtyStep")
            if not _is_step_multiple(price, self.config.instrument.tick_size):
                raise ValueError("fill price is not aligned to tickSize")
            if not self.config.instrument.min_price <= price <= self.config.instrument.max_price:
                raise ValueError("fill price is outside instrument price filters")
            if quantity * price < self.config.instrument.min_notional_value:
                raise ValueError("fill notional is below instrument minNotionalValue")

            delta = quantity if event.side == "BUY" else -quantity
            if self.signed_quantity == _ZERO:
                self.signed_quantity = delta
                self.average_entry_price = price
                self.isolated_position_margin = quantity * price / self.config.leverage
            elif (self.signed_quantity > _ZERO) == (delta > _ZERO):
                assert self.average_entry_price is not None
                total = abs(self.signed_quantity) + quantity
                self.average_entry_price = (
                    abs(self.signed_quantity) * self.average_entry_price + quantity * price
                ) / total
                self.signed_quantity += delta
                self.isolated_position_margin += quantity * price / self.config.leverage
            else:
                assert self.average_entry_price is not None
                old_qty = abs(self.signed_quantity)
                closed_quantity = min(old_qty, quantity)
                direction = _ONE if self.signed_quantity > _ZERO else -_ONE
                self.realized_pnl += closed_quantity * (price - self.average_entry_price) * direction
                self.isolated_position_margin *= (old_qty - closed_quantity) / old_qty
                new_quantity = self.signed_quantity + delta
                if new_quantity == _ZERO:
                    self.signed_quantity = _ZERO
                    self.average_entry_price = None
                    self.isolated_position_margin = _ZERO
                elif (new_quantity > _ZERO) == (self.signed_quantity > _ZERO):
                    self.signed_quantity = new_quantity
                else:
                    self.signed_quantity = new_quantity
                    self.average_entry_price = price
                    self.isolated_position_margin = abs(new_quantity) * price / self.config.leverage

            self.fees_paid += fee
            wallet_after_fill = (
                self.config.initial_balance + self.realized_pnl - self.fees_paid
                + self.funding_cashflow + self.external_cashflows
            )
            if wallet_after_fill < _ZERO:
                raise ValueError("ledger wallet balance became negative")

        elif isinstance(event, FundingSettlementEvent):
            rate = _decimal(event.funding_rate, "funding_rate")
            price = _decimal(event.self.mark_price, "funding self.mark_price")
            _positive(price, "funding self.mark_price")
            if not self.config.instrument.min_price <= price <= self.config.instrument.max_price:
                raise ValueError("funding Mark Price is outside instrument price filters")
            # Positive funding: longs pay, shorts receive. Negative funding reverses it.
            cashflow = -self.signed_quantity * price * rate
            balance_before = (
                self.config.initial_balance + self.realized_pnl - self.fees_paid
                + self.funding_cashflow + self.external_cashflows
            )
            if cashflow < _ZERO and self.signed_quantity != _ZERO:
                required_im = _ZERO
                if self.average_entry_price is not None:
                    side = "LONG" if self.signed_quantity > _ZERO else "SHORT"
                    required_im = calculate_isolated_margin(
                        side=side, quantity=abs(self.signed_quantity),
                        entry_price=self.average_entry_price, self.mark_price=price,
                        leverage=self.config.leverage, tiers=self.config.risk_tiers,
                        taker_fee_rate=self.config.taker_fee_rate,
                    ).initial_margin
                free_available = max(
                    _ZERO, balance_before - max(required_im, self.isolated_position_margin)
                )
                margin_debit = max(_ZERO, -cashflow - free_available)
                if margin_debit > self.isolated_position_margin:
                    raise ValueError("funding payment exceeds free balance and isolated position margin")
                self.isolated_position_margin -= margin_debit
            self.funding_cashflow += cashflow
            self.mark_price = price
            self.mark_timestamp_ms = event.timestamp_ms

        elif isinstance(event, LiquidationSettlementEvent):
            if self.mark_price is None or self.mark_timestamp_ms != event.timestamp_ms:
                raise ValueError("liquidation settlement requires a Mark Price update at the same timestamp")
            if self.signed_quantity == _ZERO or self.average_entry_price is None:
                raise ValueError("liquidation settlement requires an open position")
            price = _decimal(event.bankruptcy_price, "bankruptcy_price")
            _positive(price, "bankruptcy_price")
            if not self.config.instrument.min_price <= price <= self.config.instrument.max_price:
                raise ValueError("bankruptcy price is outside instrument price filters")
            if not _is_step_multiple(price, self.config.instrument.tick_size):
                raise ValueError("bankruptcy price is not aligned to tickSize")
            qty = abs(self.signed_quantity)
            direction = _ONE if self.signed_quantity > _ZERO else -_ONE
            self.realized_pnl += qty * (price - self.average_entry_price) * direction
            self.liquidated_quantity += qty
            self.liquidation_bankruptcy_price = price
            self.signed_quantity = _ZERO
            self.average_entry_price = None
            self.isolated_position_margin = _ZERO

        elif isinstance(event, ExternalCashFlowEvent):
            amount = _decimal(event.amount, "cashflow amount")
            if event.category not in ("deposit", "withdrawal", "liquidation_fee", "other"):
                raise ValueError("unsupported external cashflow category")
            if event.category == "deposit" and amount < _ZERO:
                raise ValueError("deposit amount must be non-negative")
            if event.category in ("withdrawal", "liquidation_fee") and amount > _ZERO:
                raise ValueError(f"{event.category} amount must be non-positive")
            self.external_cashflows += amount
            wallet_after_cashflow = (
                self.config.initial_balance + self.realized_pnl - self.fees_paid
                + self.funding_cashflow + self.external_cashflows
            )
            if wallet_after_cashflow < _ZERO:
                raise ValueError("ledger wallet balance became negative")
            if amount < _ZERO and wallet_after_cashflow < self.isolated_position_margin:
                raise ValueError("withdrawal would consume isolated position margin")

        self.snapshots.append(_snapshot(
            self.config=self.config,
            timestamp_ms=event.timestamp_ms,
            self.realized_pnl=self.realized_pnl,
            self.fees_paid=self.fees_paid,
            self.funding_cashflow=self.funding_cashflow,
            self.external_cashflows=self.external_cashflows,
            self.signed_quantity=self.signed_quantity,
            self.average_entry_price=self.average_entry_price,
            self.mark_price=self.mark_price,
            self.isolated_position_margin=self.isolated_position_margin,
            self.liquidation_bankruptcy_price=self.liquidation_bankruptcy_price,
            self.liquidated_quantity=self.liquidated_quantity,
        ))

        self.events.append(event)
        self.event_ids.add(event.event_id)
        self.previous_timestamp = event.timestamp_ms

    @property
    def current_snapshot(self) -> LedgerSnapshot:
        if self.snapshots:
            return self.snapshots[-1]
        return _snapshot(
            config=self.config, timestamp_ms=None,
            realized_pnl=self.realized_pnl, fees_paid=self.fees_paid,
            funding_cashflow=self.funding_cashflow, external_cashflows=self.external_cashflows,
            signed_quantity=self.signed_quantity, average_entry_price=self.average_entry_price,
            mark_price=self.mark_price, isolated_position_margin=self.isolated_position_margin,
            liquidation_bankruptcy_price=self.liquidation_bankruptcy_price,
            liquidated_quantity=self.liquidated_quantity,
        )

    def result(self) -> LedgerResult:
        return LedgerResult(
            initial_balance=self.config.initial_balance,
            final=self.current_snapshot,
            snapshots=tuple(self.snapshots),
            event_ids=tuple(event.event_id for event in self.events),
        )


def replay_ledger(
    config: LedgerConfig,
    events: Sequence[LedgerEvent],
) -> LedgerResult:
    """Replay ordered ledger events and return a reconciled snapshot per event.

    Events with equal timestamps are processed in the supplied order. A
    funding settlement may share a boundary timestamp with fills or liquidation
    settlement only when it is ordered before them. This models the approved
    convention: settle funding on the pre-boundary position before next-candle
    execution. Other same-timestamp ordering remains guarded below.
    """
    rows = tuple(events)
    event_ids: set[str] = set()
    previous_timestamp = -1
    fill_timestamps: set[int] = set()
    funding_timestamps: set[int] = set()
    liquidation_timestamps: set[int] = set()
    funding_indices: dict[int, list[int]] = {}
    post_funding_indices: dict[int, list[int]] = {}

    for index, event in enumerate(rows):
        if not event.event_id or event.event_id in event_ids:
            raise ValueError("event_id values must be non-empty and unique")
        event_ids.add(event.event_id)
        if not isinstance(event.timestamp_ms, int) or event.timestamp_ms < 0:
            raise ValueError("event timestamp must be a non-negative integer")
        if event.timestamp_ms < previous_timestamp:
            raise ValueError("ledger events must be ordered by timestamp")
        previous_timestamp = event.timestamp_ms
        if isinstance(event, FillEvent):
            fill_timestamps.add(event.timestamp_ms)
            post_funding_indices.setdefault(event.timestamp_ms, []).append(index)
        elif isinstance(event, FundingSettlementEvent):
            funding_timestamps.add(event.timestamp_ms)
            funding_indices.setdefault(event.timestamp_ms, []).append(index)
        elif isinstance(event, LiquidationSettlementEvent):
            liquidation_timestamps.add(event.timestamp_ms)
            post_funding_indices.setdefault(event.timestamp_ms, []).append(index)

    for timestamp in funding_timestamps & (fill_timestamps | liquidation_timestamps):
        if max(funding_indices[timestamp]) > min(post_funding_indices[timestamp]):
            raise ValueError(
                "funding settlement must precede fills and liquidation settlement at the same timestamp"
            )
    for timestamp in liquidation_timestamps & fill_timestamps:
        same_timestamp_fills = [
            (index, event)
            for index, event in enumerate(rows)
            if isinstance(event, FillEvent) and event.timestamp_ms == timestamp
        ]
        if any(event.reason not in ("entry", "liquidation_ioc") for _, event in same_timestamp_fills):
            raise ValueError(
                "only candle-open entry fills and liquidation IOC fills may precede "
                "settlement at the same timestamp"
            )
        first_ioc_index = next(
            (index for index, event in same_timestamp_fills
             if event.reason == "liquidation_ioc"),
            len(rows),
        )
        if any(
            event.reason == "entry" and index > first_ioc_index
            for index, event in same_timestamp_fills
        ):
            raise ValueError("entry fills cannot follow liquidation IOC fills at the same timestamp")
        settlement_index = next(
            (index for index, event in enumerate(rows)
             if isinstance(event, LiquidationSettlementEvent)
             and event.timestamp_ms == timestamp),
            len(rows),
        )
        if any(index > settlement_index for index, _ in same_timestamp_fills):
            raise ValueError("fills cannot follow liquidation settlement at the same timestamp")

    realized_pnl = _ZERO
    fees_paid = _ZERO
    funding_cashflow = _ZERO
    external_cashflows = _ZERO
    signed_quantity = _ZERO
    average_entry_price: Decimal | None = None
    mark_price: Decimal | None = None
    mark_timestamp_ms: int | None = None
    isolated_position_margin = _ZERO
    liquidation_bankruptcy_price: Decimal | None = None
    liquidated_quantity = _ZERO
    snapshots: list[LedgerSnapshot] = []

    for event in rows:
        if isinstance(event, MarkPriceEvent):
            price = _decimal(event.mark_price, "mark_price")
            _positive(price, "mark_price")
            if not config.instrument.min_price <= price <= config.instrument.max_price:
                raise ValueError("Mark Price is outside instrument price filters")
            mark_price = price
            mark_timestamp_ms = event.timestamp_ms

        elif isinstance(event, FillEvent):
            if event.side not in ("BUY", "SELL"):
                raise ValueError("fill side must be BUY or SELL")
            if event.reason not in (
                "entry", "exit", "stop", "liquidation", "liquidation_ioc", "other"
            ):
                raise ValueError("unsupported fill reason")
            if mark_price is None or mark_timestamp_ms != event.timestamp_ms:
                raise ValueError("fill requires a Mark Price update at the same timestamp")

            quantity = _decimal(event.quantity, "fill quantity")
            price = _decimal(event.price, "fill price")
            fee = _decimal(event.fee, "fill fee")
            _positive(quantity, "fill quantity")
            _positive(price, "fill price")
            if fee < _ZERO:
                raise ValueError("fill fee cannot be negative")
            if quantity < config.instrument.min_order_qty:
                raise ValueError("fill quantity is below minOrderQty")
            if quantity > config.instrument.max_market_order_qty:
                raise ValueError("fill quantity exceeds maxMktOrderQty")
            if not _is_step_multiple(quantity, config.instrument.qty_step):
                raise ValueError("fill quantity is not aligned to qtyStep")
            if not _is_step_multiple(price, config.instrument.tick_size):
                raise ValueError("fill price is not aligned to tickSize")
            if not config.instrument.min_price <= price <= config.instrument.max_price:
                raise ValueError("fill price is outside instrument price filters")
            if quantity * price < config.instrument.min_notional_value:
                raise ValueError("fill notional is below instrument minNotionalValue")

            delta = quantity if event.side == "BUY" else -quantity
            if signed_quantity == _ZERO:
                signed_quantity = delta
                average_entry_price = price
                isolated_position_margin = quantity * price / config.leverage
            elif (signed_quantity > _ZERO) == (delta > _ZERO):
                assert average_entry_price is not None
                total = abs(signed_quantity) + quantity
                average_entry_price = (
                    abs(signed_quantity) * average_entry_price + quantity * price
                ) / total
                signed_quantity += delta
                isolated_position_margin += quantity * price / config.leverage
            else:
                assert average_entry_price is not None
                old_qty = abs(signed_quantity)
                closed_quantity = min(old_qty, quantity)
                direction = _ONE if signed_quantity > _ZERO else -_ONE
                realized_pnl += closed_quantity * (price - average_entry_price) * direction
                isolated_position_margin *= (old_qty - closed_quantity) / old_qty
                new_quantity = signed_quantity + delta
                if new_quantity == _ZERO:
                    signed_quantity = _ZERO
                    average_entry_price = None
                    isolated_position_margin = _ZERO
                elif (new_quantity > _ZERO) == (signed_quantity > _ZERO):
                    signed_quantity = new_quantity
                else:
                    signed_quantity = new_quantity
                    average_entry_price = price
                    isolated_position_margin = abs(new_quantity) * price / config.leverage

            fees_paid += fee
            wallet_after_fill = (
                config.initial_balance + realized_pnl - fees_paid
                + funding_cashflow + external_cashflows
            )
            if wallet_after_fill < _ZERO:
                raise ValueError("ledger wallet balance became negative")

        elif isinstance(event, FundingSettlementEvent):
            rate = _decimal(event.funding_rate, "funding_rate")
            price = _decimal(event.mark_price, "funding mark_price")
            _positive(price, "funding mark_price")
            if not config.instrument.min_price <= price <= config.instrument.max_price:
                raise ValueError("funding Mark Price is outside instrument price filters")
            # Positive funding: longs pay, shorts receive. Negative funding reverses it.
            cashflow = -signed_quantity * price * rate
            balance_before = (
                config.initial_balance + realized_pnl - fees_paid
                + funding_cashflow + external_cashflows
            )
            if cashflow < _ZERO and signed_quantity != _ZERO:
                required_im = _ZERO
                if average_entry_price is not None:
                    side = "LONG" if signed_quantity > _ZERO else "SHORT"
                    required_im = calculate_isolated_margin(
                        side=side, quantity=abs(signed_quantity),
                        entry_price=average_entry_price, mark_price=price,
                        leverage=config.leverage, tiers=config.risk_tiers,
                        taker_fee_rate=config.taker_fee_rate,
                    ).initial_margin
                free_available = max(
                    _ZERO, balance_before - max(required_im, isolated_position_margin)
                )
                margin_debit = max(_ZERO, -cashflow - free_available)
                if margin_debit > isolated_position_margin:
                    raise ValueError("funding payment exceeds free balance and isolated position margin")
                isolated_position_margin -= margin_debit
            funding_cashflow += cashflow
            mark_price = price
            mark_timestamp_ms = event.timestamp_ms

        elif isinstance(event, LiquidationSettlementEvent):
            if mark_price is None or mark_timestamp_ms != event.timestamp_ms:
                raise ValueError("liquidation settlement requires a Mark Price update at the same timestamp")
            if signed_quantity == _ZERO or average_entry_price is None:
                raise ValueError("liquidation settlement requires an open position")
            price = _decimal(event.bankruptcy_price, "bankruptcy_price")
            _positive(price, "bankruptcy_price")
            if not config.instrument.min_price <= price <= config.instrument.max_price:
                raise ValueError("bankruptcy price is outside instrument price filters")
            if not _is_step_multiple(price, config.instrument.tick_size):
                raise ValueError("bankruptcy price is not aligned to tickSize")
            qty = abs(signed_quantity)
            direction = _ONE if signed_quantity > _ZERO else -_ONE
            realized_pnl += qty * (price - average_entry_price) * direction
            liquidated_quantity += qty
            liquidation_bankruptcy_price = price
            signed_quantity = _ZERO
            average_entry_price = None
            isolated_position_margin = _ZERO

        elif isinstance(event, ExternalCashFlowEvent):
            amount = _decimal(event.amount, "cashflow amount")
            if event.category not in ("deposit", "withdrawal", "liquidation_fee", "other"):
                raise ValueError("unsupported external cashflow category")
            if event.category == "deposit" and amount < _ZERO:
                raise ValueError("deposit amount must be non-negative")
            if event.category in ("withdrawal", "liquidation_fee") and amount > _ZERO:
                raise ValueError(f"{event.category} amount must be non-positive")
            external_cashflows += amount
            wallet_after_cashflow = (
                config.initial_balance + realized_pnl - fees_paid
                + funding_cashflow + external_cashflows
            )
            if wallet_after_cashflow < _ZERO:
                raise ValueError("ledger wallet balance became negative")
            if amount < _ZERO and wallet_after_cashflow < isolated_position_margin:
                raise ValueError("withdrawal would consume isolated position margin")

        snapshots.append(_snapshot(
            config=config,
            timestamp_ms=event.timestamp_ms,
            realized_pnl=realized_pnl,
            fees_paid=fees_paid,
            funding_cashflow=funding_cashflow,
            external_cashflows=external_cashflows,
            signed_quantity=signed_quantity,
            average_entry_price=average_entry_price,
            mark_price=mark_price,
            isolated_position_margin=isolated_position_margin,
            liquidation_bankruptcy_price=liquidation_bankruptcy_price,
            liquidated_quantity=liquidated_quantity,
        ))

    final = snapshots[-1] if snapshots else _snapshot(
        config=config,
        timestamp_ms=None,
        realized_pnl=realized_pnl,
        fees_paid=fees_paid,
        funding_cashflow=funding_cashflow,
        external_cashflows=external_cashflows,
        signed_quantity=signed_quantity,
        average_entry_price=average_entry_price,
        mark_price=mark_price,
        isolated_position_margin=isolated_position_margin,
        liquidation_bankruptcy_price=liquidation_bankruptcy_price,
        liquidated_quantity=liquidated_quantity,
    )
    return LedgerResult(
        initial_balance=config.initial_balance,
        final=final,
        snapshots=tuple(snapshots),
        event_ids=tuple(event.event_id for event in rows),
    )
