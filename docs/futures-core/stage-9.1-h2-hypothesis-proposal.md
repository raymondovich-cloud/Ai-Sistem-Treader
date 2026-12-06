# Stage 9.1 — H2 hypothesis specification and registration

**Status:** IMPLEMENTED_NOT_EVALUATED — signal engine and Validation-only runner implemented; historical evaluation not run  
**Hypothesis ID/version:** H2 / 1.0.0 (registered)  
**Prepared:** 2026-12-06  
**Scope:** Bybit V5, BTCUSDT USDT linear perpetual, historical research only  
**Precondition:** H1 v1 remains immutable and REJECTED_ON_VALIDATION. This proposal does not modify H1 code, parameters, reports, or disposition.

> User approval recorded 2026-12-06. H2 v1 is registered in `research-results/hypotheses/H2-v1.json`. The user subsequently authorized implementation and deterministic synthetic unit/integration tests. The H2 signal engine and Validation-only lifecycle runner are implemented. No historical dataset backtest, Validation run, parameter search, or Test access has been authorized or performed.

## 1. Falsifiable hypothesis

A confirmed 15-minute Donchian-channel breakout accompanied by unusually high Last Price traded volume and a close near the breakout candle extreme has positive net expectancy on BTCUSDT after the already-frozen conservative fee, spread, impact, funding, and futures-risk assumptions.

H2 tests a breakout mechanism. It is intentionally distinct from H1's hourly trend-context / 15-minute EMA pullback-recapture mechanism.

## 2. Frozen research boundary (proposed inheritance)

- Exchange/category/symbol: Bybit V5 / `linear` / BTCUSDT.
- Dataset: `BYBIT_BTCUSDT_LINEAR_730D_2024-12-06_2026-12-06_V1`, archive SHA-256 `8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf`.
- Range: `[2024-12-06T00:00:00Z, 2026-12-06T00:00:00Z)`; UTC and half-open.
- Decision interval: 15m. H2 uses Last Price 15m OHLCV only for signal generation. It does not use 1h features.
- Last Price: signal inputs and simulated execution reference. Mark Price: margin/liquidation checks. Funding: explicit historical events only.
- Position/margin model: Isolated Margin, One-Way, at most one open position.
- No private account endpoints, live orders, paper trading, testnet, cross-exchange substitution, or synthetic data.
- Use the existing unified Decimal lifecycle simulator; do not use the legacy float-based CLI.

The dataset's internal structural/hash checks do not authenticate the original exchange responses. Current Instrument Metadata and Risk Limit snapshots do not establish historical tiers; current funding interval does not establish historical interval changes. These limitations remain in every report.

## 3. Exact signal rules

All indicators/rolling values use fully closed Last Price 15m candles. For decision candle N, all lookback windows below exclude N. No future candle may enter any calculation.

Define:

- `prior_high_32`: maximum High over the 32 immediately preceding fully closed 15m candles.
- `prior_low_32`: minimum Low over those same 32 candles.
- `prior_mean_volume_20`: arithmetic mean of Last Price base volume over the 20 immediately preceding fully closed 15m candles.
- `close_location`: `(Close_N - Low_N) / (High_N - Low_N)`. If `High_N == Low_N`, the value is undefined and the decision is NO_TRADE.
- `volume_ratio`: `Volume_N / prior_mean_volume_20`. If the prior mean volume is zero or invalid, the decision is NO_TRADE.

All comparisons are exact Decimal comparisons. No rounding is applied to indicator values. The signal candle's own volume is compared against the prior-window mean; it is not included in that mean.

### 3.1 LONG

At the close of candle N, emit LONG only if every condition holds:

