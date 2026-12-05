# BTCUSDT Futures Core — Architecture Specification

**Document version:** 1.0.0  
**Status:** Design baseline; no live execution  
**Scope:** Bybit V5 USDT linear perpetual futures, BTCUSDT only

## 1. Product objective

Build a research-first algorithmic trading system for BTCUSDT USDT perpetual futures. The system must support both LONG and SHORT positions and must be designed around futures mechanics: leverage, margin, funding, contract quantity rules, mark price, liquidation distance, fees, slippage, and exchange execution state.

The objective is positive risk-adjusted performance over a statistically meaningful out-of-sample sample. A target such as +10% per day is an aspiration to evaluate, not a system requirement, a forecast, or a promise. The strategy must never increase risk or force trades merely to pursue a daily return target.

## 2. Initial scope and exclusions

### Included
- Exchange: Bybit V5.
- Category: `linear`.
- Contract: `BTCUSDT` USDT perpetual.
- Directions: LONG and SHORT.
- Initial research data: closed 15m and 1h candles; later add trades/order-book data only if tests show measurable value.
- Modes, developed in order: historical research → backtest → paper trading → testnet execution → carefully gated live execution.

### Excluded from the first release
- ETHUSDT, SOLUSDT, spot trading, options, cross-exchange execution.
- Grid, martingale, averaging down, and unbounded position pyramiding.
- Machine-learning predictions before a robust, reproducible baseline exists.
- Any live order placement in the current implementation.

## 3. System boundaries and components

Keep components independently testable and prevent strategy code from directly calling exchange endpoints.

1. **Market Data Adapter** — obtains Bybit public data; validates timestamps, candle closure, symbol/category, and data quality.
2. **Market State Builder** — derives features and classifies market regime using only information available at decision time.
3. **Strategy Engine** — emits a typed intent: LONG, SHORT, or NO_TRADE, with rationale and invalidation conditions. It does not size or place orders.
4. **Risk Engine** — validates the intent, computes position size from stop distance and equity, enforces exposure/loss limits, and may veto any trade.
5. **Portfolio / Position Manager** — reconciles intended state with actual exchange position state; prevents duplicate or conflicting entries.
6. **Execution Adapter** — future private Bybit V5 integration; handles precision, order lifecycle, acknowledgements, partial fills, retries, and reconciliation. Must remain disabled until separately approved.
7. **Backtest / Paper Broker** — simulates the same order and risk contracts without private exchange access.
8. **Monitoring and Audit Log** — records every input snapshot, feature set, decision, risk check, order event, fill, fee, funding event, and state transition.

Data flow: Market Data → Market State → Strategy Intent → Risk Approval/Veto → Broker/Execution → Position Reconciliation → Audit & Metrics.

## 4. Trading decision contract

Every evaluation must produce exactly one explicit outcome:
- `LONG`: a long setup is valid.
- `SHORT`: a short setup is valid.
- `NO_TRADE`: no setup, insufficient data, stale data, regime conflict, risk veto, or system fault.

Each non-NO_TRADE intent must include:
- symbol and contract category;
- decision timestamp and source candle close timestamp;
- direction;
- strategy/version identifier;
- entry method and reference price;
- stop/invalidation price;
- target or exit policy;
- estimated reward/risk;
- reason codes and feature snapshot;
- expiry time after which the signal is invalid.

Signals are evaluated only after the relevant candle is confirmed closed. A signal derived from candle N may not be filled earlier than the next executable event. No look-ahead data, future candle values, or unfinished candle close may influence a historical decision.

## 5. Initial research hypothesis (not yet an approved strategy)

Use a multi-timeframe research framework:
- 1h: context / regime classification.
- 15m: setup and entry timing.
- Candidate regimes: directional uptrend, directional downtrend, range, high-volatility / unstable, and unavailable / no-trade.
- Candidate evidence: market structure, realized volatility / ATR, volume expansion, momentum, and distance to recent swing levels.

The first strategy candidate should be simple, deterministic, explainable, and falsifiable. Compare at least:
1. trend continuation after a confirmed pullback;
2. range reversion only when a range is objectively identified;
3. no-trade baseline.

Do not combine many indicators merely to increase the number of conditions. Each feature must have a stated hypothesis and be tested for incremental out-of-sample value. Parameters must be selected on training data and frozen before validation/test periods. Avoid repeated optimization against the same test set.

The existing EMA 20/50 + ATR stop + 2R implementation is only a software baseline. It is not accepted as the production strategy and must not be described as profitable without evidence.

## 6. Futures accounting and execution assumptions

Backtests and paper trading must model:
- linear USDT contract PnL for both directions;
- entry and exit taker/maker fees according to the simulated order type and verified account fee tier;
- adverse slippage and spread, with sensitivity analysis;
- funding payments at the applicable funding timestamps and direction;
- tick size, quantity step, minimum quantity, and minimum notional from current instrument metadata;
- mark price versus last traded price, including mark-price liquidation and trigger semantics;
- partial fills, rejected/cancelled orders, latency, gaps, and stop execution beyond the trigger price.

