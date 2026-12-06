"""Conservative candle-based backtesting engine for linear USDT perpetuals.

Signals are evaluated after candle close and filled at the next candle open.
If stop-loss and take-profit are both touched within one candle, stop-loss wins.
This is a research simulator, not a live execution system.
"""
from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Literal

Side = Literal[1, -1]


@dataclass(frozen=True, slots=True)
class Bar:
    timestamp_ms: int
    symbol: str
    open: float
    high: float
    low: float
    close: float
    quality_status: str = "valid"


@dataclass(frozen=True, slots=True)
class FundingEvent:
    """Historical funding settlement with its actual timestamp and mark price."""
    timestamp_ms: int
    rate: float
    mark_price: float


@dataclass(frozen=True, slots=True)
class BacktestConfig:
    initial_equity: float = 10_000.0
    risk_per_trade: float = 0.005
    max_leverage: float = 3.0
    fee_rate: float = 0.00055
    slippage_rate: float = 0.0002
    atr_period: int = 14
    stop_atr_multiple: float = 2.0
    reward_risk: float = 2.0
    fast_ema: int = 20
    slow_ema: int = 50
    funding_events: tuple[FundingEvent, ...] = ()

    def __post_init__(self) -> None:
        if self.initial_equity <= 0:
            raise ValueError("initial_equity must be positive")
        if not 0 < self.risk_per_trade <= 0.02:
            raise ValueError("risk_per_trade must be in (0, 0.02]")
        if self.max_leverage <= 0 or self.max_leverage > 3:
            raise ValueError("max_leverage must be in (0, 3]")
        if not 0 <= self.fee_rate < 0.01 or not 0 <= self.slippage_rate < 0.01:
            raise ValueError("fee_rate and slippage_rate must be in [0, 0.01)")
        if self.atr_period < 2 or self.fast_ema < 2 or self.slow_ema <= self.fast_ema:
            raise ValueError("invalid indicator periods")
        if self.stop_atr_multiple <= 0 or self.reward_risk <= 0:
            raise ValueError("stop and reward-risk multiples must be positive")
        previous_timestamp = -1
        for event in self.funding_events:
            if event.timestamp_ms <= previous_timestamp:
                raise ValueError("funding events must be strictly ordered and unique")
            if not math.isfinite(event.rate) or not math.isfinite(event.mark_price) or event.mark_price <= 0:
                raise ValueError("funding events require a finite rate and positive mark price")
            previous_timestamp = event.timestamp_ms


@dataclass(frozen=True, slots=True)
class Trade:
    symbol: str
    side: str
    entry_time_ms: int
    exit_time_ms: int
    entry_price: float
    exit_price: float
    quantity: float
    gross_pnl: float
    fees: float
    slippage_cost_estimate: float
    funding: float
    net_pnl: float
    exit_reason: str


@dataclass(frozen=True, slots=True)
class BacktestResult:
    symbol: str
    initial_equity: float
    final_equity: float
    net_return_pct: float
    max_drawdown_pct: float
    trades: tuple[Trade, ...]
    win_rate_pct: float
    profit_factor: float
    expectancy: float


