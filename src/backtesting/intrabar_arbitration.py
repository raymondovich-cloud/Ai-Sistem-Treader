"""Conservative arbitration of Stop Loss, Take Profit and liquidation events.

OHLC candles do not reveal intrabar path. Optional paired 1-minute candles
may refine event ordering only when they fully and exactly aggregate to the
parent candle. This module never executes or books a liquidation.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING, Literal, Sequence

from src.backtesting.partial_fills import ExecutionMarketBar

if TYPE_CHECKING:
    from src.backtesting.protective_exits import ProtectiveExitConfig

PositionSide = Literal["LONG", "SHORT"]
TriggerSource = Literal["last_price", "mark_price"]

ArbitratedEvent = Literal["stop_loss", "take_profit", "liquidation"]
ProtectiveTieBreak = Literal["stop_loss_first", "take_profit_first"]
Resolution = Literal["coarse_ohlc", "one_minute", "no_trigger"]
_ZERO = Decimal("0")
_ONE_MINUTE_MS = 60_000


@dataclass(frozen=True, slots=True)
class IntrabarArbitrationPolicy:
    """Tie-break only for simultaneous protective triggers.

    Liquidation always wins an unresolved same-bucket conflict because it is
    the conservative risk outcome. A trigger observed at the candle open wins
    over a different event only observed later inside that candle.
    """

    protective_tie_break: ProtectiveTieBreak = "stop_loss_first"

    def __post_init__(self) -> None:
        if self.protective_tie_break not in ("stop_loss_first", "take_profit_first"):
            raise ValueError(
                "protective_tie_break must be stop_loss_first or take_profit_first"
            )


@dataclass(frozen=True, slots=True)
class IntrabarArbitrationResult:
    winner: ArbitratedEvent | None
    timestamp_ms: int | None
    trigger_price: Decimal | None
    trigger_source: TriggerSource | Literal["mark_price"] | None
    triggered_at_open: bool
    resolution: Resolution
    simultaneous_events: tuple[ArbitratedEvent, ...]


@dataclass(frozen=True, slots=True)
class _Candidate:
    event: ArbitratedEvent
    trigger_price: Decimal
    trigger_source: TriggerSource | Literal["mark_price"]
    at_open: bool


def _protective_touched(
    *,
    side: PositionSide,
    event: Literal["stop_loss", "take_profit"],
    source: TriggerSource,
    level: Decimal,
    row: ExecutionMarketBar,
) -> _Candidate | None:
    bar = row.last_price if source == "last_price" else row.mark_price
    if side == "LONG":
        touched = bar.low <= level if event == "stop_loss" else bar.high >= level
        at_open = bar.open <= level if event == "stop_loss" else bar.open >= level
    else:
        touched = bar.high >= level if event == "stop_loss" else bar.low <= level
        at_open = bar.open >= level if event == "stop_loss" else bar.open <= level
    if not touched:
        return None
    return _Candidate(event, level, source, at_open)


def _liquidation_touched(
    *, side: PositionSide, level: Decimal, row: ExecutionMarketBar
) -> _Candidate | None:
    bar = row.mark_price
    if side == "LONG":
        touched = bar.low <= level
        at_open = bar.open <= level
    else:
        touched = bar.high >= level
        at_open = bar.open >= level
    if not touched:
        return None
    return _Candidate("liquidation", level, "mark_price", at_open)


def _collect_candidates(
    *,
    side: PositionSide,
    row: ExecutionMarketBar,
    protective: ProtectiveExitConfig | None,
    liquidation_price: Decimal | None,
) -> tuple[_Candidate, ...]:
    candidates: list[_Candidate] = []
    if protective is not None:
        for event, level, source in (
            ("stop_loss", protective.stop_loss_price, protective.stop_loss_source),
            ("take_profit", protective.take_profit_price, protective.take_profit_source),
        ):
            if level is not None and source is not None:
                candidate = _protective_touched(
                    side=side, event=event, source=source, level=level, row=row
                )
                if candidate is not None:
                    candidates.append(candidate)
    if liquidation_price is not None:
        if (
            not isinstance(liquidation_price, Decimal)
            or not liquidation_price.is_finite()
            or liquidation_price <= _ZERO
        ):
            raise ValueError("liquidation_price must be a finite positive Decimal")
        candidate = _liquidation_touched(
            side=side, level=liquidation_price, row=row
        )
        if candidate is not None:
            candidates.append(candidate)
    return tuple(candidates)


def _choose(
    candidates: Sequence[_Candidate],
    policy: IntrabarArbitrationPolicy,
) -> _Candidate:
    """Choose from events observed in the same OHLC bucket."""
    liquidation = next((item for item in candidates if item.event == "liquidation"), None)
    if liquidation is not None:
        return liquidation
    protective_order = (
        ("stop_loss", "take_profit")
        if policy.protective_tie_break == "stop_loss_first"
        else ("take_profit", "stop_loss")
    )
    for event in protective_order:
        candidate = next((item for item in candidates if item.event == event), None)
        if candidate is not None:
            return candidate
    raise ValueError("cannot arbitrate an empty event set")


def _validate_one_minute_aggregation(
    *,
    parent: ExecutionMarketBar,
    one_minute_bars: Sequence[ExecutionMarketBar],
    interval_ms: int,
) -> tuple[ExecutionMarketBar, ...]:
    if interval_ms < _ONE_MINUTE_MS or interval_ms % _ONE_MINUTE_MS:
        raise ValueError("parent interval must be a positive whole number of minutes")
    if parent.last_price.timestamp_ms % interval_ms:
        raise ValueError("parent candle timestamp is not interval-aligned")
    expected_count = interval_ms // _ONE_MINUTE_MS
    rows = tuple(one_minute_bars)
    if len(rows) != expected_count:
        raise ValueError(
            f"1m coverage must contain exactly {expected_count} candles"
        )
    start = parent.last_price.timestamp_ms
    for index, row in enumerate(rows):
        expected = start + index * _ONE_MINUTE_MS
        if row.last_price.timestamp_ms != expected:
            raise ValueError("1m candles must be continuous, ordered and interval-aligned")

    first_last = rows[0].last_price
    last_last = rows[-1].last_price
    first_mark = rows[0].mark_price
    last_mark = rows[-1].mark_price
    parent_last = parent.last_price
    parent_mark = parent.mark_price

    aggregate_last = (
        first_last.open,
        max(row.last_price.high for row in rows),
        min(row.last_price.low for row in rows),
        last_last.close,
        sum((row.last_price.volume_base for row in rows), _ZERO),
    )
    expected_last = (
        parent_last.open, parent_last.high, parent_last.low,
        parent_last.close, parent_last.volume_base,
    )
    if aggregate_last != expected_last:
        raise ValueError("1m Last Price OHLCV does not exactly aggregate to parent candle")

    aggregate_mark = (
        first_mark.open,
        max(row.mark_price.high for row in rows),
        min(row.mark_price.low for row in rows),
        last_mark.close,
    )
    expected_mark = (
        parent_mark.open, parent_mark.high, parent_mark.low, parent_mark.close,
    )
    if aggregate_mark != expected_mark:
        raise ValueError("1m Mark Price OHLC does not exactly aggregate to parent candle")

    if parent_last.turnover_quote is not None:
        if any(row.last_price.turnover_quote is None for row in rows):
            raise ValueError("1m quote turnover is incomplete")
        turnover = sum(
            (row.last_price.turnover_quote for row in rows), _ZERO
        )
        if turnover != parent_last.turnover_quote:
            raise ValueError("1m quote turnover does not aggregate to parent candle")
    return rows


def arbitrate_intrabar_events(
    *,
    side: PositionSide,
    market_bar: ExecutionMarketBar,
    protective: ProtectiveExitConfig | None,
    liquidation_price: Decimal | None,
    interval_ms: int,
    policy: IntrabarArbitrationPolicy = IntrabarArbitrationPolicy(),
    one_minute_bars: Sequence[ExecutionMarketBar] | None = None,
) -> IntrabarArbitrationResult:
    """Resolve the earliest observed protective/liquidation event in a candle.

    Without 1m data, same-candle conflicts use the conservative tie-break.
    Supplied 1m data must completely and exactly aggregate to the parent
    Last/Mark candles; malformed or partial refinement is rejected.
    """
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    if interval_ms <= 0:
        raise ValueError("interval_ms must be positive")
    if protective is not None and (
        protective.stop_loss_price is not None
        and protective.take_profit_price is not None
    ):
        if side == "LONG" and protective.stop_loss_price >= protective.take_profit_price:
            raise ValueError("LONG Stop Loss must be below Take Profit")
        if side == "SHORT" and protective.stop_loss_price <= protective.take_profit_price:
            raise ValueError("SHORT Stop Loss must be above Take Profit")

    if one_minute_bars is None:
        rows = (market_bar,)
        resolution: Resolution = (
            "one_minute" if interval_ms == _ONE_MINUTE_MS else "coarse_ohlc"
        )
    else:
        rows = _validate_one_minute_aggregation(
            parent=market_bar,
            one_minute_bars=one_minute_bars,
            interval_ms=interval_ms,
        )
        resolution = "one_minute"

    for row in rows:
        candidates = _collect_candidates(
            side=side,
            row=row,
            protective=protective,
            liquidation_price=liquidation_price,
        )
        if not candidates:
            continue
        opening = tuple(item for item in candidates if item.at_open)
        eligible = opening if opening else candidates
        chosen = _choose(eligible, policy)
        return IntrabarArbitrationResult(
            winner=chosen.event,
            timestamp_ms=row.last_price.timestamp_ms,
            trigger_price=chosen.trigger_price,
            trigger_source=chosen.trigger_source,
            triggered_at_open=chosen.at_open,
            resolution=resolution,
            simultaneous_events=tuple(item.event for item in eligible),
        )

    return IntrabarArbitrationResult(
        winner=None,
        timestamp_ms=None,
        trigger_price=None,
        trigger_source=None,
        triggered_at_open=False,
        resolution="no_trigger" if one_minute_bars is None else "one_minute",
        simultaneous_events=(),
    )
