"""Deterministic H2 lifecycle backtest for the frozen Validation interval.

The runner consumes only the frozen Stage 9.2 dataset and the Stage 9.3
execution/risk assumptions. It deliberately refuses dates outside Validation;
the untouched final Test cannot be opened through this entry point.
"""
from __future__ import annotations

import hashlib
import json
from bisect import bisect_left, bisect_right
from decimal import Decimal
from typing import Any

from src.backtesting.h2_strategy import (
    INTERVAL_15M_MS,
    build_h2_features,
    evaluate_h2_signal,
)
from src.backtesting.strategy_contract import StrategyDecision
from src.backtesting.ledger import LedgerConfig
from src.backtesting.lifecycle_simulation import (
    ValidatedExecutionMarketSeries,
    ValidatedFundingSeries,
    run_unified_lifecycle_simulation,
)
from src.backtesting.partial_fills import Fill
from src.backtesting.protective_exits import ProtectiveExitConfig
from src.backtesting.research_baselines import maximum_drawdown
from src.backtesting.research_dataset import FrozenResearchDataset
from src.backtesting.risk_sizing import calculate_risk_limited_quantity
from src.backtesting.stage_9_3_execution import stage_93_execution_assumptions

_INITIAL_CAPITAL = Decimal("10000")
_RISK_FRACTION = Decimal("0.005")
_MAX_LEVERAGE = Decimal("2")
_TWO_R = Decimal("2")
_ZERO = Decimal("0")
_BPS = Decimal("10000")
_DAY_MS = 86_400_000
_VALIDATION_START_MS = 1_764_979_200_000  # 2025-12-06T00:00:00Z
_VALIDATION_END_MS = 1_780_704_000_000    # 2026-06-06T00:00:00Z


def _fill_record(fill: Fill) -> dict[str, Any]:
    return {
        "timestamp_ms": fill.timestamp_ms,
        "order_side": fill.order_side,
        "quantity": str(fill.quantity),
        "reference_price": str(fill.reference_open),
        "execution_price": str(fill.execution_price),
        "fee": str(fill.fee),
        "spread_bps": str(fill.spread_bps),
        "impact_bps": str(fill.impact_bps),
        "participation_rate": str(fill.participation_rate),
    }


