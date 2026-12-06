# Stage 9.1 — Approved hypothesis specification

**Status:** APPROVED by user on 2026-12-06; research hypothesis only  
**Stage:** 9.1 — hypothesis and falsification contract  
**Scope:** Bybit V5, BTCUSDT USDT linear perpetual, historical research only  
**Approval freezes the research hypothesis and numeric acceptance gates. It does not establish profitability or authorize skipping the remaining Stage 9 gates.**

## 1. Frozen research boundary

- Frozen dataset reference: `BYBIT_BTCUSDT_LINEAR_730D_2024-12-06_2026-12-06_V1` ([immutable reference record](../../research-results/reference-datasets/BTCUSDT_BYBIT_730D_2024-12-06_2026-12-06.v1.json)); 730-day BTCUSDT bundle, UTC range
  `[2024-12-06T00:00:00Z, 2026-12-06T00:00:00Z)`.
- Archive SHA-256:
  `8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf`.
- Exchange: Bybit V5, `category=linear`, BTCUSDT.
- Position model: Isolated Margin, One-Way, one open position maximum.
- Decision interval: 15m; 1h context only from fully closed 1h candles.
- Last Price: signal inputs and simulated fills. Mark Price: margin/liquidation checks. Funding: explicit historical events.
- No private account endpoints, live orders, paper trading, testnet, cross-exchange substitution, or synthetic data.

The 730-day bundle passed internal structural and hash-consistency checks. Hashes do not cryptographically authenticate the original exchange responses. Instrument Metadata and Risk Limit are current snapshots, not historical records; historical funding-interval changes are not proven. These limitations must remain in experiment reports.

## 2. Primary candidate H1 — trend continuation after pullback

**Hypothesis:** when the fully closed 1h market context is directional, a 15m close that recaptures its EMA20 after a one-candle pullback in the opposite direction has positive net expectancy after conservative execution costs, funding, and the futures risk model.

This is a falsifiable candidate, not an accepted strategy or a claim of profitability.

### 2.1 Indicator definitions

- EMA20 and EMA50 are calculated independently on Last Price close for each timeframe.
- EMA initialization: arithmetic mean of the first N closed observations; subsequent values use
  `EMA_t = alpha * Close_t + (1 - alpha) * EMA_(t-1)`,
  where `alpha = 2 / (N + 1)`.
- A decision may use only indicator values calculated from fully closed candles.
- Warm-up periods are excluded from eligible signals.

### 2.2 LONG rule

At the close of 15m candle N, emit LONG only if all conditions hold:

1. The latest fully closed 1h candle has `EMA20 > EMA50`.
2. That 1h candle close is above its EMA20.
3. The previous fully closed 15m candle close is at or below its 15m EMA20.
4. Candle N closes above its 15m EMA20.
5. Candle N closes above its 15m EMA50.
6. No position is open and all data/risk preconditions are valid.

### 2.3 SHORT rule

At the close of 15m candle N, emit SHORT only if all conditions hold:

1. The latest fully closed 1h candle has `EMA20 < EMA50`.
2. That 1h candle close is below its EMA20.
3. The previous fully closed 15m candle close is at or above its 15m EMA20.
4. Candle N closes below its 15m EMA20.
5. Candle N closes below its 15m EMA50.
6. No position is open and all data/risk preconditions are valid.

### 2.4 NO_TRADE rule

Emit NO_TRADE if neither directional rule is fully satisfied, if both would somehow be satisfied, if the required 1h candle is not yet closed, if inputs are missing/stale/invalid, if warm-up is incomplete, if a position is already open, or if risk validation rejects the proposed trade.

### 2.5 Entry and exits

- Signal is timestamped at the close of candle N.
- Earliest entry is the open of the next 15m candle N+1. No same-candle fills.
- Proposed initial stop: signal candle N low for LONG; signal candle N high for SHORT.
- Proposed take-profit: fixed 2R from the simulated entry price, where R is the entry-to-stop distance.
- If the stop is not on the protective side of the entry, or cannot be represented after tick-size rounding, reject the trade as NO_TRADE.
- If stop and target are both touched within one unresolved candle, use the existing conservative lifecycle arbitration; liquidation has priority according to the engine contract.
- No averaging down, pyramiding, or overlapping positions. Ignore new signals until the current position is fully closed.
- Position sizing, leverage cap, fee rates, spread, impact, and settlement-price convention must be frozen in the reviewed experiment plan before any performance run. Do not borrow Stage 8.5 fixture assumptions.

## 3. Falsification conditions

Reject H1 if any of the following occurs on the frozen evaluation protocol:

- Net expectancy is non-positive after fees, spread, adverse impact, and historical funding.
- The apparent edge disappears under the approved conservative cost-stress scenario.
- Performance is concentrated in one narrow time/regime segment and fails the agreed walk-forward consistency requirement.
- Results depend on look-ahead, unfinished 1h candles, ambiguous fills, or unverified historical risk parameters.
- The candidate cannot meet the pre-approved minimum sample size or uncertainty requirement.
- The lifecycle simulation cannot reconcile fills, fees, funding, realized PnL, and ledger state.

A failed candidate is recorded as rejected; thresholds must not be weakened after observing test results.

## 4. Approved numeric acceptance gates

