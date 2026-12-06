# Stage 9.3 — Control Baseline Specification

**Status:** SPECIFICATION FROZEN; baseline implementation and evaluation are in progress.  
**Approval:** User approved the parameter package on 2026-12-06.  
**Reference dataset:** `BYBIT_BTCUSDT_LINEAR_730D_2024-12-06_2026-12-06_V1`.  
**Scope:** Offline research only. No H1 implementation, parameter tuning, paper trading, testnet, private API, or live orders.

## 1. Purpose and separation

Stage 9.3 establishes control results against which the later H1 evaluation will be interpreted. The controls are not candidate strategies and must not be used to select H1 parameters.

**H1 and Random Entry have different roles.** H1 is the actual research hypothesis: every LONG, SHORT, or NO_TRADE decision must follow its approved market-analysis rules (1h/15m EMA trend and pullback confirmation). H1 must never use random numbers to create, suppress, or choose trading signals. The pseudo-random generator belongs exclusively to the Random Entry control, where it deliberately replaces market-based signal selection so that the H1 results can be compared with a non-predictive control under the same execution and risk assumptions. Random Entry is not an alternative implementation of H1 and is not used to generate production signals.

Three controls are required:

1. **NO_TRADE** — hold the initial USDT cash balance unchanged. This is the zero-trading baseline.
2. **Buy & Hold** — descriptive unleveraged BTC price exposure over the exact reference interval. It is not a directly comparable leveraged perpetual strategy.
3. **Random Entry** — 1,000 deterministic randomized trade paths, using the same eligible entry-time universe, LONG/SHORT balance, position sizing, stop/target mechanics, lifecycle model, and cost model as the later candidate evaluation. Randomization replaces only the directional signal/selection process; it must not change the execution or risk model.

## 2. Frozen experiment assumptions

| Parameter | Frozen value | Semantics |
|---|---:|---|
| Initial capital | 10,000 USDT | Starting ledger balance for simulated controls |
| Per-trade risk budget | 0.5% | Fraction of current pre-entry equity at stop distance |
| Maximum leverage | 2x | Hard cap on gross notional / current equity |
| Margin mode | Isolated | Stage 8.6 supported model boundary |
| Position mode | One-Way | No simultaneous opposing positions |
| Contract | BTCUSDT USDT linear perpetual | Bybit V5, category `linear` |
| Entry fee | 0.055% | Taker |
| Exit fee | 0.055% | Taker |
| Spread | 1 bp per execution | Adverse half-spread/slippage charge applied per fill |
| Market impact | 1 bp per execution | Additional fixed adverse execution cost per actual fill; independent of participation |
| Stress case | +50% spread and impact | 1.5 bp spread and 1.5 bp fixed impact per actual fill |
| Funding | Frozen dataset events only | No interpolation or inferred events |
| Funding settlement price | Mark Price 15m Open at exact event timestamp | If exact timestamp mapping is unavailable, fail closed; do not substitute a nearby candle |
| Price for simulated fills | Last Price | Mark Price remains the risk/liquidation input |
| Random paths | 1,000 | Fixed, versioned deterministic seed |
| Random seed | 20261206 | Seed identifier for reproducibility; algorithm/version must be recorded with results |

All financial calculations, fees, position quantities, PnL and ledger postings must use `Decimal`. Apply instrument tick size and quantity step from the frozen current metadata snapshot; do not use binary floating-point arithmetic for financial values.

The 0.055% taker fee is the approved research assumption, not a claim about the user's account-specific fee tier. It must be treated as an assumption and included in sensitivity analysis. Spread and impact values are explicit scenario assumptions, not measured historical BTCUSDT order-book observations.

## 3. Shared execution and risk contract

