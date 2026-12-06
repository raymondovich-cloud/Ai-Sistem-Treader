"""First integrated BTCUSDT entry, margin, liquidation-trigger, and ledger loop.

This is a deterministic research contour, not a complete strategy backtester.
It accepts an explicit entry intent; it does not generate trading signals,
execute exits, or simulate actual exchange liquidation fills.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Sequence

from src.backtesting.bybit_market_data import MarkPriceBar
from src.backtesting.intrabar_liquidation import (
    IntrabarLiquidationTouch,
    detect_intrabar_liquidation,
)
from src.backtesting.isolated_liquidation import (
    LiquidationPriceEstimate,
    calculate_isolated_liquidation_price,
)
from src.backtesting.ledger import (
    FillEvent,
    FundingSettlementEvent,
    LedgerConfig,
    LedgerResult,
    MarkPriceEvent,
    fill_event_from_partial_fill,
    replay_ledger,
)
from src.backtesting.partial_fills import (
    ExecutionMarketBar,
    PartialFillConfig,
    Fill,
    simulate_partial_fills,
)

PositionSide = Literal["LONG", "SHORT"]
SimulationStatus = Literal[
    "filled", "partially_filled", "unfilled", "expired", "liquidation_triggered"
]
_ZERO = Decimal("0")


@dataclass(frozen=True, slots=True)
class EntryIntent:
    """An externally supplied signal decision, timestamped at candle close."""

    signal_candle_open_ms: int
    side: PositionSide
    quantity: Decimal
    stop_distance: Decimal | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.signal_candle_open_ms, int) or self.signal_candle_open_ms < 0:
            raise ValueError("signal candle timestamp must be a non-negative integer")
        if self.side not in ("LONG", "SHORT"):
            raise ValueError("entry side must be LONG or SHORT")
        if not isinstance(self.quantity, Decimal) or not self.quantity.is_finite() or self.quantity <= _ZERO:
            raise ValueError("entry quantity must be a finite positive Decimal")
        if self.stop_distance is not None:
            if (
                not isinstance(self.stop_distance, Decimal)
                or not self.stop_distance.is_finite()
                or self.stop_distance <= _ZERO
            ):
                raise ValueError("entry stop_distance must be a finite positive Decimal")


@dataclass(frozen=True, slots=True)
class IntegratedSimulationConfig:
    interval_ms: int
    partial_fill: PartialFillConfig
    ledger: LedgerConfig

    def __post_init__(self) -> None:
        if not isinstance(self.interval_ms, int) or self.interval_ms <= 0:
            raise ValueError("interval_ms must be a positive integer")


@dataclass(frozen=True, slots=True)
class IntegratedSimulationResult:
    status: SimulationStatus
    side: PositionSide
    requested_quantity: Decimal
    normalized_quantity: Decimal
    filled_quantity: Decimal
    remaining_quantity: Decimal
    fills: tuple[Fill, ...]
    liquidation_price: LiquidationPriceEstimate | None
    liquidation_touch: IntrabarLiquidationTouch | None
    ledger: LedgerResult
    funding_event_ids: tuple[str, ...]


def _validate_market_series(
    *,
    intent: EntryIntent,
    rows: Sequence[ExecutionMarketBar],
    interval_ms: int,
) -> tuple[ExecutionMarketBar, ...]:
    market = tuple(rows)
    if not market:
        raise ValueError("at least one paired execution/Mark Price candle is required")
    if intent.signal_candle_open_ms % interval_ms:
        raise ValueError("signal candle timestamp is not interval-aligned")
    expected = intent.signal_candle_open_ms + interval_ms
    for row in market:
        if not isinstance(row, ExecutionMarketBar):
            raise ValueError("market series must contain ExecutionMarketBar values")
        if row.last_price.timestamp_ms != expected:
            raise ValueError("paired market series must be continuous from the next candle")
        if expected % interval_ms:
            raise ValueError("market candle timestamp is not interval-aligned")
        expected += interval_ms
    return market


def run_integrated_entry_simulation(
    *,
    intent: EntryIntent,
    market_bars: Sequence[ExecutionMarketBar],
    config: IntegratedSimulationConfig,
    funding_events: Sequence[FundingSettlementEvent] = (),
) -> IntegratedSimulationResult:
    """Run one entry order through fills, isolated risk checks, and the ledger.

    Signal candle N is closed before execution begins at N+1 open. Each candle
    is passed separately to the Stage 6 fill primitive so the position can be
    re-valued and checked for liquidation before any later carried slice.
    Mark Price drives margin and liquidation; Last Price drives fills/volume.

    Funding is accepted only as explicit historical settlement events. If a
    liquidation touch and a funding settlement fall in the same OHLC candle,
    the function fails closed because their intrabar order is unknowable.
    """
    rows = _validate_market_series(
        intent=intent, rows=market_bars, interval_ms=config.interval_ms
    )
    funding = tuple(funding_events)
    funding_ids: set[str] = set()
    previous_funding_timestamp = -1
    first_open = rows[0].last_price.timestamp_ms
    final_close = rows[-1].last_price.timestamp_ms + config.interval_ms
    for event in funding:
        if not isinstance(event, FundingSettlementEvent):
            raise ValueError("funding_events must contain FundingSettlementEvent values")
        if not event.event_id or event.event_id in funding_ids:
            raise ValueError("funding event IDs must be non-empty and unique")
        funding_ids.add(event.event_id)
        if event.timestamp_ms <= previous_funding_timestamp:
            raise ValueError("funding events must be strictly ordered and unique")
        if not first_open < event.timestamp_ms <= final_close:
            raise ValueError("funding settlement timestamp is outside the supplied market range")
        previous_funding_timestamp = event.timestamp_ms

    events: list[MarkPriceEvent | FillEvent | FundingSettlementEvent] = []
    fills: list[Fill] = []
    normalized_quantity: Decimal | None = None
    remaining = intent.quantity
    liquidation_estimate: LiquidationPriceEstimate | None = None
    liquidation_touch: IntrabarLiquidationTouch | None = None
    carry_candles_used = 0
    order_cancelled = False
    last_ledger = replay_ledger(config.ledger, ())

    order_side = "BUY" if intent.side == "LONG" else "SELL"

    for row in rows:
        timestamp = row.last_price.timestamp_ms
        bar_end = timestamp + config.interval_ms
        events.append(MarkPriceEvent(
            event_id=f"mark-open-{timestamp}",
            timestamp_ms=timestamp,
            mark_price=row.mark_price.open,
        ))

        can_attempt_fill = remaining > _ZERO and not order_cancelled
        if can_attempt_fill:
            if config.partial_fill.policy == "carry" and carry_candles_used >= config.partial_fill.max_candles:
                order_cancelled = True
            elif config.partial_fill.policy == "cancel" and carry_candles_used >= 1:
                order_cancelled = True
            else:
                fill_result = simulate_partial_fills(
                    order_quantity=remaining,
                    order_side=order_side,
                    order_kind="entry",
                    signal_candle_open_ms=timestamp - config.interval_ms,
                    interval_ms=config.interval_ms,
                    market_bars=(row,),
                    instrument=config.ledger.instrument,
                    config=config.partial_fill,
                )
                carry_candles_used += 1
                if normalized_quantity is None:
                    normalized_quantity = fill_result.normalized_quantity
                remaining = fill_result.remaining_quantity
                for fill in fill_result.fills:
                    fills.append(fill)
                    events.append(fill_event_from_partial_fill(
                        fill,
                        event_id=f"entry-fill-{len(fills)}-{fill.timestamp_ms}",
                        reason="entry",
                    ))
                if config.partial_fill.policy == "cancel" and remaining > _ZERO:
                    order_cancelled = True

        # Replay the open mark before fills at that same timestamp. This also
        # validates the ledger's required Mark Price/fill timestamp pairing.
        last_ledger = replay_ledger(config.ledger, events)
        snapshot = last_ledger.final

        if snapshot.signed_position_quantity != _ZERO:
            assert snapshot.average_entry_price is not None
            assert snapshot.mark_price is not None
            position_side: PositionSide = (
                "LONG" if snapshot.signed_position_quantity > _ZERO else "SHORT"
            )
            liquidation_estimate = calculate_isolated_liquidation_price(
                side=position_side,
                quantity=abs(snapshot.signed_position_quantity),
                entry_price=snapshot.average_entry_price,
                # Use the adverse Mark Price extreme to resolve the current
                # Risk Limit tier for this candle (LONG -> low, SHORT -> high).
                # The ledger itself remains marked at observable open/close prices.
                mark_price=(
                    row.mark_price.low
                    if position_side == "LONG"
                    else row.mark_price.high
                ),
                leverage=config.ledger.leverage,
                tiers=config.ledger.risk_tiers,
            )
            liquidation_touch = detect_intrabar_liquidation(
                bar=row.mark_price,
                side=position_side,
                liquidation_price=liquidation_estimate.liquidation_price,
            )
            if liquidation_touch is not None:
                ambiguous_funding = [
                    item for item in funding if timestamp < item.timestamp_ms <= bar_end
                ]
                if ambiguous_funding:
                    raise ValueError(
                        "funding and intrabar liquidation share a candle; event order is ambiguous"
                    )
                filled = sum((item.quantity for item in fills), _ZERO)
                return IntegratedSimulationResult(
                    status="liquidation_triggered",
                    side=intent.side,
                    requested_quantity=intent.quantity,
                    normalized_quantity=normalized_quantity or _ZERO,
                    filled_quantity=filled,
                    remaining_quantity=remaining,
                    fills=tuple(fills),
                    liquidation_price=liquidation_estimate,
                    liquidation_touch=liquidation_touch,
                    ledger=last_ledger,
                    funding_event_ids=tuple(item.event_id for item in funding if item.timestamp_ms < timestamp),
                )

        # A non-triggered candle is held through its close. Explicit funding
        # settlements are posted in timestamp order; no synthetic funding is made.
        for item in funding:
            if timestamp < item.timestamp_ms <= bar_end:
                if any(fill.timestamp_ms == item.timestamp_ms for fill in fills):
                    raise ValueError(
                        "fill and funding settlement share a timestamp; event order is ambiguous"
                    )
                events.append(item)
        events.append(MarkPriceEvent(
            event_id=f"mark-close-{bar_end}",
            timestamp_ms=bar_end,
            mark_price=row.mark_price.close,
        ))
        last_ledger = replay_ledger(config.ledger, events)

    normalized = normalized_quantity or _ZERO
    filled_total = sum((item.quantity for item in fills), _ZERO)
    if liquidation_touch is not None:
        status: SimulationStatus = "liquidation_triggered"
    elif remaining == _ZERO and normalized > _ZERO:
        status = "filled"
    elif filled_total > _ZERO:
        status = "partially_filled"
    elif order_cancelled:
        status = "unfilled"
    else:
        status = "expired"

    return IntegratedSimulationResult(
        status=status,
        side=intent.side,
        requested_quantity=intent.quantity,
        normalized_quantity=normalized,
        filled_quantity=filled_total,
        remaining_quantity=remaining,
        fills=tuple(fills),
        liquidation_price=liquidation_estimate,
        liquidation_touch=None,
        ledger=last_ledger,
        funding_event_ids=tuple(item.event_id for item in funding),
    )
