"""Deterministic 1,000-path Random Entry control on the frozen BTCUSDT dataset."""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from typing import Any, Sequence

from src.backtesting.integrated_simulation import EntryIntent
from src.backtesting.ledger import LedgerConfig
from src.backtesting.lifecycle_simulation import (
    ValidatedExecutionMarketSeries,
    ValidatedFundingSeries,
    run_unified_lifecycle_simulation,
)
from src.backtesting.partial_fills import Fill
from src.backtesting.protective_exits import ProtectiveExitConfig
from src.backtesting.random_entry import (
    DEFAULT_SAMPLE_SIZE,
    RNG_ALGORITHM,
    SAMPLING_ALGORITHM,
    SplitMix64,
    build_random_entry_path_plan,
    next_balanced_side,
)
from src.backtesting.research_baselines import maximum_drawdown
from src.backtesting.research_dataset import FrozenResearchDataset
from src.backtesting.stage_9_3_execution import stage_93_execution_assumptions

_INITIAL_CAPITAL = Decimal("10000")
_RISK_PER_TRADE = Decimal("0.005")
_MAX_LEVERAGE = Decimal("2")
_MASTER_SEED = 20261206
_PATH_COUNT = 1000
_INTERVAL_MS = 900_000
_BPS = Decimal("10000")
_ZERO = Decimal("0")
_ONE = Decimal("1")


def _floor_step(value: Decimal, step: Decimal) -> Decimal:
    return (value / step).to_integral_value(rounding=ROUND_FLOOR) * step


def _estimate_entry_price(reference: Decimal, side: str, spread_bps: Decimal,
                          impact_bps: Decimal, tick_size: Decimal) -> Decimal:
    fraction = (spread_bps + impact_bps) / _BPS
    raw = reference * (_ONE + fraction if side == "LONG" else _ONE - fraction)
    rounding = ROUND_CEILING if side == "LONG" else ROUND_FLOOR
    return (raw / tick_size).to_integral_value(rounding=rounding) * tick_size


def _candidate_quantity(
    *,
    equity: Decimal,
    side: str,
    stop: Decimal,
    entry_reference: Decimal,
    dataset: FrozenResearchDataset,
    spread_bps: Decimal,
    impact_bps: Decimal,
) -> tuple[Decimal | None, Decimal | None, str | None]:
    instrument = dataset.instrument
    if not instrument.min_price <= stop <= instrument.max_price:
        return None, None, "stop_outside_price_filters"
    if stop % instrument.tick_size != _ZERO:
        return None, None, "stop_not_aligned_to_tick_size"
    entry_estimate = _estimate_entry_price(
        entry_reference, side, spread_bps, impact_bps, instrument.tick_size
    )
    if not instrument.min_price <= entry_estimate <= instrument.max_price:
        return None, None, "estimated_entry_outside_price_filters"
    protective = stop < entry_estimate if side == "LONG" else stop > entry_estimate
    if not protective:
        return None, None, "stop_not_protective_vs_estimated_entry"

    risk_distance = abs(entry_estimate - stop)
    if risk_distance <= _ZERO:
        return None, None, "zero_stop_distance"
    risk_quantity = equity * _RISK_PER_TRADE / risk_distance
    leverage_quantity = equity * _MAX_LEVERAGE / entry_estimate
    quantity = _floor_step(
        min(risk_quantity, leverage_quantity, instrument.max_market_order_qty),
        instrument.qty_step,
    )
    if quantity < instrument.min_order_qty:
        return None, None, "quantity_below_minimum"
    if quantity * entry_estimate < instrument.min_notional_value:
        return None, None, "notional_below_minimum"

    notional = quantity * entry_estimate
    tier = next((item for item in dataset.risk_tiers if notional <= item.risk_limit_value), None)
    if tier is None:
        return None, None, "notional_above_available_risk_limit"
    if tier.max_leverage < _MAX_LEVERAGE:
        return None, None, "risk_tier_leverage_below_configured_leverage"
    return quantity, entry_estimate, None


def _fill_payload(fill: Fill) -> dict[str, Any]:
    return {
        "timestamp_ms": fill.timestamp_ms,
        "side": fill.order_side,
        "quantity": str(fill.quantity),
        "reference_price": str(fill.reference_open),
        "execution_price": str(fill.execution_price),
        "fee": str(fill.fee),
        "spread_bps": str(fill.spread_bps),
        "impact_bps": str(fill.impact_bps),
        "participation_rate": str(fill.participation_rate),
    }