def run_h2_validation_backtest(
    dataset: FrozenResearchDataset,
    *,
    code_revision: str,
    evaluation_start_ms: int = _VALIDATION_START_MS,
    evaluation_end_ms: int = _VALIDATION_END_MS,
    stressed_costs: bool = False,
) -> dict[str, Any]:
    """Run H2 on a Validation subrange; earlier candles provide causal lookback only."""
    if not isinstance(code_revision, str) or not code_revision:
        raise ValueError("code_revision must be a non-empty string")
    if not isinstance(stressed_costs, bool):
        raise ValueError("stressed_costs must be a boolean")
    if (
        isinstance(evaluation_start_ms, bool)
        or isinstance(evaluation_end_ms, bool)
        or not isinstance(evaluation_start_ms, int)
        or not isinstance(evaluation_end_ms, int)
        or evaluation_start_ms < _VALIDATION_START_MS
        or evaluation_end_ms > _VALIDATION_END_MS
        or evaluation_end_ms <= evaluation_start_ms
        or evaluation_start_ms % INTERVAL_15M_MS
        or evaluation_end_ms % INTERVAL_15M_MS
    ):
        raise ValueError("evaluation range must be an aligned half-open subrange of frozen Validation")
    if (
        evaluation_start_ms < dataset.start_time_ms
        or evaluation_end_ms > dataset.end_time_ms_exclusive
    ):
        raise ValueError("evaluation range is outside the frozen dataset")

    full_open_times = tuple(row.open_time_ms for row in dataset.last_price_15m)
    end_index = bisect_left(full_open_times, evaluation_end_ms)
    # Do not even calculate features from candles at or after the evaluation
    # boundary. This keeps the final Test outside the Validation computation.
    rows_15m, features = build_h2_features(dataset.last_price_15m[:end_index])
    open_times = tuple(row.open_time_ms for row in rows_15m)
    paired = dataset.paired_15m[:end_index]
    if (
        len(paired) != len(rows_15m)
        or tuple(row.last_price.timestamp_ms for row in paired) != open_times
    ):
        raise ValueError("paired execution candles do not align with Last Price 15m")
    signal_start_index = bisect_left(
        open_times, evaluation_start_ms - INTERVAL_15M_MS
    )
    signal_stop_index = bisect_left(
        open_times, evaluation_end_ms - INTERVAL_15M_MS
    )
    if end_index <= signal_start_index + 1:
        raise ValueError("Validation range contains no executable 15m candle")
    market_series = ValidatedExecutionMarketSeries(
        paired[:end_index], INTERVAL_15M_MS
    )
    # Evaluation windows are half-open. In particular, do not consume the
    # funding event at Validation/Test or walk-forward fold end boundaries.
    funding_series = ValidatedFundingSeries(tuple(
        event for event in dataset.funding_events
        if event.timestamp_ms < evaluation_end_ms
    ))
    assumptions = stage_93_execution_assumptions()
    partial_fill = assumptions.partial_fill_config(stressed=stressed_costs)
    liquidation = assumptions.liquidation_config(stressed=stressed_costs)
    spread_bps = partial_fill.fixed_spread_bps
    impact_bps = partial_fill.fixed_impact_bps
    if impact_bps is None:
        raise ValueError("fixed impact assumption is required")

    config = {
        "strategy_id": "H2",
        "strategy_version": "1.0.0",
        "donchian_lookback_closed_candles": 32,
        "volume_lookback_closed_candles": 20,
        "minimum_volume_multiple": "1.50",
        "long_close_location_min": "0.75",
        "short_close_location_max": "0.25",
        "rolling_windows_exclude_signal_candle": True,
        "initial_capital_usdt": str(_INITIAL_CAPITAL),
        "risk_fraction": str(_RISK_FRACTION),
        "max_leverage": str(_MAX_LEVERAGE),
        "margin_mode": "isolated",
        "position_mode": "one_way",
        "take_profit_r_multiple": str(_TWO_R),
        "execution_assumptions_version": assumptions.version,
        "entry_participation_rate": str(partial_fill.entry_participation_rate),
        "protective_exit_participation_rate": str(partial_fill.stop_exit_participation_rate),
        "max_partial_fill_candles": partial_fill.max_candles,
        "taker_fee_rate": str(partial_fill.fee_rate),
        "spread_bps_per_fill": str(spread_bps),
        "fixed_impact_bps_per_fill": str(impact_bps),
        "stressed_costs": stressed_costs,
        "end_of_data_policy": assumptions.end_of_data_policy,
        "funding_policy": "explicit_events_boundary_after_prior_candle_before_next_open_fills_v2_half_open_end",
        "evaluation_start_ms": evaluation_start_ms,
        "evaluation_end_ms_exclusive": evaluation_end_ms,
        "signal_execution": "close_N_then_open_N_plus_1",
        "signal_price_source": "last_price",
        "execution_price_source": "last_price",
        "risk_price_source": "mark_price",
        "funding_settlement_price": "mark_price_15m_open",
        "category": "linear",
        "symbol": "BTCUSDT",
        "risk_limit_snapshot_retrieved_at": dataset.risk_limit_snapshot_retrieved_at,
        "instrument_snapshot_retrieved_at": dataset.instrument_snapshot_retrieved_at,
    }
    config_sha256 = hashlib.sha256(
        json.dumps(config, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    equity = _INITIAL_CAPITAL
    equity_curve: list[Decimal] = [equity]
    gross_pnl = fees_paid = spread_cost = impact_cost = funding_cashflow = turnover = _ZERO
    completed_trades = accepted_signals = rejected_signals = unfilled_entries = 0
    long_trades = short_trades = liquidation_count = 0
    winning_trades = losing_trades = breakeven_trades = 0
    gross_winning_pnl = gross_losing_pnl = _ZERO
    no_trade_reasons: dict[str, int] = {}
    risk_rejections: dict[str, int] = {}
    trades: list[dict[str, Any]] = []
    daily: dict[int, dict[str, Decimal | int]] = {}
    index = signal_start_index

    while index < signal_stop_index and equity > _ZERO:
        signal = evaluate_h2_signal(
            candles_15m=rows_15m,
            features=features,
            index_15m=index,
        )
        decision = StrategyDecision(
            strategy_id=signal.strategy_id,
            strategy_version=signal.strategy_version,
            decision=signal.decision,
            source_candle_open_ms=signal.source_15m_open_ms,
            decision_timestamp_ms=signal.decision_timestamp_ms,
            reason_code=signal.reason_code,
        )
        if decision.decision == "NO_TRADE":
            no_trade_reasons[decision.reason_code] = no_trade_reasons.get(decision.reason_code, 0) + 1
            index += 1
            continue

        side = decision.decision
        stop = rows_15m[index].low if side == "LONG" else rows_15m[index].high
        execution_index = index + 1
        if execution_index >= end_index:
            rejected_signals += 1
            risk_rejections["no_next_execution_candle"] = (
                risk_rejections.get("no_next_execution_candle", 0) + 1
            )
            index += 1
            continue

        quantity, estimated_entry, rejection = calculate_risk_limited_quantity(
            equity=equity,
            side=side,
            stop_price=stop,
            entry_reference=rows_15m[execution_index].open,
            instrument=dataset.instrument,
            risk_tiers=dataset.risk_tiers,
            risk_fraction=_RISK_FRACTION,
            max_leverage=_MAX_LEVERAGE,
            spread_bps=spread_bps,
            impact_bps=impact_bps,
        )
        if rejection is not None or quantity is None or estimated_entry is None:
            rejected_signals += 1
            reason = rejection or "position_size_unavailable"
            risk_rejections[reason] = risk_rejections.get(reason, 0) + 1
            index += 1
            continue

        accepted_signals += 1
        ledger_config = LedgerConfig(
            initial_balance=equity,
            leverage=_MAX_LEVERAGE,
            taker_fee_rate=assumptions.taker_fee_rate,
            instrument=dataset.instrument,
            risk_tiers=dataset.risk_tiers,
        )
        result = run_unified_lifecycle_simulation(
            intent=decision.to_entry_intent(
                interval_ms=INTERVAL_15M_MS,
                quantity=quantity,
            ),
            market_bars=market_series,
            market_bars_start_index=execution_index,
            prior_mark_price_close=paired[index].mark_price.close,
            interval_ms=INTERVAL_15M_MS,
            ledger_config=ledger_config,
            partial_fill=partial_fill,
            protective=ProtectiveExitConfig(
                stop_loss_price=stop,
                stop_loss_source="last_price",
            ),
            liquidation=liquidation,
            take_profit_r_multiple=_TWO_R,
            close_at_end=True,
            funding_events=funding_series,
        )
        if result.final_position_quantity != _ZERO:
            raise RuntimeError("H2 lifecycle returned a non-flat terminal position")

        all_fills = (
            list(result.entry_fills)
            + list(result.protective_fills)
            + [fill for item in result.liquidation_results for fill in item.fills]
            + ([result.terminal_close_fill] if result.terminal_close_fill is not None else [])
        )
        previous_equity = equity
        equity = result.ledger.final.equity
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
        for snapshot in result.ledger.snapshots:
            equity_curve.append(snapshot.equity)

        if result.filled_entry_quantity == _ZERO:
            unfilled_entries += 1
            terminal_timestamp = (
                result.transitions[-1].timestamp_ms
                if result.transitions else rows_15m[min(end_index - 1, execution_index)].open_time_ms
            )
            trades.append({
                "signal_timestamp_ms": signal.decision_timestamp_ms,
                "side": side,
                "status": result.status,
                "entry_order_status": result.entry_order_status,
                "quantity": str(quantity),
                "estimated_entry_price": str(estimated_entry),
                "stop_loss_price": str(stop),
                "net_pnl": str(trade_net),
                "completed": False,
                "reason": "entry_unfilled",
            })
            index = max(index + 1, bisect_right(open_times, terminal_timestamp))
            continue
        if result.status not in ("closed", "liquidated"):
            raise RuntimeError(f"H2 lifecycle did not reach a terminal state: {result.status}")

        completed_trades += 1
        if trade_net > _ZERO:
            winning_trades += 1
            gross_winning_pnl += trade_net
        elif trade_net < _ZERO:
            losing_trades += 1
            gross_losing_pnl += abs(trade_net)
        else:
            breakeven_trades += 1
        long_trades += int(side == "LONG")
        short_trades += int(side == "SHORT")
        first_entry_ms = min(fill.timestamp_ms for fill in result.entry_fills)
        if result.terminal_close_fill is not None:
            exit_timestamp_ms = result.terminal_close_fill.timestamp_ms
            exit_candle_open_ms = evaluation_end_ms - INTERVAL_15M_MS
        else:
            exit_timestamp_ms = result.transitions[-1].timestamp_ms
            exit_candle_open_ms = (
                result.arbitration_results[-1].timestamp_ms
                if result.arbitration_results and result.arbitration_results[-1].timestamp_ms is not None
                else exit_timestamp_ms
            )
        daily_timestamp = min(exit_timestamp_ms, evaluation_end_ms - 1)
        day_start = (daily_timestamp // _DAY_MS) * _DAY_MS
        day = daily.setdefault(day_start, {"net_pnl": _ZERO, "completed_trades": 0})
        day["net_pnl"] = Decimal(day["net_pnl"]) + trade_net
        day["completed_trades"] = int(day["completed_trades"]) + 1

        trades.append({
            "signal_timestamp_ms": signal.decision_timestamp_ms,
            "signal_candle_open_ms": signal.source_15m_open_ms,
            "prior_high_32": str(signal.prior_high_32),
            "prior_low_32": str(signal.prior_low_32),
            "prior_mean_volume_20": str(signal.prior_mean_volume_20),
            "volume_ratio": str(signal.volume_ratio),
            "close_location": str(signal.close_location),
            "side": side,
            "reason_code": signal.reason_code,
            "status": result.status,
            "entry_order_status": result.entry_order_status,
            "requested_quantity": str(quantity),
            "filled_entry_quantity": str(result.filled_entry_quantity),
            "partial_entry": result.filled_entry_quantity < result.normalized_entry_quantity,
            "estimated_entry_price": str(estimated_entry),
            "average_entry_fill_price": str(
                sum((fill.quantity * fill.execution_price for fill in result.entry_fills), _ZERO)
                / result.filled_entry_quantity
            ),
            "stop_loss_price": str(stop),
            "take_profit_r_multiple": str(_TWO_R),
            "entry_timestamp_ms": first_entry_ms,
            "exit_timestamp_ms": exit_timestamp_ms,
            "exit_candle_open_ms": exit_candle_open_ms,
            "net_pnl": str(trade_net),
            "gross_pnl": str(trade_gross),
            "fees_paid": str(trade_fees),
            "spread_cost": str(trade_spread),
            "impact_cost": str(trade_impact),
            "funding_cashflow": str(trade_funding),
            "liquidation_count": len(result.liquidation_results),
            "terminal_close": result.terminal_close_fill is not None,
            "funding_event_ids": list(result.funding_event_ids),
            "fills": [_fill_record(fill) for fill in all_fills],
        })
        if equity <= _ZERO:
            break
        index = max(index + 1, bisect_right(open_times, exit_candle_open_ms))

    start_day = (evaluation_start_ms // _DAY_MS) * _DAY_MS
    last_day = ((evaluation_end_ms - 1) // _DAY_MS) * _DAY_MS
    daily_series = []
    for day_start in range(start_day, last_day + 1, _DAY_MS):
        item = daily.get(day_start, {"net_pnl": _ZERO, "completed_trades": 0})
        daily_series.append({
            "day_start_ms": day_start,
            "net_pnl": str(item["net_pnl"]),
            "completed_trades": int(item["completed_trades"]),
        })

    net_pnl = equity - _INITIAL_CAPITAL
    return {
        "status": "COMPLETED",
        "strategy_id": "H2",
        "strategy_version": "1.0.0",
        "reference_dataset_id": dataset.reference_id,
        "reference_archive_sha256": dataset.archive_sha256,
        "reference_bundle_manifest_sha256": dataset.bundle_manifest_sha256,
        "code_revision": code_revision,
        "config_sha256": config_sha256,
        "configuration": config,
        "evaluation_partition": "validation",
        "evaluation_start_ms": evaluation_start_ms,
        "evaluation_end_ms_exclusive": evaluation_end_ms,
        "initial_equity": str(_INITIAL_CAPITAL),
        "final_equity": str(equity),
        "net_pnl": str(net_pnl),
        "net_return": str(net_pnl / _INITIAL_CAPITAL),
        "gross_pnl": str(gross_pnl),
        "fees_paid": str(fees_paid),
        "spread_cost": str(spread_cost),
        "impact_cost": str(impact_cost),
        "funding_cashflow": str(funding_cashflow),
        "turnover_usdt": str(turnover),
        "max_drawdown": str(maximum_drawdown(equity_curve)),
        "completed_trades": completed_trades,
        "winning_trades": winning_trades,
        "losing_trades": losing_trades,
        "breakeven_trades": breakeven_trades,
        "gross_winning_net_pnl": str(gross_winning_pnl),
        "gross_losing_net_pnl": str(gross_losing_pnl),
        "profit_factor": (
            str(gross_winning_pnl / gross_losing_pnl)
            if gross_losing_pnl > _ZERO else None
        ),
        "profit_factor_status": (
            "DEFINED" if gross_losing_pnl > _ZERO
            else "NO_LOSING_TRADES" if completed_trades else "NO_COMPLETED_TRADES"
        ),
        "accepted_signals": accepted_signals,
        "rejected_signals": rejected_signals,
        "unfilled_entries": unfilled_entries,
        "long_trades": long_trades,
        "short_trades": short_trades,
        "liquidation_count": liquidation_count,
        "net_expectancy_per_completed_trade": (
            str(net_pnl / Decimal(completed_trades)) if completed_trades else None
        ),
        "no_trade_reasons": no_trade_reasons,
        "risk_rejections": risk_rejections,
        "daily_trade_closure_attribution": daily_series,
        "daily_attribution_is_bootstrap_input": False,
        "trades": trades,
        "limitations": [
            "Current Instrument Metadata and Risk Limit snapshots are not historical snapshots.",
            "Observed Funding timestamps do not prove historical configured Funding interval.",
            "Spread, fixed impact, volume participation and taker fee are scenario assumptions, not measured order-book execution.",
            "OHLC does not reveal tick-level intrabar chronology; conservative lifecycle arbitration applies.",
            "End-of-data close is synthetic terminal accounting, not an executable liquidity claim.",
            "Daily net PnL is attributed to the UTC day of trade closure; zero-trade calendar days are retained.",
        ],
    }