- Signal/decision timestamps are after a fully closed 15m candle; earliest entry is the next 15m candle open. No same-candle execution.
- Entry and exit fills use Last Price; liquidation and maintenance-margin checks use Mark Price.
- One position at a time; no pyramiding, averaging down, or overlapping positions.
- Risk quantity is calculated from 0.5% of current pre-entry equity and the stop distance, then constrained by 2x notional leverage and current instrument filters.
- Reject a candidate entry if the stop is not protective relative to the next-candle executable entry, the rounded stop distance is zero/nonpositive, quantity is below minimum, or required risk metadata is unavailable.
- The Stage 8.6 conservative intrabar arbitration applies. If stop and target are both touched in an unresolved candle, use the conservative outcome; liquidation priority remains as defined by the lifecycle runner.
- Apply taker fees, 1 bp spread and 1 bp fixed impact independently to every actual fill, including entry, protective exit, partial fills and liquidation IOC fills. Both costs are per actual fill and are not multiplied by participation. Each Fill records spread_bps and impact_bps separately. Do not apply costs to unfilled quantity.
- Apply only explicit historical funding events while a position is open. Do not infer the historical configured funding interval from the observed 8-hour event cadence.
- At the end of the evaluation window, close any remaining position using the documented end-of-data execution convention; record the convention and costs. Do not silently mark an open position as realized cash.
- Every run must preserve trade/event-level output and reconcile the Decimal ledger.

## 4. Control definitions

### 4.1 NO_TRADE

- Hold 10,000 USDT in cash for the full evaluation interval.
- No market exposure, fees, spread, impact, funding, or trades.
- Net PnL is zero; return is zero; drawdown is zero.
- This is a control for accounting/reporting and the cash hurdle, not a performance benchmark.

### 4.2 Buy & Hold

- Buy BTC at the first eligible Last Price 15m open in the reference interval and hold through the last available closed 15m candle.
- Use unleveraged, spot-like price return on the initial 10,000 USDT notional.
- Report gross price return and, separately, a clearly labeled cost-adjusted descriptive variant if costs are applied.
- Do not apply perpetual funding or futures liquidation to this spot-like descriptive benchmark.
- Do not compare its raw return directly with leveraged perpetual results; display its instrument/exposure distinction prominently.

### 4.3 Random Entry

#### Frozen Random Entry selection algorithm

The control uses a repository-owned, runtime-independent PRNG implementation:
**SplitMix64 v1** (splitmix64-v1). It does not use Python's random module or
NumPy RNG APIs.

- Master seed: unsigned 64-bit integer 20261206.
- Path i seed: the unsigned big-endian integer represented by the first
  eight bytes of SHA-256 over the ASCII string
  splitmix64-v1:<master_seed>:<path_index>; path indices start at zero.
  This domain-separated derivation avoids overlapping sequential PRNG streams.
- SplitMix64 state transition: add 0x9E3779B97F4A7C15 modulo 2**64;
  apply the xor-shift/multiply sequence with constants 0xBF58476D1CE4E5B9
  and 0x94D049BB133111EB; final xor-shift by 31.
- Bounded integers use rejection sampling, not a biased direct modulo.
- Candidate timestamps are all verified 15m signal-candle opens for which the
  following 15m execution candle exists. No EMA warm-up is required because
  this control does not calculate indicators. Candidate universe is sorted,
  unique, and frozen before path generation.
- Each path makes one descending Fisher-Yates shuffle of that timestamp list.
  The simulator consumes this permutation in order. A candidate at or before
  the previous trade's exit-candle open is skipped; selected entries therefore
  cannot move backward in market time. There is no preset trade count and
  no unapproved entry probability.
- Stop geometry and risk filters are checked only after a timestamp has been
  selected, using the signal candle and the next candle's executable open.
  A failed candidate is recorded with its rejection reason and consumes its
  timestamp; no future return or future candle range is used to choose the
  timestamp or side.
- For each otherwise valid candidate, choose a side randomly when LONG/SHORT
  counts are equal; otherwise choose the currently underrepresented side.
  Counts change only for accepted entries. This keeps path side counts within
  one trade without consulting future market outcomes.
