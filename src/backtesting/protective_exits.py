"""Protective Stop Loss / Take Profit trigger and partial-fill simulation.

Triggers use the explicitly selected Last Price or Mark Price OHLC series.
Execution always uses Last Price, in the trigger candle, with adverse slippage.
The multi-candle runner arbitrates protective triggers against Mark Price
liquidation observations; it does not execute liquidation.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from typing import Literal, Mapping, Sequence

from src.backtesting.bybit_market_data import InstrumentMetadata
from src.backtesting.liquidation_execution import calculate_adjusted_isolated_liquidation_price
from src.backtesting.intrabar_arbitration import (
    IntrabarArbitrationPolicy, IntrabarArbitrationResult,
    arbitrate_intrabar_events,
)
from src.backtesting.ledger import (
    FundingSettlementEvent, LedgerConfig, LedgerEvent, LedgerResult, MarkPriceEvent,
    fill_event_from_partial_fill, replay_ledger,
)
from src.backtesting.partial_fills import (
    ExecutionMarketBar, Fill, PartialFillConfig,
)

PositionSide = Literal["LONG", "SHORT"]
TriggerSource = Literal["last_price", "mark_price"]
ExitReason = Literal["stop_loss", "take_profit"]
OrderSide = Literal["BUY", "SELL"]
_ZERO = Decimal("0")
_ONE = Decimal("1")
_BPS = Decimal("10000")


@dataclass(frozen=True, slots=True)
class ProtectiveExitConfig:
    stop_loss_price: Decimal | None = None
    stop_loss_source: TriggerSource | None = None
    take_profit_price: Decimal | None = None
    take_profit_source: TriggerSource | None = None
    allow_empty: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.allow_empty, bool):
            raise ValueError("allow_empty must be a boolean")
        if (
            self.stop_loss_price is None
            and self.take_profit_price is None
            and not self.allow_empty
        ):
            raise ValueError("at least one protective exit must be configured")
        for name in ("stop_loss", "take_profit"):
            price = getattr(self, f"{name}_price")
            source = getattr(self, f"{name}_source")
            if (price is None) != (source is None):
                raise ValueError(f"{name} price and trigger source must be configured together")
            if price is not None:
                if not isinstance(price, Decimal) or not price.is_finite() or price <= _ZERO:
                    raise ValueError(f"{name} price must be a finite positive Decimal")
                if source not in ("last_price", "mark_price"):
                    raise ValueError(f"{name} source must be last_price or mark_price")
        if self.stop_loss_price is None and self.take_profit_price is None and not self.allow_empty:
            raise ValueError("at least one protective exit must be configured")


@dataclass(frozen=True, slots=True)
class ProtectiveExitState:
    reason: ExitReason | None = None
    trigger_price: Decimal | None = None
    trigger_source: TriggerSource | None = None
    candles_used: int = 0
    active: bool = False


@dataclass(frozen=True, slots=True)
class ProtectiveExitResult:
    triggered_now: bool
    reason: ExitReason | None
    trigger_price: Decimal | None
    trigger_source: TriggerSource | None
    execution_reference_price: Decimal | None
    fills: tuple[Fill, ...]
    remaining_quantity: Decimal
    state: ProtectiveExitState
    status: Literal["not_triggered", "filled", "partially_filled", "cancelled", "expired"]


def _ohlc(row: ExecutionMarketBar, source: TriggerSource):
    bar = row.last_price if source == "last_price" else row.mark_price
    return bar.open, bar.high, bar.low, bar.close


def _is_touched(side: PositionSide, reason: ExitReason, high: Decimal,
                low: Decimal, level: Decimal) -> bool:
    if side == "LONG":
        return low <= level if reason == "stop_loss" else high >= level
    return high >= level if reason == "stop_loss" else low <= level


def _open_gapped(side: PositionSide, reason: ExitReason,
                 open_price: Decimal, level: Decimal) -> bool:
    if side == "LONG":
        return open_price <= level if reason == "stop_loss" else open_price >= level
    return open_price >= level if reason == "stop_loss" else open_price <= level


def _floor_to_step(value: Decimal, step: Decimal) -> Decimal:
    return (value / step).to_integral_value(rounding=ROUND_FLOOR) * step


def _adverse_price(price: Decimal, tick: Decimal, order_side: OrderSide) -> Decimal:
    rounding = ROUND_CEILING if order_side == "BUY" else ROUND_FLOOR
    return (price / tick).to_integral_value(rounding=rounding) * tick


def _validate_instrument(instrument: InstrumentMetadata) -> None:
    if (
        instrument.symbol != "BTCUSDT"
        or instrument.contract_type != "LinearPerpetual"
        or instrument.status != "Trading"
        or instrument.base_coin != "BTC"
        or instrument.quote_coin != "USDT"
        or instrument.settle_coin != "USDT"
    ):
        raise ValueError("protective exits support active BTCUSDT USDT linear perpetual only")


def simulate_protective_exit_candle(
    *,
    side: PositionSide,
    open_position_quantity: Decimal,
    market_bar: ExecutionMarketBar,
    protective: ProtectiveExitConfig,
    partial_fill: PartialFillConfig,
    instrument: InstrumentMetadata,
    state: ProtectiveExitState = ProtectiveExitState(),
) -> ProtectiveExitResult:
    """Evaluate one candle and simulate one volume-capped protective exit slice.

    The first slice executes in the trigger candle. If the order remains active,
    later calls use that candle's Last Price open. The caller must pass the
    remaining actual open position quantity, never the requested entry quantity.
    """
    _validate_instrument(instrument)
    if protective.stop_loss_price is None and protective.take_profit_price is None and not state.active:
        raise ValueError("at least one static protective exit must be configured")
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    if not isinstance(open_position_quantity, Decimal) or not open_position_quantity.is_finite() or open_position_quantity < _ZERO:
        raise ValueError("open_position_quantity must be a finite non-negative Decimal")
    if open_position_quantity == _ZERO:
        return ProtectiveExitResult(False, None, None, None, None, (), _ZERO,
                                    ProtectiveExitState(), "filled")
    for level in (protective.stop_loss_price, protective.take_profit_price):
        if level is not None and not instrument.min_price <= level <= instrument.max_price:
            raise ValueError("protective trigger price is outside instrument price filters")
        if level is not None and level % instrument.tick_size != _ZERO:
            raise ValueError("protective trigger price is not aligned to tickSize")
    if protective.stop_loss_price is not None and protective.take_profit_price is not None:
        if side == "LONG" and protective.stop_loss_price >= protective.take_profit_price:
            raise ValueError("LONG Stop Loss must be below Take Profit")
        if side == "SHORT" and protective.stop_loss_price <= protective.take_profit_price:
            raise ValueError("SHORT Stop Loss must be above Take Profit")

    reason = state.reason
    level = state.trigger_price
    source = state.trigger_source
    triggered_now = False

    if not state.active:
        candidates: list[tuple[ExitReason, Decimal, TriggerSource]] = []
        for candidate_reason, candidate_level, candidate_source in (
            ("stop_loss", protective.stop_loss_price, protective.stop_loss_source),
            ("take_profit", protective.take_profit_price, protective.take_profit_source),
        ):
            if candidate_level is None or candidate_source is None:
                continue
            _, high, low, _ = _ohlc(market_bar, candidate_source)
            if _is_touched(side, candidate_reason, high, low, candidate_level):
                candidates.append((candidate_reason, candidate_level, candidate_source))
        if len(candidates) > 1:
            raise ValueError("Stop Loss and Take Profit both triggered; arbitration is a separate stage")
        if not candidates:
            return ProtectiveExitResult(False, None, None, None, None, (),
                                        open_position_quantity, state, "not_triggered")
        reason, level, source = candidates[0]
        triggered_now = True
        state = ProtectiveExitState(reason, level, source, 0, True)
    elif reason is None or level is None or source is None:
        raise ValueError("active protective exit state is incomplete")

    last = market_bar.last_price
    if triggered_now:
        source_open, _, _, _ = _ohlc(market_bar, source)
        if _open_gapped(side, reason, source_open, level):
            reference = last.open
        else:
            reference = min(max(level, last.low), last.high)
    else:
        reference = last.open

    order_side: OrderSide = "SELL" if side == "LONG" else "BUY"
    available = last.volume_base * partial_fill.stop_exit_participation_rate
    quantity = _floor_to_step(
        min(open_position_quantity, available, instrument.max_market_order_qty),
        instrument.qty_step,
    )
    if quantity < instrument.min_order_qty or quantity * reference < instrument.min_notional_value:
        quantity = _ZERO

    fills: tuple[Fill, ...] = ()
    remaining = open_position_quantity
    candles_used = state.candles_used + 1
    if quantity > _ZERO:
        participation = quantity / last.volume_base if last.volume_base > _ZERO else _ZERO
        impact_bps = (
            partial_fill.fixed_impact_bps
            if partial_fill.fixed_impact_bps is not None
            else partial_fill.impact_bps_at_full_participation * participation
        )
        slippage_bps = partial_fill.fixed_spread_bps + impact_bps
        fraction = slippage_bps / _BPS
        raw_price = reference * (
            _ONE + fraction if order_side == "BUY" else _ONE - fraction
        )
        if raw_price <= _ZERO:
            raise ValueError("protective exit slippage produced a non-positive price")
        execution_price = _adverse_price(raw_price, instrument.tick_size, order_side)
        if not instrument.min_price <= execution_price <= instrument.max_price:
            raise ValueError("protective exit price is outside instrument price filters")
        fee = quantity * execution_price * partial_fill.fee_rate
        fills = (Fill(
            timestamp_ms=last.timestamp_ms,
            order_side=order_side,
            quantity=quantity,
            reference_open=reference,
            execution_price=execution_price,
            participation_rate=participation,
            slippage_bps=slippage_bps,
            fee=fee,
            spread_bps=partial_fill.fixed_spread_bps,
            impact_bps=impact_bps,
        ),)
        remaining -= quantity

    if remaining == _ZERO:
        status = "filled"
        next_state = ProtectiveExitState()
    elif partial_fill.policy == "cancel":
        status = "cancelled"
        next_state = ProtectiveExitState()
    elif candles_used >= partial_fill.max_candles:
        status = "expired"
        next_state = ProtectiveExitState()
    else:
        status = "partially_filled"
        next_state = ProtectiveExitState(reason, level, source, candles_used, True)

    return ProtectiveExitResult(
        triggered_now, reason, level, source, reference, fills, remaining,
        next_state, status,
    )


def apply_protective_exit_fills_to_ledger(
    *,
    ledger_config: LedgerConfig,
    prior_events: Sequence[LedgerEvent],
    market_bar: ExecutionMarketBar,
    result: ProtectiveExitResult,
) -> LedgerResult:
    """Append same-candle protective fills to the Decimal ledger.

    Fill timestamps use the candle-open epoch as a bucket label because OHLC
    does not expose the exact intrabar trigger/fill timestamp.
    """
    if not result.fills:
        return replay_ledger(ledger_config, prior_events)
    timestamp = market_bar.last_price.timestamp_ms
    events: list[LedgerEvent] = list(prior_events)
    events.append(MarkPriceEvent(
        event_id=f"protective-mark-{timestamp}",
        timestamp_ms=timestamp,
        mark_price=market_bar.mark_price.open,
    ))
    reason = "stop" if result.reason == "stop_loss" else "exit"
    for index, fill in enumerate(result.fills, start=1):
        events.append(fill_event_from_partial_fill(
            fill,
            event_id=f"protective-{result.reason}-{timestamp}-{index}",
            reason=reason,
        ))
    return replay_ledger(ledger_config, events)



@dataclass(frozen=True, slots=True)
class ProtectiveExitSimulationResult:
    status: Literal[
        "not_triggered", "filled", "partially_filled", "cancelled",
        "expired", "liquidation_triggered",
    ]
    reason: ExitReason | None
    fills: tuple[Fill, ...]
    remaining_quantity: Decimal
    state: ProtectiveExitState
    ledger: LedgerResult
    funding_event_ids: tuple[str, ...]
    arbitration: IntrabarArbitrationResult | None = None
    liquidation_price: Decimal | None = None


def run_protective_exit_simulation(
    *,
    side: PositionSide,
    open_position_quantity: Decimal,
    market_bars: Sequence[ExecutionMarketBar],
    protective: ProtectiveExitConfig,
    partial_fill: PartialFillConfig,
    instrument: InstrumentMetadata,
    ledger_config: LedgerConfig,
    prior_events: Sequence[LedgerEvent],
    funding_events: Sequence[FundingSettlementEvent] = (),
    interval_ms: int,
    arbitration_policy: IntrabarArbitrationPolicy = IntrabarArbitrationPolicy(),
    one_minute_bars_by_timestamp: Mapping[int, Sequence[ExecutionMarketBar]] | None = None,
) -> ProtectiveExitSimulationResult:
    """Replay protective exits with conservative same-candle event arbitration.

    The initial ledger must already contain the open position. Optional 1m
    series are keyed by each parent candle's open timestamp and must exactly
    cover every supplied parent candle. A liquidation winner halts the run
    without creating a liquidation fill or liquidation-fee posting.
    """
    if interval_ms <= 0:
        raise ValueError("interval_ms must be positive")
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    if (
        not isinstance(open_position_quantity, Decimal)
        or not open_position_quantity.is_finite()
        or open_position_quantity <= _ZERO
    ):
        raise ValueError("open_position_quantity must be a finite positive Decimal")
    if not market_bars:
        raise ValueError("at least one paired market candle is required")
    signed_expected = open_position_quantity if side == "LONG" else -open_position_quantity
    ledger = replay_ledger(ledger_config, prior_events)
    if ledger.final.signed_position_quantity != signed_expected:
        raise ValueError("prior ledger position does not match supplied side and quantity")
    if partial_fill.fee_rate != ledger_config.taker_fee_rate:
        raise ValueError("protective market-fill fee_rate must match ledger taker_fee_rate")

    rows = tuple(market_bars)
    expected_timestamp = rows[0].last_price.timestamp_ms
    if expected_timestamp % interval_ms:
        raise ValueError("market candle timestamp is not interval-aligned")
    previous_timestamp = prior_events[-1].timestamp_ms if prior_events else -1
    if previous_timestamp > expected_timestamp:
        raise ValueError("prior ledger events extend beyond the protective-exit market range")
    for row in rows:
        if row.last_price.timestamp_ms != expected_timestamp:
            raise ValueError("protective-exit market candles must be continuous")
        expected_timestamp += interval_ms

    minute_map: Mapping[int, Sequence[ExecutionMarketBar]] | None = one_minute_bars_by_timestamp
    if minute_map is not None:
        expected_keys = {row.last_price.timestamp_ms for row in rows}
        if set(minute_map) != expected_keys:
            raise ValueError(
                "1m mapping must provide exactly one complete series for every parent candle"
            )
        # Validate each complete 1m segment against its parent before flattening.
        # The runner then processes actual 1m candles in order, so a protective
        # fill and any carried slices are timestamped/volume-capped at 1m.
        for parent in rows:
            arbitrate_intrabar_events(
                side=side,
                market_bar=parent,
                protective=None,
                liquidation_price=None,
                interval_ms=interval_ms,
                policy=arbitration_policy,
                one_minute_bars=minute_map[parent.last_price.timestamp_ms],
            )
        simulation_rows = tuple(
            minute
            for parent in rows
            for minute in minute_map[parent.last_price.timestamp_ms]
        )
        simulation_interval_ms = 60_000
    else:
        simulation_rows = rows
        simulation_interval_ms = interval_ms

    funding = tuple(funding_events)
    funding_ids: set[str] = set()
    previous_funding = -1
    first_open = rows[0].last_price.timestamp_ms
    final_close = rows[-1].last_price.timestamp_ms + interval_ms
    for event in funding:
        if not isinstance(event, FundingSettlementEvent):
            raise ValueError("funding_events must contain FundingSettlementEvent values")
        if not event.event_id or event.event_id in funding_ids:
            raise ValueError("funding event IDs must be non-empty and unique")
        if event.timestamp_ms <= previous_funding:
            raise ValueError("funding events must be strictly ordered")
        if not first_open <= event.timestamp_ms <= final_close:
            raise ValueError("funding settlement timestamp is outside the protective-exit range")
        funding_ids.add(event.event_id)
        previous_funding = event.timestamp_ms

    events: list[LedgerEvent] = list(prior_events)
    fills: list[Fill] = []
    remaining = open_position_quantity
    state = ProtectiveExitState()
    reason: ExitReason | None = None
    status: Literal[
        "not_triggered", "filled", "partially_filled", "cancelled",
        "expired", "liquidation_triggered",
    ] = "not_triggered"
    processed_funding: list[str] = []
    processed_funding_ids: set[str] = set()
    last_arbitration: IntrabarArbitrationResult | None = None
    last_liquidation_price: Decimal | None = None

    for row in simulation_rows:
        timestamp = row.last_price.timestamp_ms
        bar_end = timestamp + simulation_interval_ms
        if remaining <= _ZERO:
            status = "filled"
            break

        snapshot = ledger.final
        if (
            snapshot.signed_position_quantity == _ZERO
            or snapshot.average_entry_price is None
        ):
            raise ValueError("protective-exit ledger lost the expected open position")
        adverse_mark = (
            row.mark_price.low if side == "LONG" else row.mark_price.high
        )
        adjusted_liquidation = calculate_adjusted_isolated_liquidation_price(
            side=side,
            quantity=abs(snapshot.signed_position_quantity),
            entry_price=snapshot.average_entry_price,
            allocated_margin=snapshot.isolated_position_margin,
            mark_price=adverse_mark,
            tiers=ledger_config.risk_tiers,
        )
        last_liquidation_price = adjusted_liquidation.liquidation_price

        # A carried protective order was triggered in an earlier candle.
        # It is already active; only a new liquidation conflict is arbitrated.
        arbitration = arbitrate_intrabar_events(
            side=side,
            market_bar=row,
            protective=None if state.active else protective,
            liquidation_price=last_liquidation_price,
            interval_ms=simulation_interval_ms,
            policy=arbitration_policy,
        )
        if arbitration.winner is not None or last_arbitration is None:
            last_arbitration = arbitration

        events.append(MarkPriceEvent(
            event_id=f"protective-open-{timestamp}",
            timestamp_ms=timestamp,
            mark_price=row.mark_price.open,
        ))

        if arbitration.winner == "liquidation":
            if any(timestamp <= item.timestamp_ms <= bar_end for item in funding):
                raise ValueError(
                    "funding settlement and intrabar liquidation share a candle; event order is ambiguous"
                )
            ledger = replay_ledger(ledger_config, events)
            return ProtectiveExitSimulationResult(
                status="liquidation_triggered",
                reason=reason or state.reason,
                fills=tuple(fills),
                remaining_quantity=abs(ledger.final.signed_position_quantity),
                state=state,
                ledger=ledger,
                funding_event_ids=tuple(processed_funding),
                arbitration=arbitration,
                liquidation_price=last_liquidation_price,
            )

        selected_protective = protective
        if not state.active and arbitration.winner in ("stop_loss", "take_profit"):
            if arbitration.winner == "stop_loss":
                selected_protective = ProtectiveExitConfig(
                    stop_loss_price=protective.stop_loss_price,
                    stop_loss_source=protective.stop_loss_source,
                )
            else:
                selected_protective = ProtectiveExitConfig(
                    take_profit_price=protective.take_profit_price,
                    take_profit_source=protective.take_profit_source,
                )

        result = simulate_protective_exit_candle(
            side=side,
            open_position_quantity=remaining,
            market_bar=row,
            protective=selected_protective,
            partial_fill=partial_fill,
            instrument=instrument,
            state=state,
        )

        if result.fills or arbitration.winner in ("stop_loss", "take_profit"):
            if any(timestamp <= item.timestamp_ms <= bar_end for item in funding):
                raise ValueError(
                    "funding settlement and intrabar protective exit share a candle; event order is ambiguous"
                )

        if result.fills:
            reason = result.reason
            for index, fill in enumerate(result.fills, start=1):
                fills.append(fill)
                events.append(fill_event_from_partial_fill(
                    fill,
                    event_id=f"protective-{reason}-{timestamp}-{index}",
                    reason="stop" if reason == "stop_loss" else "exit",
                ))

        for event in funding:
            # Candle buckets include their closing boundary. Track IDs so a
            # settlement exactly at that boundary is not replayed again as
            # the next candle's opening event.
            if (
                timestamp <= event.timestamp_ms <= bar_end
                and event.event_id not in processed_funding_ids
            ):
                if any(fill.timestamp_ms == event.timestamp_ms for fill in fills):
                    raise ValueError(
                        "fill and funding settlement share a timestamp; event order is ambiguous"
                    )
                events.append(event)
                processed_funding.append(event.event_id)
                processed_funding_ids.add(event.event_id)

        events.append(MarkPriceEvent(
            event_id=f"protective-close-{bar_end}",
            timestamp_ms=bar_end,
            mark_price=row.mark_price.close,
        ))
        ledger = replay_ledger(ledger_config, events)
        remaining = abs(ledger.final.signed_position_quantity)
        state = result.state
        status = result.status
        if status in ("filled", "cancelled", "expired"):
            break

    if remaining == _ZERO:
        status = "filled"
        state = ProtectiveExitState()
    elif state.active and status == "partially_filled":
        status = "partially_filled"
    elif status == "not_triggered" and state.active:
        status = "partially_filled"

    return ProtectiveExitSimulationResult(
        status=status,
        reason=reason or state.reason,
        fills=tuple(fills),
        remaining_quantity=remaining,
        state=state,
        ledger=ledger,
        funding_event_ids=tuple(processed_funding),
        arbitration=last_arbitration,
        liquidation_price=last_liquidation_price,
    )