def _nearest_rank(values: Sequence[Decimal], percentile: int) -> Decimal:
    ordered = sorted(values)
    rank = (percentile * len(ordered) + 99) // 100
    return ordered[max(0, rank - 1)]


def _distribution(values: Sequence[Decimal]) -> dict[str, str] | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    median = (
        ordered[middle]
        if len(ordered) % 2
        else (ordered[middle - 1] + ordered[middle]) / Decimal("2")
    )
    return {
        "mean": str(sum(ordered, _ZERO) / Decimal(len(ordered))),
        "median": str(median),
        "p05_nearest_rank": str(_nearest_rank(ordered, 5)),
        "p95_nearest_rank": str(_nearest_rank(ordered, 95)),
        "minimum": str(ordered[0]),
        "maximum": str(ordered[-1]),
    }



def _max_drawdown_duration_ms(points: Sequence[tuple[int, Decimal]]) -> int:
    if not points:
        return 0
    peak_equity = points[0][1]
    peak_timestamp = points[0][0]
    drawdown_start_ms: int | None = None
    maximum_duration = 0
    previous_timestamp = points[0][0]
    for timestamp, equity in points[1:]:
        if timestamp < previous_timestamp:
            raise ValueError("equity timeline must be chronological")
        if equity < peak_equity:
            if drawdown_start_ms is None:
                drawdown_start_ms = peak_timestamp
        else:
            if drawdown_start_ms is not None:
                maximum_duration = max(maximum_duration, timestamp - drawdown_start_ms)
                drawdown_start_ms = None
            peak_equity = equity
            peak_timestamp = timestamp
        previous_timestamp = timestamp
    if drawdown_start_ms is not None:
        maximum_duration = max(
            maximum_duration, points[-1][0] - drawdown_start_ms
        )
    return maximum_duration


def _path_metrics(
    *,
    initial_equity: Decimal,
    final_equity: Decimal,
    gross_pnl: Decimal,
    fees_paid: Decimal,
    spread_cost: Decimal,
    impact_cost: Decimal,
    funding_cashflow: Decimal,
    turnover: Decimal,
    equity_curve: Sequence[Decimal],
    equity_timeline: Sequence[tuple[int, Decimal]],
    completed_trades: int,
    partial_entry_trades: int,
    accepted_entries: int,
    rejected_candidates: int,
    skipped_candidates: int,
    unfilled_entries: int,
    liquidation_count: int,
    long_trades: int,
    short_trades: int,
    exposure_time_ms: int,
) -> dict[str, Any]:
    net_pnl = final_equity - initial_equity
    return {
        "initial_equity": str(initial_equity),
        "final_equity": str(final_equity),
        "gross_pnl": str(gross_pnl),
        "fees_paid": str(fees_paid),
        "spread_cost": str(spread_cost),
        "impact_cost": str(impact_cost),
        "funding_cashflow": str(funding_cashflow),
        "net_pnl": str(net_pnl),
        "net_return": str(net_pnl / initial_equity),
        "net_expectancy_per_completed_trade": (
            str(net_pnl / Decimal(completed_trades)) if completed_trades else None
        ),
        "max_drawdown": str(maximum_drawdown(equity_curve)),
        "max_drawdown_duration_ms": _max_drawdown_duration_ms(equity_timeline),
        "completed_trades": completed_trades,
        "partial_entry_trades": partial_entry_trades,
        "accepted_entries": accepted_entries,
        "rejected_candidates": rejected_candidates,
        "skipped_candidates": skipped_candidates,
        "unfilled_entries": unfilled_entries,
        "open_at_end": 0,
        "liquidation_count": liquidation_count,
        "long_trades": long_trades,
        "short_trades": short_trades,
        "exposure_time_ms": exposure_time_ms,
        "turnover_usdt": str(turnover),
    }