- Store the candidate-universe SHA-256, path seed, PRNG version, selected and
  rejected timestamps in processing order, side sequence, code revision and
  config hash in each path artifact. The complete permutation is reproducible
  from the frozen candidate universe, PRNG version and path seed; it need not
  be duplicated in every path report. Include PRNG and Fisher-Yates
  reference-vector tests.

This is a deliberately randomized control only. H1 remains fully deterministic
and never imports or calls this module.


- Build the candidate universe from verified, aligned 15m Last/Mark candles whose next 15m execution candle exists. No EMA warm-up is required. Structural data eligibility is frozen before path generation; stop geometry and risk filters are checked only after a timestamp and side are selected, using the next candle's executable open.
- Each path consumes its Fisher-Yates candidate permutation. The simulator tracks the later of the previous processed candidate timestamp and the previous trade's exit-candle open; a new candidate must be strictly later than that timestamp. Candidates that would move the path backward in time, or fall while a position is open, are skipped. This produces strictly chronological, non-overlapping entries even when a selected candidate is later rejected. There is no preset trade count per path.
- For each structurally eligible selected timestamp, assign a side with the balanced side rule in the frozen algorithm. A side is counted only if the stop/risk checks pass and the entry is accepted; LONG/SHORT counts therefore differ by at most one. Neither side assignment nor timestamp selection may inspect future returns or future candle values.
- Random timestamp/side selection is confined to this control. It must not be reused by H1 or alter H1's deterministic EMA-based signal rules.
- The timestamp permutation, PRNG, path-seed derivation, and side-balancing algorithm are frozen above and implemented in src/backtesting/random_entry.py. A seed alone is insufficient, and no arbitrary trade count or unapproved selection probability may be introduced.
- Use the selected signal candle's low as the LONG stop and high as the SHORT stop; use a fixed 2R target measured from the actual simulated entry, matching the common H1 exit geometry but not H1's EMA signal filters.
- If the stop is not protective relative to next-candle entry or cannot survive tick rounding, reject that timestamp and draw another eligible timestamp without replacement. Record rejected samples and reasons.
- Ignore new random selections while a position is open. No overlapping trades.
- Apply the same position sizing, leverage cap, partial-fill/lifecycle model, taker fees, spread, impact, funding and end-of-data handling as all other perpetual controls.
- Generate 1,000 paths with the fixed seed. Store the PRNG algorithm/runtime version, seed, selected timestamps, sides, rejected candidates, code revision, config hash and reference dataset ID for every run.
- Report the distribution across paths (median, mean, 5th/95th percentiles and path count), not only the best path. No selecting or highlighting the best random path.

The random control must not inspect H1 results to choose its timestamps, directions, count, or seed. If exact eligible-universe parity with H1 cannot be established without executing H1, use a separately frozen eligibility definition and disclose the difference; do not claim matched controls.

## 4.4 Implemented control primitives

- `src/backtesting/research_baselines.py` implements exact cash-only NO_TRADE
  and descriptive unleveraged Buy & Hold. Buy & Hold reports gross PnL,
  itemized taker fees, spread and fixed impact, net return, Decimal equity
  curve, peak-to-trough drawdown, drawdown duration, exposure time and turnover.
  It does not model perpetual funding, leverage or liquidation.
- `src/backtesting/random_entry.py` implements the frozen SplitMix64-v1
  candidate permutation, SHA-256 path-seed derivation and balanced side
  selection.
- `PartialFillConfig` and `LiquidationExecutionConfig` support an optional
  fixed impact in basis points per actual fill. The legacy participation-scaled
  impact remains the default for backwards compatibility. Stage 9.3 must
  explicitly select the fixed mode.

The NO_TRADE and Buy & Hold functions have hand-calculated tests. The
integrated 1,000-path Random Entry runner and the evaluation on the frozen
730-day reference dataset are not yet implemented or executed. No control
performance report exists yet.

## 4.4 Implemented control and data primitives