def load_csv(path: str | Path, *, require_verified: bool = True) -> list[Bar]:
    """Load a single-symbol CSV and reject unverified, malformed or duplicate rows."""
    bars: list[Bar] = []
    with Path(path).open("r", newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        required = {"timestamp_ms", "symbol", "open", "high", "low", "close", "quality_status"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError(f"CSV must contain columns: {', '.join(sorted(required))}")
        for row in reader:
            status = (row.get("quality_status") or "").strip().lower()
            if require_verified and status != "valid":
                raise ValueError(f"non-verified row encountered: {status or 'missing status'}")
            try:
                bar = Bar(
                    timestamp_ms=int(row["timestamp_ms"]), symbol=row["symbol"].strip(),
                    open=float(row["open"]), high=float(row["high"]),
                    low=float(row["low"]), close=float(row["close"]), quality_status=status,
                )
            except (TypeError, ValueError, KeyError) as exc:
                raise ValueError(f"invalid candle row: {row}") from exc
            values = (bar.open, bar.high, bar.low, bar.close)
            if not all(math.isfinite(value) and value > 0 for value in values):
                raise ValueError(f"non-finite or non-positive OHLC at {bar.timestamp_ms}")
            if bar.high < max(bar.open, bar.close) or bar.low > min(bar.open, bar.close) or bar.high < bar.low:
                raise ValueError(f"invalid OHLC at {bar.timestamp_ms}")
            bars.append(bar)
    if not bars:
        raise ValueError("CSV contains no candles")
    symbols = {bar.symbol for bar in bars}
    if len(symbols) != 1:
        raise ValueError("one CSV must contain exactly one symbol")
    bars.sort(key=lambda bar: bar.timestamp_ms)
    timestamps = [bar.timestamp_ms for bar in bars]
    if len(timestamps) != len(set(timestamps)):
        raise ValueError("duplicate candle timestamps")
    return bars


def _ema(values: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(values)
    if len(values) < period:
        return result
    alpha = 2.0 / (period + 1)
    current = sum(values[:period]) / period
    result[period - 1] = current
    for index in range(period, len(values)):
        current = alpha * values[index] + (1 - alpha) * current
        result[index] = current
    return result


def _atr(bars: list[Bar], period: int) -> list[float | None]:
    true_ranges: list[float] = []
    for index, bar in enumerate(bars):
        if index == 0:
            true_ranges.append(bar.high - bar.low)
        else:
            previous_close = bars[index - 1].close
            true_ranges.append(max(bar.high - bar.low, abs(bar.high - previous_close), abs(bar.low - previous_close)))
    result: list[float | None] = [None] * len(bars)
    if len(bars) < period:
        return result
    current = sum(true_ranges[:period]) / period
    result[period - 1] = current
    for index in range(period, len(bars)):
        current = ((period - 1) * current + true_ranges[index]) / period
        result[index] = current
    return result



def _resolve_intrabar_exit(
    side: Side,
    open_price: float,
    high_price: float,
    low_price: float,
    stop_price: float,
    target_price: float,
) -> tuple[float, str] | None:
    """Resolve candle exits without assuming an unknowable intrabar price path.

    Gaps fill at the candle open. If both barriers are touched, stop wins.
    """
    if side == 1:
        if open_price <= stop_price:
            return open_price, "stop_gap"
        if open_price >= target_price:
            return open_price, "target_gap"
        if low_price <= stop_price:
            return stop_price, "stop"
        if high_price >= target_price:
            return target_price, "target"
    elif side == -1:
        if open_price >= stop_price:
            return open_price, "stop_gap"
        if open_price <= target_price:
            return open_price, "target_gap"
        if high_price >= stop_price:
            return stop_price, "stop"
        if low_price <= target_price:
            return target_price, "target"
    else:
        raise ValueError("side must be 1 (LONG) or -1 (SHORT)")
    return None


def _estimate_stop_risk_per_unit(
    entry_price: float,
    stop_price: float,
    side: Side,
    fee_rate: float,
    slippage_rate: float,
) -> tuple[float, float]:
    """Return adverse stop fill and total per-unit loss including both fees.

    Entry slippage is already embedded in the actual entry fill. Stop slippage
    is embedded in the adverse stop fill. Neither is added a second time.
    """
    expected_stop_fill = stop_price * (
        1 - slippage_rate if side == 1 else 1 + slippage_rate
    )
    price_loss = abs(entry_price - expected_stop_fill)
    fees = entry_price * fee_rate + expected_stop_fill * fee_rate
    return expected_stop_fill, price_loss + fees




def _funding_cashflow(
    position: dict,
    bar: Bar,
    config: BacktestConfig,
    interval_ms: int,
    *,
    intrabar_exit: bool = False,
) -> float:
    """Return funding cashflows through this candle's close.

    Candle timestamps are open times. If an exit occurs inside a candle,
    OHLC cannot establish whether a settlement later in that candle preceded
    the exit. In that ambiguous case, include adverse funding payments but
    suppress favorable funding credits. A position surviving the candle, or
    an explicit end-of-data close at its close, receives the full cashflow.
    """
    if interval_ms <= 0:
        raise ValueError("interval_ms must be positive")
    bar_end_ms = bar.timestamp_ms + interval_ms
    total = 0.0
    for event in config.funding_events:
        if not (
            position["entry_time_ms"] < event.timestamp_ms <= bar_end_ms
        ):
            continue
        cashflow = (
            position["quantity"] * event.mark_price * event.rate
            * position["side"]
        )
        if intrabar_exit and event.timestamp_ms > bar.timestamp_ms and cashflow < 0:
            continue
        total += cashflow
    return total

def _mark_position_equity(
    base_equity: float,
    position: dict,
    bar: Bar,
    config: BacktestConfig,
    interval_ms: int,
    *,
    favorable: bool,
) -> float:
    """Mark equity at a favorable or adverse last-price candle extreme."""
    side: Side = position["side"]
    valuation_price = (
        (bar.high if side == 1 else bar.low)
        if favorable
        else (bar.low if side == 1 else bar.high)
    )
    unrealized = position["quantity"] * (
        valuation_price - position["entry_price"]
    ) * side
    estimated_exit_fee = position["quantity"] * valuation_price * config.fee_rate
    accrued_funding = _funding_cashflow(
        position, bar, config, interval_ms
    )
    return (
        base_equity + unrealized - position["entry_fee"]
        - estimated_exit_fee - accrued_funding
    )

def run_backtest(bars: Iterable[Bar], config: BacktestConfig | None = None) -> BacktestResult:
    """Run one-symbol EMA crossover baseline with ATR stop and fixed-R target."""
    cfg = config or BacktestConfig()
    rows = sorted(list(bars), key=lambda bar: bar.timestamp_ms)
    if len(rows) < max(cfg.slow_ema, cfg.atr_period) + 2:
        raise ValueError("not enough candles for configured indicators")
    symbol_set = {bar.symbol for bar in rows}
    if len(symbol_set) != 1:
        raise ValueError("run_backtest accepts exactly one symbol")
    for bar in rows:
        if bar.quality_status != "valid":
            raise ValueError("backtest accepts only quality_status=valid candles")
        values = (bar.open, bar.high, bar.low, bar.close)
        if not all(math.isfinite(value) and value > 0 for value in values):
            raise ValueError(f"non-finite or non-positive OHLC at {bar.timestamp_ms}")
        if bar.high < max(bar.open, bar.close) or bar.low > min(bar.open, bar.close) or bar.high < bar.low:
            raise ValueError(f"invalid OHLC at {bar.timestamp_ms}")
    timestamps = [bar.timestamp_ms for bar in rows]
    if len(timestamps) != len(set(timestamps)):
        raise ValueError("duplicate candle timestamps")
    intervals = {right - left for left, right in zip(timestamps, timestamps[1:])}
    if len(intervals) != 1 or next(iter(intervals)) <= 0:
        raise ValueError("candles must form a continuous, evenly spaced time series")

    closes = [bar.close for bar in rows]
    fast = _ema(closes, cfg.fast_ema)
    slow = _ema(closes, cfg.slow_ema)
    atr = _atr(rows, cfg.atr_period)
    equity = cfg.initial_equity
    peak = equity
    max_drawdown = 0.0
    trades: list[Trade] = []
    position: dict | None = None
    pending: tuple[Side, float] | None = None

    bar_interval_ms = next(iter(intervals))

    def close_position(
        bar: Bar,
        raw_price: float,
        reason: str,
        *,
        intrabar_exit: bool = False,
    ) -> None:
        nonlocal equity, position
        assert position is not None
        side: Side = position["side"]
        exit_price = raw_price * (1 - cfg.slippage_rate if side == 1 else 1 + cfg.slippage_rate)
        gross = position["quantity"] * (exit_price - position["entry_price"]) * side
        exit_fee = position["quantity"] * exit_price * cfg.fee_rate
        # Positive rates charge longs and credit shorts. Use actual historical
        # settlement timestamps and mark prices, not an assumed 8-hour cadence.
        # Exclude entry exactly at settlement: candle data cannot prove eligibility.
        funding = _funding_cashflow(
            position, bar, cfg, bar_interval_ms,
            intrabar_exit=intrabar_exit,
        )
        fees = position["entry_fee"] + exit_fee
        net = gross - fees - funding
        equity += net
        trades.append(Trade(
            symbol=bar.symbol, side="LONG" if side == 1 else "SHORT",
            entry_time_ms=position["entry_time_ms"], exit_time_ms=bar.timestamp_ms,
            entry_price=position["entry_price"], exit_price=exit_price,
            quantity=position["quantity"], gross_pnl=gross, fees=fees,
            slippage_cost_estimate=position["slippage_cost"] + position["quantity"] * raw_price * cfg.slippage_rate,
            funding=funding, net_pnl=net, exit_reason=reason,
        ))
        position = None

    for index, bar in enumerate(rows):
        # Execute a signal generated on the previous candle at this candle's open.
        if pending is not None and position is None:
            side, stop_distance = pending
            pending = None
            entry = bar.open * (1 + cfg.slippage_rate if side == 1 else 1 - cfg.slippage_rate)
            stop = entry - stop_distance * side
            target = entry + stop_distance * cfg.reward_risk * side
            risk_budget = max(0.0, equity) * cfg.risk_per_trade
            # Include adverse entry/stop slippage and entry/exit fees in the
            # per-unit risk budget; avoid sizing to the raw ATR distance only.
            expected_stop_fill, risk_per_unit = _estimate_stop_risk_per_unit(
                entry, stop, side, cfg.fee_rate, cfg.slippage_rate
            )
            quantity_by_risk = risk_budget / risk_per_unit if risk_per_unit > 0 else 0.0
            quantity_by_leverage = max(0.0, equity) * cfg.max_leverage / entry
            quantity = min(quantity_by_risk, quantity_by_leverage)
            if quantity > 0:
                entry_fee = quantity * entry * cfg.fee_rate
                entry_slippage = quantity * abs(entry - bar.open)
                position = {
                    "side": side, "entry_price": entry, "entry_time_ms": bar.timestamp_ms,
                    "stop": stop, "target": target, "quantity": quantity,
                    "entry_fee": entry_fee, "slippage_cost": entry_slippage,
                }

        # Conservative intrabar fill: gap at open first, then stop before target.
        if position is not None:
            side = position["side"]
            stop = position["stop"]
            target = position["target"]
            resolved_exit = _resolve_intrabar_exit(
                side, bar.open, bar.high, bar.low, stop, target
            )
            if resolved_exit is not None:
                raw_exit_price, exit_reason = resolved_exit
                close_position(
                    bar, raw_exit_price, exit_reason, intrabar_exit=True
                )

        # Mark open risk to the adverse intrabar extreme. This conservative
        # mark-to-market includes entry fee, estimated exit fee and accrued funding.
        if position is not None:
            # Unknown intrabar path: conservatively allow the favorable extreme
            # to establish a peak, then measure drawdown at the adverse extreme.
            favorable_equity = _mark_position_equity(
                equity, position, bar, cfg, bar_interval_ms, favorable=True
            )
            adverse_equity = _mark_position_equity(
                equity, position, bar, cfg, bar_interval_ms, favorable=False
            )
            peak = max(peak, favorable_equity)
            if peak > 0:
                max_drawdown = max(
                    max_drawdown, (peak - adverse_equity) / peak
                )
        else:
            peak = max(peak, equity)
            if peak > 0:
                max_drawdown = max(
                    max_drawdown, (peak - equity) / peak
                )

        # Signal is known only after this candle has closed; never fill on same bar.
        if position is None and index + 1 < len(rows) and fast[index] is not None and slow[index] is not None and fast[index - 1] is not None and slow[index - 1] is not None and atr[index] is not None:
            previous_diff = fast[index - 1] - slow[index - 1]
            current_diff = fast[index] - slow[index]
            if previous_diff <= 0 < current_diff:
                pending = (1, atr[index] * cfg.stop_atr_multiple)
            elif previous_diff >= 0 > current_diff:
                pending = (-1, atr[index] * cfg.stop_atr_multiple)

    if position is not None:
        close_position(rows[-1], rows[-1].close, "end_of_data")
        peak = max(peak, equity)
        if peak > 0:
            max_drawdown = max(max_drawdown, (peak - equity) / peak)

    wins = [trade.net_pnl for trade in trades if trade.net_pnl > 0]
    losses = [-trade.net_pnl for trade in trades if trade.net_pnl < 0]
    gross_losses = sum(losses)
    gross_wins = sum(wins)
    profit_factor = gross_wins / gross_losses if gross_losses else (math.inf if gross_wins else 0.0)
    return BacktestResult(
        symbol=rows[0].symbol, initial_equity=cfg.initial_equity, final_equity=equity,
        net_return_pct=(equity / cfg.initial_equity - 1) * 100,
        max_drawdown_pct=max_drawdown * 100, trades=tuple(trades),
        win_rate_pct=(len(wins) / len(trades) * 100) if trades else 0.0,
        profit_factor=profit_factor,
        expectancy=(sum(trade.net_pnl for trade in trades) / len(trades)) if trades else 0.0,
    )


def result_to_dict(result: BacktestResult) -> dict:
    """Return a JSON-serializable summary (trade details are included)."""
    return {
        "symbol": result.symbol, "initial_equity": result.initial_equity,
        "final_equity": result.final_equity, "net_return_pct": result.net_return_pct,
        "max_drawdown_pct": result.max_drawdown_pct, "trade_count": len(result.trades),
        "win_rate_pct": result.win_rate_pct,
        "profit_factor": result.profit_factor if math.isfinite(result.profit_factor) else None,
        "expectancy": result.expectancy,
        "trades": [trade.__dict__ if hasattr(trade, "__dict__") else {
            field: getattr(trade, field) for field in trade.__dataclass_fields__
        } for trade in result.trades],
    }