def run_random_entry_control(
    dataset: FrozenResearchDataset,
    *,
    code_revision: str,
    path_count: int = _PATH_COUNT,
    master_seed: int = _MASTER_SEED,
    sample_size_per_path: int = DEFAULT_SAMPLE_SIZE,
) -> dict[str, Any]:
    """Run all deterministic Random Entry paths; failures remain in the output."""
    if isinstance(path_count, bool) or not isinstance(path_count, int) or path_count < 1:
        raise ValueError("path_count must be a positive integer")
    if not isinstance(code_revision, str) or not code_revision:
        raise ValueError("code_revision must be a non-empty string")
    if isinstance(sample_size_per_path, bool) or not isinstance(sample_size_per_path, int) or sample_size_per_path < 1:
        raise ValueError("sample_size_per_path must be a positive integer")
    assumptions = stage_93_execution_assumptions()
    paired = dataset.paired_15m
    if len(paired) < 2:
        raise ValueError("Random Entry requires at least two paired 15m candles")
    validated_market_bars = ValidatedExecutionMarketSeries(paired, _INTERVAL_MS)
    validated_funding_events = ValidatedFundingSeries(dataset.funding_events)
    candidate_timestamps = tuple(row.last_price.timestamp_ms for row in paired[:-1])
    timestamp_to_index = {
        row.last_price.timestamp_ms: index
        for index, row in enumerate(paired)
    }
    candidate_hash = hashlib.sha256(
        b"".join(timestamp.to_bytes(8, "big") for timestamp in candidate_timestamps)
    ).hexdigest()
    if candidate_hash != dataset.candidate_universe_sha256:
        raise ValueError("candidate universe hash differs from frozen dataset metadata")

    config_payload = {
        "initial_capital_usdt": str(_INITIAL_CAPITAL),
        "risk_per_trade": str(_RISK_PER_TRADE),
        "max_leverage": str(_MAX_LEVERAGE),
        "margin_mode": "isolated",
        "position_mode": "one_way",
        "master_seed": master_seed,
        "path_count": path_count,
        "rng_algorithm": RNG_ALGORITHM,
        "sampling_algorithm": SAMPLING_ALGORITHM,
        "sample_size_per_path": sample_size_per_path,
        "execution_assumptions_version": assumptions.version,
        "entry_participation_rate": str(assumptions.entry_participation_rate),
        "protective_exit_participation_rate": str(assumptions.protective_exit_participation_rate),
        "liquidation_ioc_participation_rate": str(assumptions.liquidation_ioc_participation_rate),
        "max_partial_fill_candles": assumptions.max_partial_fill_candles,
        "taker_fee_rate": str(assumptions.taker_fee_rate),
        "spread_bps_per_fill": str(assumptions.spread_bps_per_fill),
        "fixed_impact_bps_per_fill": str(assumptions.fixed_impact_bps_per_fill),
        "end_of_data_policy": assumptions.end_of_data_policy,
        "funding_policy": "explicit_frozen_events_only_exact_mark_15m_open",
        "risk_limit_snapshot_retrieved_at": dataset.risk_limit_snapshot_retrieved_at,
        "instrument_snapshot_retrieved_at": dataset.instrument_snapshot_retrieved_at,
    }
    config_hash = hashlib.sha256(
        json.dumps(config_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    funding_timestamps = {event.timestamp_ms for event in dataset.funding_events}
    paths: list[dict[str, Any]] = []
    completed_metrics: list[dict[str, Any]] = []

    for path_index in range(path_count):
        plan = build_random_entry_path_plan(
            candidate_timestamps, master_seed=master_seed, path_index=path_index,
            sample_size=sample_size_per_path,
        )
        rng = SplitMix64(plan.rng_state_after_sampling)
        equity = _INITIAL_CAPITAL
        equity_curve: list[Decimal] = [equity]
        equity_timeline: list[tuple[int, Decimal]] = [(dataset.start_time_ms, equity)]
        gross_pnl = fees_paid = spread_cost = impact_cost = funding_cashflow = turnover = _ZERO
        completed_trades = accepted_entries = rejected_candidates = skipped_candidates = unfilled_entries = partial_entry_trades = 0
        liquidation_count = long_trades = short_trades = exposure_time_ms = 0
        accepted_longs = accepted_shorts = 0
        cursor = 0
        previous_candidate_ms: int | None = None
        previous_exit_candle_open_ms = -1
        decisions: list[dict[str, Any]] = []
        trades: list[dict[str, Any]] = []
        path_status = "completed"
        failure: str | None = None

        while equity > _ZERO:
            signal_timestamp: int | None = None
            chronological_floor = max(
                previous_exit_candle_open_ms,
                previous_candidate_ms if previous_candidate_ms is not None else -1,
            )
            while cursor < len(plan.candidate_order_ms):
                candidate_timestamp = plan.candidate_order_ms[cursor]
                cursor += 1
                previous_candidate_ms = candidate_timestamp
                if candidate_timestamp <= chronological_floor:
                    decisions.append({
                        "signal_timestamp_ms": candidate_timestamp,
                        "decision": "skipped",
                        "reason": "candidate_overlaps_open_position_or_exit_candle",
                    })
                    skipped_candidates += 1
                    continue
                signal_timestamp = candidate_timestamp
                break
            if signal_timestamp is None:
                break
            signal_index = timestamp_to_index.get(signal_timestamp)
            if signal_index is None or signal_index >= len(paired) - 1:
                path_status = "failed"
                failure = "candidate timestamp cannot be mapped to frozen paired candles"
                break
            execution_index = signal_index + 1
            if execution_index >= len(paired):
                decisions.append({
                    "signal_timestamp_ms": signal_timestamp,
                    "decision": "rejected",
                    "reason": "no_next_execution_candle",
                })
                rejected_candidates += 1
                continue

            side = next_balanced_side(
                rng, long_count=accepted_longs, short_count=accepted_shorts
            )
            signal_bar = paired[signal_index].last_price
            execution_bar = paired[execution_index]
            stop = signal_bar.low if side == "LONG" else signal_bar.high

            entry_attempt_opens = {
                paired[index].last_price.timestamp_ms
                for index in range(
                    execution_index,
                    min(execution_index + assumptions.max_partial_fill_candles, len(paired)),
                )
            }
            if entry_attempt_opens & funding_timestamps:
                decisions.append({
                    "signal_timestamp_ms": signal_timestamp,
                    "side": side,
                    "decision": "rejected",
                    "reason": "funding_at_possible_entry_fill_timestamp",
                })
                rejected_candidates += 1
                continue

            quantity, estimated_entry, rejection = _candidate_quantity(
                equity=equity,
                side=side,
                stop=stop,
                entry_reference=execution_bar.last_price.open,
                dataset=dataset,
                spread_bps=assumptions.spread_bps_per_fill,
                impact_bps=assumptions.fixed_impact_bps_per_fill,
            )
            if rejection is not None or quantity is None or estimated_entry is None:
                decisions.append({
                    "signal_timestamp_ms": signal_timestamp,
                    "side": side,
                    "decision": "rejected",
                    "reason": rejection or "position_size_unavailable",
                })
                rejected_candidates += 1
                continue

            accepted_entries += 1
            if side == "LONG":
                accepted_longs += 1
            else:
                accepted_shorts += 1
            decisions.append({
                "signal_timestamp_ms": signal_timestamp,
                "side": side,
                "decision": "accepted",
                "quantity": str(quantity),
                "estimated_entry_price": str(estimated_entry),
                "stop_loss_price": str(stop),
            })

            ledger_config = LedgerConfig(
                initial_balance=equity,
                leverage=_MAX_LEVERAGE,
                taker_fee_rate=assumptions.taker_fee_rate,
                instrument=dataset.instrument,
                risk_tiers=dataset.risk_tiers,
            )
            try:
                result = run_unified_lifecycle_simulation(
                    intent=EntryIntent(signal_timestamp, side, quantity),
                    market_bars=validated_market_bars,
                    market_bars_start_index=execution_index,
                    interval_ms=_INTERVAL_MS,
                    ledger_config=ledger_config,
                    partial_fill=assumptions.partial_fill_config(),
                    protective=ProtectiveExitConfig(
                        stop_loss_price=stop,
                        stop_loss_source="last_price",
                    ),
                    liquidation=assumptions.liquidation_config(),
                    take_profit_r_multiple=Decimal("2"),
                    close_at_end=True,
                    funding_events=validated_funding_events,
                )
            except Exception as exc:
                path_status = "failed"
                failure = f"lifecycle error at signal {signal_timestamp}: {type(exc).__name__}: {exc}"
                break

            all_fills = (
                list(result.entry_fills)
                + list(result.protective_fills)
                + [fill for item in result.liquidation_results for fill in item.fills]
                + ([result.terminal_close_fill] if result.terminal_close_fill is not None else [])
            )
            previous_equity = equity
            equity = result.ledger.final.equity
            for snapshot in result.ledger.snapshots:
                equity_curve.append(snapshot.equity)
                if snapshot.timestamp_ms is not None:
                    equity_timeline.append((snapshot.timestamp_ms, snapshot.equity))
            trade_net = equity - previous_equity
            trade_fees = result.ledger.final.fees_paid
            trade_funding = result.ledger.final.funding_cashflow
            trade_gross = trade_net + trade_fees - trade_funding
            trade_spread = sum(
                (fill.quantity * fill.reference_open * fill.spread_bps / _BPS for fill in all_fills),
                _ZERO,
            )
            trade_impact = sum(
                (fill.quantity * fill.reference_open * fill.impact_bps / _BPS for fill in all_fills),
                _ZERO,
            )
            trade_turnover = sum(
                (fill.quantity * fill.execution_price for fill in all_fills), _ZERO
            )
            fees_paid += trade_fees
            funding_cashflow += trade_funding
            gross_pnl += trade_gross
            spread_cost += trade_spread
            impact_cost += trade_impact
            turnover += trade_turnover
            liquidation_count += len(result.liquidation_results)

            if result.filled_entry_quantity == _ZERO:
                unfilled_entries += 1
                last_attempt_index = min(
                    execution_index + assumptions.max_partial_fill_candles - 1,
                    len(paired) - 1,
                )
                previous_exit_candle_open_ms = paired[last_attempt_index].last_price.timestamp_ms
                trades.append({
                    "signal_timestamp_ms": signal_timestamp,
                    "side": side,
                    "status": result.status,
                    "entry_order_status": result.entry_order_status,
                    "filled_entry_quantity": "0",
                    "net_pnl": str(trade_net),
                    "note": "risk-approved entry order had no fills",
                })
                continue

            if result.status not in ("closed", "liquidated"):
                path_status = "failed"
                failure = f"lifecycle did not reach a terminal flat state: {result.status}"
                break
            completed_trades += 1
            if result.filled_entry_quantity < result.normalized_entry_quantity:
                partial_entry_trades += 1
            if side == "LONG":
                long_trades += 1
            else:
                short_trades += 1

            first_entry_timestamp = min(fill.timestamp_ms for fill in result.entry_fills)
            if result.terminal_close_fill is not None:
                exit_timestamp = result.terminal_close_fill.timestamp_ms
                exit_candle_open = paired[-1].last_price.timestamp_ms
            else:
                exit_timestamp = max(
                    (fill.timestamp_ms for fill in all_fills if fill.order_side != ("BUY" if side == "LONG" else "SELL")),
                    default=result.transitions[-1].timestamp_ms,
                )
                exit_candle_open = result.transitions[-1].timestamp_ms
            exposure_time_ms += max(0, exit_timestamp - first_entry_timestamp)
            previous_exit_candle_open_ms = exit_candle_open

            trades.append({
                "signal_timestamp_ms": signal_timestamp,
                "side": side,
                "status": result.status,
                "entry_order_status": result.entry_order_status,
                "requested_quantity": str(quantity),
                "filled_entry_quantity": str(result.filled_entry_quantity),
                "partial_entry": result.filled_entry_quantity < result.normalized_entry_quantity,
                "average_entry_fill_price": str(
                    sum((fill.quantity * fill.execution_price for fill in result.entry_fills), _ZERO)
                    / result.filled_entry_quantity
                ),
                "stop_loss_price": str(stop),
                "take_profit_r_multiple": "2",
                "exit_candle_open_ms": exit_candle_open,
                "net_pnl": str(trade_net),
                "gross_pnl": str(trade_gross),
                "fees_paid": str(trade_fees),
                "spread_cost": str(trade_spread),
                "impact_cost": str(trade_impact),
                "funding_cashflow": str(trade_funding),
                "liquidation_count": len(result.liquidation_results),
                "terminal_close": result.terminal_close_fill is not None,
                "funding_event_ids": list(result.funding_event_ids),
                "transitions": [
                    {
                        "timestamp_ms": item.timestamp_ms,
                        "from_state": item.from_state,
                        "to_state": item.to_state,
                        "cause": item.cause,
                    }
                    for item in result.transitions
                ],
                "fills": [_fill_payload(fill) for fill in all_fills],
            })
            if equity <= _ZERO:
                path_status = "bankrupt"
                break

        if equity_timeline[-1][0] < dataset.end_time_ms_exclusive:
            equity_timeline.append((dataset.end_time_ms_exclusive, equity))

        metrics = _path_metrics(
            initial_equity=_INITIAL_CAPITAL,
            final_equity=equity,
            gross_pnl=gross_pnl,
            fees_paid=fees_paid,
            spread_cost=spread_cost,
            impact_cost=impact_cost,
            funding_cashflow=funding_cashflow,
            turnover=turnover,
            equity_curve=equity_curve,
            equity_timeline=equity_timeline,
            completed_trades=completed_trades,
            partial_entry_trades=partial_entry_trades,
            accepted_entries=accepted_entries,
            rejected_candidates=rejected_candidates,
            skipped_candidates=skipped_candidates,
            unfilled_entries=unfilled_entries,
            liquidation_count=liquidation_count,
            long_trades=long_trades,
            short_trades=short_trades,
            exposure_time_ms=exposure_time_ms,
        )
        path = {
            "path_index": path_index,
            "path_seed": plan.path_seed,
            "rng_algorithm": plan.rng_algorithm,
            "rng_state_after_sampling": plan.rng_state_after_sampling,
            "rng_state_after_path": rng.state,
            "status": path_status,
            "failure": failure,
            "candidate_universe_sha256": candidate_hash,
            "sample_size": plan.sample_size,
            "sampling_algorithm": plan.sampling_algorithm,
            "selected_timestamps_sha256": plan.selected_timestamps_sha256,
            "selected_timestamps_ms": list(plan.candidate_order_ms),
            "reference_dataset_id": dataset.reference_id,
            "code_revision": code_revision,
            "config_sha256": config_hash,
            "metrics": metrics,
            "candidate_decisions": decisions,
            "trades": trades,
        }
        paths.append(path)
        if path_status in ("completed", "bankrupt"):
            completed_metrics.append(metrics)

    metric_names = (
        "final_equity", "net_return", "max_drawdown", "max_drawdown_duration_ms",
        "net_expectancy_per_completed_trade", "completed_trades", "partial_entry_trades",
        "skipped_candidates",
        "fees_paid", "spread_cost", "impact_cost", "funding_cashflow",
    )
    aggregates: dict[str, Any] = {
        "paths_requested": path_count,
        "paths_completed": len(completed_metrics),
        "paths_failed": path_count - len(completed_metrics),
        "quantile_method": "nearest_rank_p05_p95; arithmetic_median",
    }
    for name in metric_names:
        values = [
            Decimal(item[name]) for item in completed_metrics
            if item.get(name) is not None
        ]
        aggregates[name] = _distribution(values)

    return {
        "status": "COMPLETED" if len(completed_metrics) == path_count else "INCOMPLETE",
        "reference_dataset_id": dataset.reference_id,
        "reference_archive_sha256": dataset.archive_sha256,
        "reference_bundle_manifest_sha256": dataset.bundle_manifest_sha256,
        "candidate_universe_sha256": candidate_hash,
        "candidate_universe_count": len(candidate_timestamps),
        "sample_size_per_path": sample_size_per_path,
        "sampling_algorithm": SAMPLING_ALGORITHM,
        "code_revision": code_revision,
        "config_sha256": config_hash,
        "configuration": config_payload,
        "aggregates": aggregates,
        "paths": paths,
        "limitations": [
            "Current Instrument Metadata and Risk Limit snapshots are not historical snapshots.",
            "Observed 8-hour Funding cadence does not prove historical configured funding interval.",
            "Spread, fixed impact, volume participation and taker fee are scenario assumptions, not measured order-book execution.",
            "OHLC does not reveal tick-level intrabar chronology; ambiguous funding/trigger interactions fail the affected path rather than being guessed.",
            "End-of-data close is synthetic terminal accounting, not an executable liquidity claim.",
        ],
    }