Never assume funding is zero for a performance claim. If historical funding is missing, mark the result incomplete and do not treat it as decision-grade.

Initial account-mode design preference for a future controlled pilot: isolated margin and one-way position mode to simplify exposure accounting. This is a deployment constraint to verify against current account settings and Bybit support, not something the code may silently change. Initial leverage should be the minimum practical value; leverage is not a strategy signal and must not be used to increase risk budget.

## 7. Risk policy and hard safety invariants

The Risk Engine is independent from the Strategy Engine. It must be able to veto every signal.

Required controls before any paper broker is considered valid:
- fixed maximum risk budget per trade based on equity and stop distance;
- maximum gross notional / leverage;
- maximum open positions (initially one BTCUSDT position);
- daily realized + unrealized loss limit;
- peak-to-trough drawdown circuit breaker;
- minimum stop distance and liquidation-distance safety buffer;
- stale-data and clock-skew checks;
- duplicate-intent / duplicate-order protection using deterministic client order IDs;
- maximum order size and price-deviation guard;
- kill switch that blocks new entries and supports controlled position reduction/closure;
- fail-closed behavior on unknown position state, API errors, missing instrument metadata, or unconfirmed protective orders.

No martingale, no automatic risk increase after losses, no averaging down, and no removal/widening of a protective stop to avoid realizing a loss. A stop order is not assumed to guarantee its trigger price.

All numeric risk limits must be explicit configuration, validated at startup, logged with each decision, and covered by tests. They must be calibrated using drawdown and tail-risk analysis before paper trading; current backtest defaults are not automatically approved risk settings.

## 8. Backtest validity requirements

A strategy result is not decision-grade unless:
- input data is verified, closed, continuous, correctly aligned, and from the intended Bybit linear contract;
- train / validation / final test periods are chronologically separated;
- fees, slippage, spread, and historical funding are included or clearly identified as missing;
- signal timing and order fill timing prevent look-ahead;
- intrabar ambiguity is handled conservatively or resolved with finer-grained data;
- performance includes net return, max drawdown, profit factor, expectancy, win rate, average win/loss, exposure time, turnover, and risk-adjusted metrics;
- results are stable across different market regimes and reasonable parameter perturbations;
- out-of-sample performance is reported separately from in-sample optimization;
- trade-level logs and exact config/data hashes are retained for reproducibility.

Win rate alone is not an acceptance criterion. A high win rate can still lose money if average losses, fees, or tail events dominate.

## 9. Development gates

### Gate A — Specification and contracts
Agree on strategy evaluation timing, state models, risk configuration, and accounting conventions. No exchange order code.

### Gate B — Research strategy
Implement feature calculations and candidate strategy signals as pure deterministic functions. Unit-test boundary conditions and no-look-ahead behavior.

### Gate C — Backtest engine
Extend the current simulator only where required; add realistic funding and execution assumptions, test both LONG and SHORT, and validate against hand-calculated scenarios.

### Gate D — Out-of-sample evaluation
Run walk-forward / chronological validation, regime breakdowns, and sensitivity analysis. Reject unstable or overfit strategies.

### Gate E — Paper trading
Run against live public market data with simulated fills. Compare expected versus observed spread, latency, and market behavior. No private API key required for signal-only paper mode.

### Gate F — Testnet execution
Only after explicit approval: implement private API adapter, position/order reconciliation, protective order verification, restart recovery, and failure injection tests on Bybit testnet.

### Gate G — Live pilot
Separate explicit approval required. Use a dedicated API key with no withdrawal permission, minimum practical capital and leverage, strict loss limits, monitoring, and a tested emergency shutdown. Do not bypass regional or account eligibility restrictions.

A gate cannot be passed solely because code runs; it requires documented evidence and passing tests.

## 10. Current repository baseline and immediate next work

The repository already has:
- Bybit V5 public linear market-data client;
- historical candle downloader and data-quality checks;
- 15m / 1h data support;
- an offline one-symbol backtest baseline with LONG and SHORT EMA-cross signals;
- tests for determinism, candle quality, gaps, and fee accounting;
- live trading disabled and no private order execution implemented.

Immediate next work:
1. Restrict the active research configuration and reporting to BTCUSDT while retaining historical multi-symbol utilities if useful.
2. Audit and improve the backtest accounting before strategy experimentation, especially funding sign/timing, entry/exit slippage accounting, stop/target gaps, and forced end-of-data closure.
3. Introduce explicit market-state and strategy-intent data contracts.
4. Implement and test a first multi-timeframe LONG/SHORT candidate only after the contracts are agreed.
5. Keep all private exchange access and live execution out of scope until later gates.

## 11. Non-negotiable safety rule

Until Gates A–E have passed and a separate explicit authorization is given, the system must not place real orders. `ENABLE_LIVE_TRADING=false` remains the required default. A configuration flag alone must never be treated as proof that live execution is implemented or safe.