The user approved the following pre-registered acceptance thresholds on 2026-12-06. They must not be weakened after results are observed:

| Metric | Proposed pass condition |
|---|---:|
| Final untouched test trades | at least 100 completed trades |
| Net expectancy | strictly positive after all modeled costs |
| 95% block-bootstrap confidence interval for net expectancy | lower bound above zero |
| Profit factor | at least 1.10 |
| Maximum peak-to-trough drawdown | no more than 20% of starting equity |
| Walk-forward consistency | positive net expectancy in at least 70% of evaluation folds |
| Cost stress | positive net expectancy when spread/impact assumptions are increased by 50% |
| Reproducibility | identical signals, fills, and metrics for identical code/config/data hashes |

Stage 9.3 froze initial capital (10,000 USDT), per-trade risk budget (0.5% of equity), leverage cap (2x), Isolated/One-Way mode, taker fee (0.055% per fill), base spread and impact (1 bp each per fill), +50% spread/impact stress, explicit historical funding events settled at Mark Price 15m Open, and the 1,000-path control seed. On 2026-12-06 the user additionally approved the remaining experiment-plan inputs recorded in Protocol 0.2.0: Train `[2024-12-06, 2025-12-06)` (365 days), Validation `[2025-12-06, 2026-06-06)` (182 days), Test `[2026-06-06, 2026-12-06)` (183 days), all UTC and half-open; six consecutive monthly expanding-history validation folds; and a seven-calendar-day Moving Block Bootstrap with 10,000 replications, seed `20261206`, and percentile 95% interval. Train supplies causal indicator history only; H1 has no parameter fitting or tuning. Test remains unopened until the candidate and all validation decisions are frozen.

## 5. Controls and multiple-testing policy

- NO_TRADE is the zero-exposure control.
- Buy-and-hold is a descriptive market benchmark, not a directly comparable leveraged strategy.
- Random-entry control must use the same eligible timestamps, direction balance, holding/exit policy, and identical cost/risk model.
- H1 is one primary hypothesis. Any alternative strategy or parameter variant must be registered before testing and counted in the multiple-testing record.
- No parameter optimization is proposed for H1. EMA lengths, signal conditions, stop, and target are frozen in this draft; changes create a new hypothesis version.

## 6. Approval record and remaining gates

The user explicitly approved on 2026-12-06:

1. H1 directional context and 15m EMA20 pullback-recapture LONG/SHORT rules.
2. Signal-candle extreme stop and fixed 2R target.
3. The numeric acceptance gates in Section 4.

Stage 9.1 is therefore **COMPLETE**. The approval does not authorize parameter optimization or a performance run yet. The remaining experiment-plan inputs were approved and frozen on 2026-12-06 in [Stage 9 research protocol v0.2.0](stage-9-research-protocol.md): 365/182/183-day Train/Validation/Test partitions, six monthly expanding-history validation folds, and a seven-day Moving Block Bootstrap (10,000 replications, seed `20261206`). Stage 9.4 implementation and no-lookahead tests subsequently completed. Stage 9.5–9.6 corrected half-open Validation v2 and walk-forward evaluation rejected H1 v1; the earlier v1 report was superseded after a boundary Funding leak, and the untouched Test gate was preserved. Initial capital, per-trade risk budget, leverage cap, fee schedule, base and stressed spread/impact assumptions, funding settlement-price convention, and lifecycle execution/risk conventions are frozen in [the Stage 9.3 baseline specification](stage-9.3-baseline-spec.md). Missing historical Risk Limit and funding-interval history remain explicit limitations.

Stage 9.2 is complete: the exact dataset range, archive, manifest, and SHA-256 are frozen as the experiment input. Stage 9.3 is COMPLETE: NO_TRADE, Buy & Hold, and 1,000 Random Entry paths passed full frozen-data evaluation and independent repeat verification under [the Stage 9.3 specification](stage-9.3-baseline-spec.md). The experiment plan is frozen in Protocol 0.2.0: chronological Train/Validation/Test partitions, six monthly walk-forward folds, and seven-day bootstrap blocks. Initial Validation v1 was superseded after a Funding event at the exclusive Validation/Test boundary was detected. Corrected half-open Validation v2 is complete and decision-grade: net expectancy −13.0824 USDT/trade and 0/6 positive folds. H1 v1 is REJECTED_ON_VALIDATION. Final Test remains unopened. Capital, risk budget, leverage, fee, spread/impact, and funding conventions are already frozen. No paper trading, testnet, or live execution is authorized.


## 7. Validation outcome — H1 v1 rejected (2026-12-06)

The canonical corrected half-open Validation report is research-results/validation/stage-9.4-h1-validation-v2.json. The initial v1 report is retained for audit only and superseded because it included the Funding event at the exclusive Validation/Test boundary. The corrected runner excludes Funding events at or after evaluation_end_ms.

Corrected Validation produced 559 completed trades, net expectancy −13.0824 USDT/trade, net profit factor 0.4205 and maximum drawdown 74.0628%. Walk-forward expectancy was negative in all six folds (0/6 positive versus the pre-registered requirement of 5/6). H1 v1 is therefore REJECTED_ON_VALIDATION. The final Test was not opened. Its parameters are not to be optimized or revised under the H1 v1 identifier.