- `src/backtesting/research_baselines.py` implements exact cash-only NO_TRADE
  and descriptive unleveraged Buy & Hold. Buy & Hold reports gross PnL,
  itemized taker fees, spread and fixed impact, net return, Decimal equity
  curve, peak-to-trough drawdown, drawdown duration, exposure time and turnover.
  It does not model perpetual funding, leverage or liquidation.
- `src/backtesting/random_entry.py` implements the frozen SplitMix64-v1
  candidate permutation, SHA-256 path-seed derivation and balanced side
  selection.
- `PartialFillConfig` and `LiquidationExecutionConfig` support an optional
  fixed impact in basis points per actual fill. The legacy participation-scaled
  impact remains the default for backwards compatibility. Stage 9.3 must
  explicitly select the fixed mode.
- `src/backtesting/research_dataset.py` loads only the exact frozen Stage 9.2
  ZIP. It verifies the archive SHA-256, bundle manifest SHA-256, complete
  Stage 9.0 semantic audit, exact member inventory, UTC range, all five
  datasets, current Instrument Metadata and Risk Limit snapshots, and
  constructs paired Last/Mark 15m candles plus explicit funding events using
  the Mark Price 15m Open at each exact settlement timestamp.
- The integration test loads the actual committed 730-day ZIP in GitHub
  Actions. This is data-ingestion verification, not a control-performance run.

The NO_TRADE and Buy & Hold functions have hand-calculated unit tests but have
not yet been run to produce a committed report on the frozen 730-day dataset.
The integrated 1,000-path Random Entry runner and the evaluation on the
reference dataset are not yet implemented or executed. No control performance
report exists yet.

## 5. Required outputs and checks

For each control and each random path, report at minimum:

- initial/final equity and net return;
- gross PnL, commissions, spread cost, impact cost and funding cashflow separately;
- net expectancy per completed trade (not applicable to NO_TRADE and Buy & Hold);
- completed, partial, rejected and open-at-end trade counts;
- maximum peak-to-trough drawdown and drawdown duration;
- exposure time, turnover and long/short counts where applicable;
- liquidation count and any unresolved/invalid lifecycle event;
- data/reference ID, code revision, configuration hash, seed and random generator version.

Acceptance checks for Stage 9.3:

1. NO_TRADE remains exactly 10,000 USDT with zero cashflows and zero trades.
2. Buy & Hold uses only the frozen Last Price series and has independently hand-calculated reference vectors.
3. Random Entry is deterministic: identical code/config/data/seed produces identical selected entries, fills, event log and metrics.
4. Every Random Entry path respects no-overlap, next-candle entry, risk sizing, leverage cap, fees, funding and ledger invariants.
5. The 1,000-path aggregate is complete; no failed path may be silently dropped.
6. All control results identify the frozen dataset and exact assumptions.
7. No H1 strategy code or H1 performance result is introduced in Stage 9.3.

## 6. Known limitations and unresolved validation

- Funding series has 2,189 observed adjacent 8-hour intervals; this does not prove historical exchange funding-interval configuration.
- Instrument Metadata and Risk Limit are current snapshots retrieved 2026-12-06, not historical records. Historical tier/filter changes cannot be reconstructed from this dataset.
- The 0.055% taker fee is not account-specific; fee sensitivity is required later.
- Spread and impact assumptions are not measured from historical order-book data. The stress case is a scenario, not a confidence bound.
- OHLC does not reveal tick-level event order. Stage 8.6 conservative arbitration remains an approximation.
- Buy & Hold is spot-like descriptive exposure and is not directly comparable to leveraged perpetual controls.
- The repository-owned SplitMix64 v1 algorithm and SHA-256 path-seed derivation are runtime-independent; record their version, master seed, derived path seed, code revision and candidate-universe hash in every path artifact.

Stage 9.3 remains **IN PROGRESS** until the three controls are implemented, tested, run against the frozen dataset, and their outputs are committed with reproducibility metadata. Stage 9.4 remains blocked until that evidence is reviewed and Stage 9.3 is formally closed.
