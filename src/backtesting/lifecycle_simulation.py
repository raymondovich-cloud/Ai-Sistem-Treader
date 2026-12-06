"""Unified Decimal lifecycle simulation for BTCUSDT linear perpetuals.

The runner composes existing entry, protective-exit and liquidation
primitives under one candle loop. Its ledger is updated incrementally per
event; the batch replay remains an independent verification oracle. It is an
offline OHLC model, not an exchange matching-engine replica.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
from typing import Literal, Mapping, Sequence

from src.backtesting.bybit_market_data import InstrumentMetadata
from src.backtesting.integrated_simulation import EntryIntent
from src.backtesting.intrabar_arbitration import (
    IntrabarArbitrationPolicy,
    IntrabarArbitrationResult,
    arbitrate_intrabar_events,
)
from src.backtesting.ledger import (
    FundingSettlementEvent,
    LedgerConfig,
    LedgerEvent,
    LedgerResult,
    LiquidationSettlementEvent,
    MarkPriceEvent,
    fill_event_from_partial_fill,
    LedgerReplaySession,
    LedgerSnapshot,
)
from src.backtesting.liquidation_execution import (
    LiquidationExecutionConfig,
    LiquidationExecutionResult,
    calculate_adjusted_isolated_liquidation_price,
    simulate_liquidation_execution,
)
from src.backtesting.partial_fills import (
    ExecutionMarketBar,
    Fill,
    PartialFillConfig,
    simulate_partial_fills,
)
from src.backtesting.protective_exits import (
    ExitReason,
    ProtectiveExitConfig,
    ProtectiveExitState,
    simulate_protective_exit_candle,
)

PositionSide = Literal["LONG", "SHORT"]
LifecycleStatus = Literal["unfilled", "expired", "open_at_end", "closed", "liquidated"]
EntryOrderStatus = Literal["pending", "filled", "cancelled", "expired"]
LifecycleState = Literal[
    "ENTRY_PENDING", "POSITION_OPEN", "PROTECTIVE_EXIT_PENDING",
    "LIQUIDATION_REDUCTION", "OPEN_AT_END", "UNFILLED", "EXPIRED",
    "CLOSED", "LIQUIDATED",
]
Resolution = Literal["coarse_ohlc", "one_minute"]
_ZERO = Decimal("0")


@dataclass(frozen=True, slots=True)
class LifecycleTransition:
    timestamp_ms: int
    from_state: LifecycleState
    to_state: LifecycleState
    cause: str


@dataclass(frozen=True, slots=True)
class UnifiedLifecycleResult:
    status: LifecycleStatus
    entry_order_status: EntryOrderStatus
    side: PositionSide
    requested_entry_quantity: Decimal
    normalized_entry_quantity: Decimal
    filled_entry_quantity: Decimal
    unfilled_entry_quantity: Decimal
    entry_fills: tuple[Fill, ...]
    protective_reason: ExitReason | None
    protective_fills: tuple[Fill, ...]
    terminal_close_fill: Fill | None
    protective_state: ProtectiveExitState
    liquidation_results: tuple[LiquidationExecutionResult, ...]
    funding_event_ids: tuple[str, ...]
    arbitration_results: tuple[IntrabarArbitrationResult, ...]
    resolution: Resolution
    final_position_quantity: Decimal
    ledger: LedgerResult
    transitions: tuple[LifecycleTransition, ...]



@dataclass(frozen=True, slots=True)
class ValidatedExecutionMarketSeries(Sequence[ExecutionMarketBar]):
    """Immutable paired market series validated once for repeated lifecycle runs."""

    _rows: tuple[ExecutionMarketBar, ...]
    interval_ms: int

    def __init__(self, rows: Sequence[ExecutionMarketBar], interval_ms: int) -> None:
        if isinstance(interval_ms, bool) or not isinstance(interval_ms, int) or interval_ms <= 0:
            raise ValueError("interval_ms must be a positive integer")
        values = tuple(rows)
        if not values:
            raise ValueError("validated market series cannot be empty")
        expected: int | None = None
        for row in values:
            if not isinstance(row, ExecutionMarketBar):
                raise ValueError("market series must contain ExecutionMarketBar values")
            timestamp = row.last_price.timestamp_ms
            if timestamp % interval_ms:
                raise ValueError("market candle timestamp is not interval-aligned")
            if expected is not None and timestamp != expected:
                raise ValueError("market series must be continuous and strictly ordered")
            expected = timestamp + interval_ms
        object.__setattr__(self, "_rows", values)
        object.__setattr__(self, "interval_ms", interval_ms)

    def __len__(self) -> int:
        return len(self._rows)

    def __getitem__(self, index: int | slice):
        return self._rows[index]


class _FundingEventWindow(Sequence[FundingSettlementEvent]):
    """Zero-copy window over a previously validated ordered funding series."""

    def __init__(
        self,
        source: tuple[FundingSettlementEvent, ...],
        start_index: int,
        end_index: int,
    ) -> None:
        self._source = source
        self._start_index = start_index
        self._end_index = end_index

    def __len__(self) -> int:
        return self._end_index - self._start_index

    def __getitem__(self, index: int | slice):
        if isinstance(index, slice):
            start, stop, step = index.indices(len(self))
            return tuple(
                self._source[self._start_index + item]
                for item in range(start, stop, step)
            )
        if isinstance(index, bool) or not isinstance(index, int):
            raise TypeError("funding event index must be an integer or slice")
        normalized = index + len(self) if index < 0 else index
        if not 0 <= normalized < len(self):
            raise IndexError("funding event index out of range")
        return self._source[self._start_index + normalized]


@dataclass(frozen=True, slots=True)
class ValidatedFundingSeries(Sequence[FundingSettlementEvent]):
    """Immutable ordered funding events validated once for repeated simulations."""

    _events: tuple[FundingSettlementEvent, ...]
    _timestamps: tuple[int, ...]

    def __init__(self, events: Sequence[FundingSettlementEvent]) -> None:
        rows = tuple(events)
        previous = -1
        identifiers: set[str] = set()
        for event in rows:
            if not isinstance(event, FundingSettlementEvent):
                raise ValueError("funding_events must contain FundingSettlementEvent values")
            if (
                not isinstance(event.event_id, str)
                or not event.event_id
                or event.event_id in identifiers
            ):
                raise ValueError("funding event IDs must be non-empty and unique")
            if (
                isinstance(event.timestamp_ms, bool)
                or not isinstance(event.timestamp_ms, int)
                or event.timestamp_ms <= previous
            ):
                raise ValueError("funding events must be strictly ordered by timestamp")
            identifiers.add(event.event_id)
            previous = event.timestamp_ms
        object.__setattr__(self, "_events", rows)
        object.__setattr__(self, "_timestamps", tuple(item.timestamp_ms for item in rows))

    def __len__(self) -> int:
        return len(self._events)

    def __getitem__(self, index: int | slice):
        return self._events[index]

    def window(self, *, first_open_ms: int, final_close_ms: int) -> _FundingEventWindow:
        start = bisect_left(self._timestamps, first_open_ms)
        end = bisect_right(self._timestamps, final_close_ms)
        return _FundingEventWindow(self._events, start, end)


class _MarketBarWindow(Sequence[ExecutionMarketBar]):
    """Zero-copy sequence view beginning at a selected execution candle."""

    def __init__(self, source: Sequence[ExecutionMarketBar], start_index: int) -> None:
        self._source = source
        self._start_index = start_index

    def __len__(self) -> int:
        return len(self._source) - self._start_index

    def __getitem__(self, index: int | slice):
        if isinstance(index, slice):
            start, stop, step = index.indices(len(self))
            return tuple(self._source[self._start_index + item] for item in range(start, stop, step))
        if isinstance(index, bool) or not isinstance(index, int):
            raise TypeError("market bar index must be an integer or slice")
        normalized = index + len(self) if index < 0 else index
        if not 0 <= normalized < len(self):
            raise IndexError("market bar index out of range")
        return self._source[self._start_index + normalized]


def _validate_market_series(
    intent: EntryIntent,
    market_bars: Sequence[ExecutionMarketBar],
    interval_ms: int,
    start_index: int = 0,
) -> Sequence[ExecutionMarketBar]:
    if not isinstance(interval_ms, int) or interval_ms <= 0:
        raise ValueError("interval_ms must be a positive integer")
    if not market_bars:
        raise ValueError("at least one paired execution/Mark Price candle is required")
    if isinstance(start_index, bool) or not isinstance(start_index, int) or not 0 <= start_index < len(market_bars):
        raise ValueError("market_bars_start_index is outside the supplied market series")
    if intent.signal_candle_open_ms % interval_ms:
        raise ValueError("signal candle timestamp is not interval-aligned")
    expected = intent.signal_candle_open_ms + interval_ms
    if isinstance(market_bars, ValidatedExecutionMarketSeries):
        if market_bars.interval_ms != interval_ms:
            raise ValueError("validated market series interval differs from lifecycle interval")
        rows: Sequence[ExecutionMarketBar] = _MarketBarWindow(market_bars, start_index)
        if rows[0].last_price.timestamp_ms != expected:
            raise ValueError("validated market window does not begin at the next candle")
        return rows
    rows = market_bars if start_index == 0 else _MarketBarWindow(market_bars, start_index)
    for row in rows:
        if not isinstance(row, ExecutionMarketBar):
            raise ValueError("market_bars must contain ExecutionMarketBar values")
        if row.last_price.timestamp_ms != expected:
            raise ValueError("market candles must be continuous from the next candle")
        if expected % interval_ms:
            raise ValueError("market candle timestamp is not interval-aligned")
        expected += interval_ms
    return rows


def _validate_funding(
    funding_events: Sequence[FundingSettlementEvent],
    *,
    first_open_ms: int,
    final_close_ms: int,
    interval_ms: int,
) -> tuple[FundingSettlementEvent, ...]:
    if isinstance(funding_events, ValidatedFundingSeries):
        return funding_events.window(
            first_open_ms=first_open_ms,
            final_close_ms=final_close_ms,
        )
    rows = tuple(funding_events)
    previous = -1
    identifiers: set[str] = set()
    for event in rows:
        if not isinstance(event, FundingSettlementEvent):
            raise ValueError("funding_events must contain FundingSettlementEvent values")
        if not event.event_id or event.event_id in identifiers:
            raise ValueError("funding event IDs must be non-empty and unique")
        if not isinstance(event.timestamp_ms, int) or event.timestamp_ms <= previous:
            raise ValueError("funding events must be strictly ordered by timestamp")
        if not first_open_ms <= event.timestamp_ms <= final_close_ms:
            raise ValueError("funding settlement timestamp is outside the market range")
        if event.timestamp_ms % interval_ms:
            raise ValueError("funding settlement timestamp is not aligned to candle boundary")
        identifiers.add(event.event_id)
        previous = event.timestamp_ms
    return rows


def _assert_ledger_invariants(
    initial_balance: Decimal,
    snapshots: Sequence[LedgerSnapshot],
    *,
    start_index: int = 0,
) -> None:
    for snapshot in snapshots[start_index:]:
        if snapshot.equity != snapshot.balance + snapshot.unrealized_pnl:
            raise ValueError("ledger invariant failed: equity != balance + unrealized PnL")
        expected_balance = (
            initial_balance + snapshot.realized_pnl - snapshot.fees_paid
            + snapshot.funding_cashflow + snapshot.external_cashflows
        )
        if snapshot.balance != expected_balance:
            raise ValueError("ledger invariant failed: balance postings do not reconcile")
        if snapshot.isolated_position_margin < _ZERO:
            raise ValueError("ledger invariant failed: isolated margin is negative")
        if snapshot.signed_position_quantity == _ZERO:
            if snapshot.average_entry_price is not None or snapshot.position_side is not None:
                raise ValueError("ledger invariant failed: flat position retains entry state")
        elif (
            snapshot.average_entry_price is None
            or snapshot.average_entry_price <= _ZERO
            or snapshot.position_side
            != ("LONG" if snapshot.signed_position_quantity > _ZERO else "SHORT")
        ):
            raise ValueError("ledger invariant failed: position side/entry state mismatch")


def _funding_in_bucket(
    funding: Sequence[FundingSettlementEvent],
    start_ms: int,
    end_ms: int,
) -> tuple[FundingSettlementEvent, ...]:
    start_index = bisect_right(funding, start_ms, key=lambda item: item.timestamp_ms)
    end_index = bisect_right(funding, end_ms, key=lambda item: item.timestamp_ms)
    return tuple(funding[start_index:end_index])


def _funding_at_timestamp(
    funding: Sequence[FundingSettlementEvent],
    timestamp_ms: int,
) -> tuple[FundingSettlementEvent, ...]:
    start_index = bisect_left(funding, timestamp_ms, key=lambda item: item.timestamp_ms)
    end_index = bisect_right(funding, timestamp_ms, key=lambda item: item.timestamp_ms)
    return tuple(funding[start_index:end_index])


def _selected_protective_config(
    protective: ProtectiveExitConfig,
    reason: ExitReason,
) -> ProtectiveExitConfig:
    if reason == "stop_loss":
        return ProtectiveExitConfig(
            stop_loss_price=protective.stop_loss_price,
            stop_loss_source=protective.stop_loss_source,
        )
    return ProtectiveExitConfig(
        take_profit_price=protective.take_profit_price,
        take_profit_source=protective.take_profit_source,
    )



def _dynamic_take_profit_config(
    *,
    protective: ProtectiveExitConfig,
    side: PositionSide,
    average_entry_price: Decimal,
    instrument: InstrumentMetadata,
    risk_multiple: Decimal | None,
    stop_distance: Decimal | None = None,
) -> ProtectiveExitConfig:
    stop = protective.stop_loss_price
    stop_source = protective.stop_loss_source
    if stop_distance is not None:
        if not isinstance(stop_distance, Decimal) or not stop_distance.is_finite() or stop_distance <= _ZERO:
            raise ValueError("dynamic Stop Loss distance must be a finite positive Decimal")
        if stop is not None:
            raise ValueError("dynamic and static Stop Loss cannot be configured together")
        raw_stop = (
            average_entry_price - stop_distance
            if side == "LONG"
            else average_entry_price + stop_distance
        )
        stop_rounding = ROUND_FLOOR if side == "LONG" else ROUND_CEILING
        stop = (
            (raw_stop / instrument.tick_size).to_integral_value(rounding=stop_rounding)
            * instrument.tick_size
        )
        stop_source = "last_price"
        if not instrument.min_price <= stop <= instrument.max_price:
            raise ValueError("dynamic Stop Loss is outside instrument price filters")
        if (side == "LONG" and stop >= average_entry_price) or (
            side == "SHORT" and stop <= average_entry_price
        ):
            raise ValueError("dynamic Stop Loss is not protective against the average entry price")

    if risk_multiple is None:
        return ProtectiveExitConfig(
            stop_loss_price=stop,
            stop_loss_source=stop_source,
            take_profit_price=protective.take_profit_price,
            take_profit_source=protective.take_profit_source,
            allow_empty=stop is None and protective.take_profit_price is None,
        )
    if stop is None or stop_source is None:
        raise ValueError("dynamic R-multiple target requires a configured or dynamic Stop Loss")
    risk_distance = (
        average_entry_price - stop if side == "LONG" else stop - average_entry_price
    )
    if risk_distance <= _ZERO:
        raise ValueError("actual average entry fill makes the Stop Loss non-protective")
    raw_target = (
        average_entry_price + risk_distance * risk_multiple
        if side == "LONG"
        else average_entry_price - risk_distance * risk_multiple
    )
    target_rounding = ROUND_CEILING if side == "LONG" else ROUND_FLOOR
    target = (
        (raw_target / instrument.tick_size).to_integral_value(rounding=target_rounding)
        * instrument.tick_size
    )
    if not instrument.min_price <= target <= instrument.max_price:
        raise ValueError("dynamic Take Profit is outside instrument price filters")
    if (side == "LONG" and target <= average_entry_price) or (
        side == "SHORT" and target >= average_entry_price
    ):
        raise ValueError("dynamic Take Profit is not beyond the average entry price")
    return ProtectiveExitConfig(
        stop_loss_price=stop,
        stop_loss_source=stop_source,
        take_profit_price=target,
        take_profit_source="last_price",
        allow_empty=False,
    )


def run_unified_lifecycle_simulation(
    *,
    intent: EntryIntent,
    market_bars: Sequence[ExecutionMarketBar],
    interval_ms: int,
    ledger_config: LedgerConfig,
    partial_fill: PartialFillConfig,
    protective: ProtectiveExitConfig,
    liquidation: LiquidationExecutionConfig,
    take_profit_r_multiple: Decimal | None = None,
    close_at_end: bool = False,
    market_bars_start_index: int = 0,
    prior_mark_price_close: Decimal | None = None,
    arbitration_policy: IntrabarArbitrationPolicy = IntrabarArbitrationPolicy(),
    funding_events: Sequence[FundingSettlementEvent] = (),
    one_minute_bars_by_timestamp: Mapping[int, Sequence[ExecutionMarketBar]] | None = None,
) -> UnifiedLifecycleResult:
    """Run one entry-to-terminal-state lifecycle with a single ordered ledger.

    Signal candle N may only fill from N+1. Mark Price drives risk checks;
    Last Price drives simulated fills and volume. If supplied, complete 1m
    refinements are validated against every parent candle before being used.
    """
    parents = _validate_market_series(
        intent, market_bars, interval_ms, market_bars_start_index,
    )
    if intent.stop_distance is not None and protective.stop_loss_price is not None:
        raise ValueError("dynamic and static Stop Loss cannot be configured together")
    if take_profit_r_multiple is not None:
        if not isinstance(take_profit_r_multiple, Decimal) or not take_profit_r_multiple.is_finite() or take_profit_r_multiple <= _ZERO:
            raise ValueError("take_profit_r_multiple must be a finite positive Decimal")
        if protective.take_profit_price is not None:
            raise ValueError("dynamic and static Take Profit cannot be configured together")
        if protective.stop_loss_price is None and intent.stop_distance is None:
            raise ValueError("dynamic Take Profit requires a static or dynamic Stop Loss")
    if (
        protective.stop_loss_price is None
        and protective.take_profit_price is None
        and intent.stop_distance is None
        and take_profit_r_multiple is None
    ):
        raise ValueError("lifecycle requires at least one static or dynamic protective exit")
    if not isinstance(close_at_end, bool):
        raise ValueError("close_at_end must be a boolean")
    if partial_fill.fee_rate != ledger_config.taker_fee_rate:
        raise ValueError("entry/protective fee_rate must match ledger taker_fee_rate")

    minute_map = one_minute_bars_by_timestamp
    if minute_map is not None:
        expected_keys = {row.last_price.timestamp_ms for row in parents}
        if set(minute_map) != expected_keys:
            raise ValueError("1m mapping must cover every parent candle exactly")
        for parent in parents:
            # Validate every refinement before simulation. Minute data refines
            # event ordering only; fills and carry limits remain parent-candle
            # based so max_candles keeps its declared interval semantics.
            arbitrate_intrabar_events(
                side=intent.side,
                market_bar=parent,
                protective=None,
                liquidation_price=None,
                interval_ms=interval_ms,
                policy=arbitration_policy,
                one_minute_bars=minute_map[parent.last_price.timestamp_ms],
            )
    rows = parents
    candle_interval_ms = interval_ms
    resolution: Resolution = (
        "one_minute" if minute_map is not None or interval_ms == 60_000
        else "coarse_ohlc"
    )

    first_open = parents[0].last_price.timestamp_ms
    final_close = parents[-1].last_price.timestamp_ms + interval_ms
    funding = (
        funding_events.window(first_open_ms=first_open, final_close_ms=final_close)
        if isinstance(funding_events, ValidatedFundingSeries)
        else _validate_funding(
            funding_events, first_open_ms=first_open, final_close_ms=final_close,
            interval_ms=candle_interval_ms,
        )
    )
    for funding_event in funding:
        if funding_event.timestamp_ms % candle_interval_ms:
            raise ValueError(
                "funding settlement timestamp is not aligned to candle boundary"
            )
    first_open_funding = _funding_at_timestamp(funding, first_open)
    if first_open_funding and prior_mark_price_close is None:
        raise ValueError(
            "funding at the first lifecycle open requires the preceding candle Mark Price close"
        )
    if prior_mark_price_close is not None:
        if (
            not isinstance(prior_mark_price_close, Decimal)
            or not prior_mark_price_close.is_finite()
            or prior_mark_price_close <= _ZERO
            or not ledger_config.instrument.min_price
            <= prior_mark_price_close
            <= ledger_config.instrument.max_price
        ):
            raise ValueError("prior_mark_price_close must be a valid instrument Decimal price")

    events: list[LedgerEvent] = []
    ledger_session = LedgerReplaySession(ledger_config)
    ledger_snapshot = ledger_session.current_snapshot

    def append_event(event: LedgerEvent) -> None:
        ledger_session.append(event)
        events.append(event)
    entry_fills: list[Fill] = []
    protective_fills: list[Fill] = []
    terminal_close_fill: Fill | None = None
    liquidation_results: list[LiquidationExecutionResult] = []
    arbitration_results: list[IntrabarArbitrationResult] = []
    processed_funding: list[str] = []
    processed_funding_ids: set[str] = set()
    transitions: list[LifecycleTransition] = []
    lifecycle_state: LifecycleState = "ENTRY_PENDING"
    protective_state = ProtectiveExitState()
    protective_reason: ExitReason | None = None
    protective_disabled = False
    entry_remaining = intent.quantity
    normalized_quantity: Decimal | None = None
    entry_candles_used = 0
    entry_cancelled = False
    entry_expired = False
    terminal_status: LifecycleStatus | None = None

    def transition(timestamp_ms: int, new_state: LifecycleState, cause: str) -> None:
        nonlocal lifecycle_state
        if new_state == lifecycle_state:
            return
        transitions.append(LifecycleTransition(
            timestamp_ms, lifecycle_state, new_state, cause
        ))
        lifecycle_state = new_state

    validated_snapshot_count = 0

    def refresh_ledger() -> LedgerSnapshot:
        nonlocal validated_snapshot_count
        _assert_ledger_invariants(
            ledger_config.initial_balance,
            ledger_session.snapshots,
            start_index=validated_snapshot_count,
        )
        validated_snapshot_count = len(ledger_session.snapshots)
        return ledger_session.current_snapshot

    def append_funding_events(
        funding_events_to_append: Sequence[FundingSettlementEvent],
    ) -> None:
        for funding_event in funding_events_to_append:
            if funding_event.event_id in processed_funding_ids:
                continue
            append_event(funding_event)
            processed_funding.append(funding_event.event_id)
            processed_funding_ids.add(funding_event.event_id)

    def append_candle_close_and_funding(
        candle_open_ms: int,
        candle_close_ms: int,
        mark_close: Decimal,
    ) -> None:
        # The previous candle's close observation precedes its boundary
        # settlement. Funding then sets Mark Price to the exact settlement
        # Mark Price, before the next candle's open/fills at this timestamp.
        append_event(MarkPriceEvent(
            event_id=f"lifecycle-mark-close-{candle_close_ms}",
            timestamp_ms=candle_close_ms,
            mark_price=mark_close,
        ))
        append_funding_events(
            _funding_in_bucket(funding, candle_open_ms, candle_close_ms)
        )

    for row in rows:
        timestamp = row.last_price.timestamp_ms
        candle_end = timestamp + candle_interval_ms
        # Boundary funding is ordered between the preceding candle's
        # Mark Price close and this candle's Mark Price open/fills. A lifecycle
        # slice may begin at the first execution candle, so the caller supplies
        # the actual preceding close when funding exists at that first open.
        if timestamp == first_open and first_open_funding:
            if prior_mark_price_close is None:
                raise ValueError("missing preceding Mark Price close for first-open funding")
            append_event(MarkPriceEvent(
                event_id=f"lifecycle-prior-mark-close-{timestamp}",
                timestamp_ms=timestamp,
                mark_price=prior_mark_price_close,
            ))
        # Later boundaries were already posted by the preceding candle's
        # close handler; this idempotent call also covers the first open.
        append_funding_events(_funding_at_timestamp(funding, timestamp))
        append_event(MarkPriceEvent(
            event_id=f"lifecycle-mark-open-{timestamp}",
            timestamp_ms=timestamp,
            mark_price=row.mark_price.open,
        ))

        # Entry slices are attempted only while the entry order remains active.
        if (
            entry_remaining > _ZERO
            and not entry_cancelled
            and not entry_expired
            and not protective_state.active
            and terminal_status is None
        ):
            max_attempts = partial_fill.max_candles if partial_fill.policy == "carry" else 1
            if entry_candles_used >= max_attempts:
                entry_expired = True
            else:
                instrument = ledger_config.instrument
                if entry_candles_used > 0 and entry_remaining < instrument.min_order_qty:
                    entry_cancelled = True
                else:
                    fill_result = simulate_partial_fills(
                        order_quantity=entry_remaining,
                        order_side="BUY" if intent.side == "LONG" else "SELL",
                        order_kind="entry",
                        signal_candle_open_ms=timestamp - candle_interval_ms,
                        interval_ms=candle_interval_ms,
                        market_bars=(row,),
                        instrument=instrument,
                        config=partial_fill,
                    )
                    entry_candles_used += 1
                    if normalized_quantity is None:
                        normalized_quantity = fill_result.normalized_quantity
                    entry_remaining = fill_result.remaining_quantity
                    for index, fill in enumerate(fill_result.fills, start=1):
                        entry_fills.append(fill)
                        append_event(fill_event_from_partial_fill(
                            fill,
                            event_id=f"lifecycle-entry-{timestamp}-{entry_candles_used}-{index}",
                            reason="entry",
                        ))
                    if entry_remaining == _ZERO:
                        entry_cancelled = False
                    elif partial_fill.policy == "cancel" or fill_result.status == "cancelled":
                        entry_cancelled = True
                    elif entry_candles_used >= max_attempts:
                        entry_expired = True

        ledger_snapshot = refresh_ledger()
        snapshot = ledger_snapshot
        if (
            snapshot.signed_position_quantity == _ZERO
            and entry_remaining > _ZERO
            and (entry_cancelled or entry_expired)
        ):
            # A flat, cancelled/expired entry has no remaining lifecycle.
            # Stop at the order's expiry boundary so a later sampled candidate
            # never follows market events that were consumed only by this idle order.
            append_candle_close_and_funding(timestamp, candle_end, row.mark_price.close)
            ledger_snapshot = refresh_ledger()
            if entry_cancelled:
                terminal_status = "unfilled"
                transition(candle_end, "UNFILLED", "entry_order_cancelled_without_position")
            else:
                terminal_status = "expired"
                transition(candle_end, "EXPIRED", "entry_order_expired_without_position")
            break
        if snapshot.signed_position_quantity != _ZERO and lifecycle_state == "ENTRY_PENDING":
            transition(timestamp, "POSITION_OPEN", "first_entry_fill")

        if snapshot.signed_position_quantity != _ZERO:
            if snapshot.position_side != intent.side:
                raise ValueError("lifecycle invariant failed: position side changed")
            quantity = abs(snapshot.signed_position_quantity)
            if snapshot.average_entry_price is None:
                raise ValueError("open position is missing average entry price")
            adverse_mark = (
                row.mark_price.low if intent.side == "LONG" else row.mark_price.high
            )
            effective_protective = _dynamic_take_profit_config(
                protective=protective,
                side=intent.side,
                average_entry_price=snapshot.average_entry_price,
                instrument=ledger_config.instrument,
                risk_multiple=take_profit_r_multiple,
                stop_distance=intent.stop_distance,
            )
            adjusted = calculate_adjusted_isolated_liquidation_price(
                side=intent.side,
                quantity=quantity,
                entry_price=snapshot.average_entry_price,
                allocated_margin=snapshot.isolated_position_margin,
                mark_price=adverse_mark,
                tiers=ledger_config.risk_tiers,
            )
            arbitration = arbitrate_intrabar_events(
                side=intent.side,
                market_bar=row,
                protective=(
                    None if protective_disabled or protective_state.active else effective_protective
                ),
                liquidation_price=adjusted.liquidation_price,
                interval_ms=candle_interval_ms,
                policy=arbitration_policy,
                one_minute_bars=(
                    minute_map[row.last_price.timestamp_ms]
                    if minute_map is not None else None
                ),
            )
            arbitration_results.append(arbitration)

            if arbitration.winner == "liquidation":
                entry_cancelled = entry_remaining > _ZERO and not entry_expired
                transition(timestamp, "LIQUIDATION_REDUCTION", "mark_price_liquidation_trigger")
                liquidation_result = simulate_liquidation_execution(
                    side=intent.side,
                    market_bar=row,
                    ledger_config=ledger_config,
                    prior_events=events,
                    execution_config=liquidation,
                )
                liquidation_results.append(liquidation_result)
                append_event(MarkPriceEvent(
                    event_id=f"liquidation-mark-{timestamp}",
                    timestamp_ms=timestamp,
                    mark_price=adverse_mark,
                ))
                for fill in liquidation_result.fills:
                    append_event(fill_event_from_partial_fill(
                        fill,
                        event_id=f"liquidation-ioc-{timestamp}",
                        reason="liquidation_ioc",
                    ))
                if liquidation_result.status == "liquidated":
                    if liquidation_result.bankruptcy_price is None:
                        raise ValueError("liquidation takeover is missing Bankruptcy Price")
                    append_event(LiquidationSettlementEvent(
                        event_id=f"liquidation-takeover-{timestamp}",
                        timestamp_ms=timestamp,
                        bankruptcy_price=liquidation_result.bankruptcy_price,
                    ))
                    terminal_status = "liquidated"
                    transition(timestamp, "LIQUIDATED", "bankruptcy_price_takeover")
                elif liquidation_result.remaining_quantity == _ZERO:
                    terminal_status = "closed"
                    transition(timestamp, "CLOSED", "liquidation_ioc_closed_position")
                else:
                    resumed_state: LifecycleState = (
                        "PROTECTIVE_EXIT_PENDING"
                        if protective_state.active and not protective_disabled
                        else "POSITION_OPEN"
                    )
                    transition(timestamp, resumed_state, "liquidation_ioc_restored_threshold")
                append_candle_close_and_funding(timestamp, candle_end, row.mark_price.close)
                ledger_snapshot = refresh_ledger()
                if terminal_status is not None:
                    break
                # A liquidation-winning candle cannot also execute SL/TP.
                # Boundary funding is posted after this candle's liquidation events.
                continue

            protective_triggered = arbitration.winner in ("stop_loss", "take_profit")
            if protective_triggered:
                entry_cancelled = entry_remaining > _ZERO and not entry_expired
                protective_reason = arbitration.winner
                transition(timestamp, "PROTECTIVE_EXIT_PENDING", arbitration.winner)

            if protective_state.active or protective_triggered:
                selected = (
                    _selected_protective_config(effective_protective, protective_reason)
                    if protective_triggered and protective_reason is not None
                    else protective
                )
                exit_result = simulate_protective_exit_candle(
                    side=intent.side,
                    open_position_quantity=quantity,
                    market_bar=row,
                    protective=selected,
                    partial_fill=partial_fill,
                    instrument=ledger_config.instrument,
                    state=protective_state,
                )
                for index, fill in enumerate(exit_result.fills, start=1):
                    protective_fills.append(fill)
                    append_event(fill_event_from_partial_fill(
                        fill,
                        event_id=f"lifecycle-protective-{timestamp}-{index}",
                        reason="stop" if exit_result.reason == "stop_loss" else "exit",
                    ))
                protective_state = exit_result.state
                if exit_result.status in ("cancelled", "expired"):
                    protective_disabled = True
                append_candle_close_and_funding(timestamp, candle_end, row.mark_price.close)
                ledger_snapshot = refresh_ledger()
                if ledger_snapshot.signed_position_quantity == _ZERO:
                    terminal_status = "closed"
                    transition(timestamp, "CLOSED", "protective_exit_filled")
                    break
                if protective_disabled:
                    # The protective order has ended; continue risk monitoring only.
                    transition(candle_end, "POSITION_OPEN", "protective_order_ended_with_residual_position")
                continue

        # Boundary funding is posted after this candle's intrabar events. A flat
        # account posts zero cashflow; the next candle's fills at this same
        # timestamp are replayed after the settlement.
        append_candle_close_and_funding(timestamp, candle_end, row.mark_price.close)
        ledger_snapshot = refresh_ledger()

    if close_at_end and terminal_status is None and ledger_snapshot.signed_position_quantity != _ZERO:
        # Stage 9.3 synthetic terminal accounting: close the full residual at
        # the last closed Last Price close, one millisecond after the window
        # boundary so any funding settlement exactly at that boundary posts first.
        if partial_fill.fixed_impact_bps is None:
            raise ValueError("synthetic end-of-data close requires fixed_impact_bps")
        quantity = abs(ledger_snapshot.signed_position_quantity)
        order_side = "SELL" if intent.side == "LONG" else "BUY"
        reference = parents[-1].last_price.close
        impact_bps = partial_fill.fixed_impact_bps
        slippage_bps = partial_fill.fixed_spread_bps + impact_bps
        slippage_fraction = slippage_bps / Decimal("10000")
        raw_price = reference * (
            Decimal("1") - slippage_fraction
            if order_side == "SELL"
            else Decimal("1") + slippage_fraction
        )
        if raw_price <= _ZERO:
            raise ValueError("synthetic end-of-data close produced a non-positive price")
        rounding = ROUND_FLOOR if order_side == "SELL" else ROUND_CEILING
        execution_price = (
            (raw_price / ledger_config.instrument.tick_size).to_integral_value(rounding=rounding)
            * ledger_config.instrument.tick_size
        )
        if not ledger_config.instrument.min_price <= execution_price <= ledger_config.instrument.max_price:
            raise ValueError("synthetic end-of-data fill is outside instrument price filters")
        fee = quantity * execution_price * partial_fill.fee_rate
        terminal_close_fill = Fill(
            timestamp_ms=final_close + 1,
            order_side=order_side,
            quantity=quantity,
            reference_open=reference,
            execution_price=execution_price,
            participation_rate=Decimal("0"),
            slippage_bps=slippage_bps,
            fee=fee,
            spread_bps=partial_fill.fixed_spread_bps,
            impact_bps=impact_bps,
        )
        # Carry the final observed Mark Price close to the synthetic terminal
        # timestamp; the ledger requires a Mark Price observation for every fill.
        append_event(MarkPriceEvent(
            event_id=f"lifecycle-end-of-data-mark-{final_close + 1}",
            timestamp_ms=final_close + 1,
            mark_price=parents[-1].mark_price.close,
        ))
        append_event(fill_event_from_partial_fill(
            terminal_close_fill,
            event_id=f"lifecycle-end-of-data-close-{final_close + 1}",
            reason="exit",
        ))
        if entry_remaining > _ZERO and not entry_expired:
            entry_cancelled = True
        ledger_snapshot = refresh_ledger()
        if ledger_snapshot.signed_position_quantity != _ZERO:
            raise ValueError("synthetic end-of-data close did not flatten the position")
        terminal_status = "closed"
        transition(final_close + 1, "CLOSED", "synthetic_end_of_data_close")

    if terminal_status is None:
        if ledger_snapshot.signed_position_quantity != _ZERO:
            terminal_status = "open_at_end"
            transition(final_close, "OPEN_AT_END", "market_data_exhausted_with_open_position")
        elif sum((fill.quantity for fill in entry_fills), _ZERO) == _ZERO:
            if entry_cancelled:
                terminal_status = "unfilled"
                transition(final_close, "UNFILLED", "entry_order_cancelled_without_fill")
            else:
                terminal_status = "expired"
                transition(final_close, "EXPIRED", "market_data_exhausted_without_entry_fill")
        else:
            terminal_status = "closed"
            transition(final_close, "CLOSED", "position_flat_at_end")

    if entry_remaining == _ZERO:
        entry_order_status: EntryOrderStatus = "filled"
    elif entry_cancelled:
        entry_order_status = "cancelled"
    elif entry_expired or terminal_status in ("open_at_end", "expired"):
        entry_order_status = "expired"
    else:
        entry_order_status = "pending"

    normalized = normalized_quantity or _ZERO
    filled_entry = sum((fill.quantity for fill in entry_fills), _ZERO)
    if filled_entry + entry_remaining != normalized and normalized > _ZERO:
        raise ValueError("entry quantity invariant failed: filled + unfilled != normalized")
    ledger_snapshot = refresh_ledger()
    ledger = ledger_session.result()
    return UnifiedLifecycleResult(
        status=terminal_status,
        entry_order_status=entry_order_status,
        side=intent.side,
        requested_entry_quantity=intent.quantity,
        normalized_entry_quantity=normalized,
        filled_entry_quantity=filled_entry,
        unfilled_entry_quantity=entry_remaining,
        entry_fills=tuple(entry_fills),
        protective_reason=protective_reason,
        protective_fills=tuple(protective_fills),
        terminal_close_fill=terminal_close_fill,
        protective_state=protective_state,
        liquidation_results=tuple(liquidation_results),
        funding_event_ids=tuple(processed_funding),
        arbitration_results=tuple(arbitration_results),
        resolution=resolution,
        final_position_quantity=ledger.final.signed_position_quantity,
        ledger=ledger,
        transitions=tuple(transitions),
    )