1. `Close_N > prior_high_32` (strict breakout above the prior 32-candle high).
2. `close_location >= 0.75` (close in the upper quarter of the signal candle's range).
3. `volume_ratio >= 1.50` (signal volume at least 1.5 times the prior 20-candle mean).
4. No position is open.
5. All market-data, instrument-filter, and risk preconditions are valid.

### 3.2 SHORT

At the close of candle N, emit SHORT only if every condition holds:

1. `Close_N < prior_low_32` (strict breakout below the prior 32-candle low).
2. `close_location <= 0.25` (close in the lower quarter of the signal candle's range).
3. `volume_ratio >= 1.50`.
4. No position is open.
5. All market-data, instrument-filter, and risk preconditions are valid.

### 3.3 NO_TRADE

Emit NO_TRADE if neither directional rule is fully satisfied, if both would somehow be satisfied, if any lookback candle is missing/invalid, if warm-up is incomplete, if volume inputs are invalid, if the signal candle has zero range, if a position is already open, or if proposed risk/quantity validation fails.

No alternative lookback, threshold, timeframe, or volume definition may be tried under H2 v1. Any such change is a new hypothesis/version and a separately counted experiment.

## 4. Entry, stop, target, and position lifecycle

- Signal is timestamped at the close of candle N.
- Earliest entry is the next 15m candle N+1 open. No same-candle fills.
- Initial stop: signal candle N low for LONG; signal candle N high for SHORT.
- Take-profit: fixed 2R from simulated average entry, where R is the entry-to-stop distance after the existing model's tick-size handling.
- If the stop is not on the protective side of the executable entry, or cannot be represented under instrument tick/quantity filters, reject the trade as NO_TRADE.
- Existing conservative intrabar arbitration applies. OHLC does not reveal intrabar event order; liquidation/stop priority follows the frozen lifecycle contract.
- No averaging down, pyramiding, overlapping positions, or reversal while a position is open. New signals are ignored until the position is fully closed.
- Position sizing and all execution/accounting behavior must be supplied by the existing shared Decimal sizing and unified lifecycle components, not reimplemented in H2.

## 5. Frozen costs and risk assumptions (proposed inheritance)

Unless a documented protocol conflict is found before approval, inherit the Stage 9.3 frozen baseline without modification:

- Initial equity: 10,000 USDT.
- Risk budget: 0.5% of current equity per trade.
- Maximum leverage: 2x.
- Isolated Margin / One-Way.
- Taker fee: 0.055% per fill, entry and exit.
- Base spread: 1 bp per execution; base adverse impact: 1 bp per execution.
- Cost stress: spread and impact each increased by 50%.
- Funding: only explicit events from the frozen bundle, with the frozen Mark Price 15m Open settlement-price convention and frozen boundary ordering.
- Instrument tickSize, qtyStep, minimum quantity/notional, and Risk Limit validation: use the frozen dataset's current metadata snapshots and existing validation path. Do not invent historical values.

These are frozen research scenarios, not measured historical order-book spread/impact or account-specific fee evidence.

## 6. Pre-registered evaluation and acceptance gates (proposal)

Use the existing chronological partitions, without moving boundaries:

- Train: `[2024-12-06T00:00:00Z, 2025-12-06T00:00:00Z)`; causal history/warm-up only, no fitting.
- Validation: `[2025-12-06T00:00:00Z, 2026-06-06T00:00:00Z)`.
- Test: `[2026-06-06T00:00:00Z, 2026-12-06T00:00:00Z)`; remain unopened unless the candidate passes Validation, the experiment record is frozen, and the user separately authorizes opening it.

Validation must use the six already-registered monthly walk-forward evaluation windows in Protocol 0.2.0. The evaluation runner must preserve half-open windows and exclude Funding events at or after each evaluation end.

Proposed Validation rejection gates:

- Aggregate Validation net expectancy must be strictly positive after all frozen costs and funding.
- At least 5 of 6 monthly walk-forward folds must have strictly positive net expectancy. A fold with no completed trades is not positive.
- Any evidence of lookahead, data leakage, invalid lifecycle accounting, or use of information outside the permitted causal window rejects the run as invalid; it is not a strategy result.
- If either performance gate fails, record H2 v1 as REJECTED_ON_VALIDATION and do not open Test.

If Validation passes, retain the existing H1 final-Test gates unchanged: at least 100 completed trades; strictly positive net expectancy; lower bound of the pre-registered 95% seven-day Moving Block Bootstrap interval above zero; net profit factor at least 1.10; maximum drawdown no more than 20%; positive expectancy in at least 5/6 walk-forward folds; positive expectancy under +50% spread/impact stress; and exact reproducibility for identical code/config/data hashes.

The final-Test bootstrap remains 10,000 replications, seven-calendar-day non-circular moving blocks, seed `20261206`, with invalid zero-trade replications counted and reported. No bootstrap is to be run on Test during proposal or Validation.

## 7. Controls, multiple testing, and research integrity

- Compare with the already completed NO_TRADE, descriptive Buy & Hold, and Random Entry controls. Explain metric comparability limits; Buy & Hold is not a leveraged-perpetual equivalent.
- H1 v1 remains one attempted hypothesis and must remain in the experiment/multiple-testing history. H2 v1 is a second candidate; it must not replace, erase, or retroactively redefine H1.
- H2 parameters are fixed at 32 prior candles, 20 prior volume observations, 1.50 volume multiple, and 0.75/0.25 close-location thresholds. No parameter grid, optimization, or post-result threshold changes are permitted.
- Multiplicity is frozen for the current two-candidate family H1 v1 + H2 v1 using Bonferroni at family-wise alpha 0.05. H1 remains counted despite failing Validation and not opening Test. For H2 final-Test inference, use a two-sided 97.5% interval from the same 10,000-replication, seven-day Moving Block Bootstrap; percentile bounds are 1.25% and 98.75%. Acceptance requires the adjusted lower bound to be strictly above zero. This does not alter H1 reports or its historical calculations. Any additional candidate intended to share this untouched Test family must be included before Test access and the multiplicity plan recalculated prospectively.
- Every run must record hypothesis ID/version, code revision, full configuration hash, frozen dataset reference/hash, report path, and workflow/run provenance.

## 8. Falsification statement

H2 v1 is rejected if its aggregate Validation net expectancy is non-positive, fewer than five walk-forward folds are positive, the edge is not robust to the frozen +50% spread/impact stress when that gate is reached, the lifecycle cannot reconcile all fills/fees/funding/PnL, or the result depends on lookahead, invalid data, or unsupported exchange assumptions.

A negative result is valid. Do not relax thresholds, alter H2 v1, or open the final Test to rescue a failed candidate.

## 9. Approval checklist and status

**Current status: IMPLEMENTED_NOT_EVALUATED.** Synthetic strategy and lifecycle tests pass in CI. Historical dataset backtest, Validation, and Test remain unrun.

User approval covers the following frozen items:

1. The breakout hypothesis and exact LONG/SHORT/NO_TRADE rules in Section 3.
2. The 32-candle breakout window, 20-candle volume reference, 1.50 volume multiple, and 0.75/0.25 close-location thresholds.
3. The signal-candle extreme stop, fixed 2R target, and next-candle entry.
4. Inheritance of the frozen Stage 9.3 cost/risk/funding assumptions.
5. The Validation and walk-forward rejection gates.
6. The requirement to freeze a multiplicity-adjustment method before any final-Test access.

The subsequent implementation authorization covers code and deterministic synthetic tests only. It does not authorize historical dataset backtest execution, Validation, final-Test access, parameter optimization, paper trading, testnet, or live execution.
