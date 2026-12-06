# Stage 9.4 — Engine consolidation: Step 0 execution contract

**Status:** APPROVED — runtime consolidation implementation completed within the approved scope on 2026-12-06. The legacy float engine remains as a test-only reference; physical deletion requires separate approval.  
**Prepared:** 2026-12-06  
**Target branch:** `main`  
**Scope:** Research/backtesting engine consolidation only  
**No historical H2 evaluation is authorized by this document.**

## 1. Purpose and decision boundary

This document defines the execution contract approved by the user on 2026-12-06. It governs the ongoing consolidation work.

The repository currently has two execution paths:

- Legacy `src/backtesting/engine.py`: float-based EMA/ATR strategy and backtester, retained only as an explicit compatibility-test reference. It is no longer exported by `src/backtesting/__init__.py`; no runtime module under `src/` or `tools/` imports it, enforced by a regression test. `cli.py` and `bundle_cli.py` are fail-closed stubs; the obsolete bundle data adapters have been removed.
- Decimal lifecycle path: strategy signals are passed to `src/backtesting/lifecycle_simulation.py`; H1, H2 and Random Entry use this path.

The target architecture is one canonical trade-execution and accounting implementation: the existing Decimal lifecycle runner. Strategy logic remains separate from execution. The legacy engine must not remain a second implementation of fills, fees, funding, margin, liquidation or trade accounting.

This is a research-model consolidation, not a strategy redesign. No new strategy, indicator, timeframe, market-data source, optimization, paper trading, testnet or live execution is in scope.

Approval of this Step 0 document will authorize the implementation/audit steps described here, but **will not authorize historical H2 Validation or final-Test access**. Those remain gated by the later H1 recheck and explicit user approval at the appropriate step.

## 2. Canonical engine

**Proposed engine of record:** `src/backtesting/lifecycle_simulation.py` and its existing Decimal execution/risk/ledger components.

Responsibilities are divided as follows:

| Layer | Responsibility |
|---|---|
| Strategy | Produce LONG, SHORT or NO_TRADE from closed candles; no fills or PnL accounting |
| Risk sizing | Validate instrument filters, stop distance, risk budget, leverage and Risk Limit constraints |
| Market-data adapter | Supply validated, timestamp-aligned Last Price and Mark Price series plus explicit Funding events |
| Lifecycle runner | Entry/exit fills, partial fills, SL/TP, Mark Price liquidation flow, Funding ordering and lifecycle transitions |
| Ledger | Single accounting record for fills, fees, funding, realized PnL, margin events and equity reconciliation |
| Reporting | Derive metrics from the canonical ledger; do not recalculate trade economics independently |

No parallel implementation of critical formulas is permitted. Legacy strategy signals may be preserved, but execution and accounting must be delegated to the canonical runner.

## 3. Frozen execution and cost assumptions

For H1/H2/Random Entry research, inherit the existing immutable `stage-9.3-execution-v1` assumptions. This is a fixed scenario model, not measured historical order-book liquidity or a claim about a particular user's account fee tier.

| Parameter | Frozen value |
|---|---:|
| Contract | Bybit V5, linear USDT perpetual |
| Margin mode | Isolated |
| Position mode | One-Way |
| Initial research equity | 10,000 USDT |
| Risk budget | 0.5% of equity per trade |
| Maximum leverage | 2x |
| Taker fee | 0.00055 per actual fill (0.055%) |
| Entry participation cap | 5% of candle volume |
| Protective-exit participation cap | 10% of candle volume |
| Liquidation IOC participation cap | 10% of candle volume |
| Partial-fill policy | carry |
| Maximum carry duration | 3 candles |
| Spread | 1 bp per fill |
| Fixed adverse impact | 1 bp per fill |
| Stress scenario | 1.5x spread and impact; fee unchanged |
| End-of-data policy | Synthetic full close at last closed candle close |

The implementation source is `src/backtesting/stage_9_3_execution.py`. It validates the frozen version and rejects changes to the fixed fee, carry policy or maximum carry duration. The generated `PartialFillConfig` applies spread and fixed impact separately; the variable impact component is zero in this v1 configuration.

Rules:

1. Charge fees on actual filled quantity, not requested quantity.
2. Apply spread and impact per actual execution fill using the existing lifecycle implementation.
3. Do not apply legacy `slippage_rate=0.0002` on top of spread/impact. That would double-count a different cost model.
4. Do not replace explicit Funding events with a constant funding rate or an assumed 8-hour schedule.
5. Keep the existing Stage 9 Funding boundary ordering and fail-closed behavior unchanged.
6. Do not change liquidation, bankruptcy, margin, risk-tier or ledger formulas as part of this consolidation without a separate documented review and explicit user approval.
7. Report the assumptions as model scenarios; do not describe them as calibrated market impact or guaranteed execution costs.

## 4. Data contract

### 4.1 Stage 9 research

For BTCUSDT, the only approved reference dataset remains:

- ID: `BYBIT_BTCUSDT_LINEAR_730D_2024-12-06_2026-12-06_V1`
- Range: `[2024-12-06T00:00:00Z, 2026-12-06T00:00:00Z)`
- Archive SHA-256: `8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf`

Use only its frozen Last 15m/1h, Mark 15m/1h, Funding and associated recorded metadata/snapshots. Last Price remains the signal/execution reference; Mark Price remains the margin/liquidation reference. Funding remains explicit timestamped events. Do not fill gaps, infer missing Mark candles from Last candles, or replace missing events with a periodic rate.

### 4.2 Legacy six-dataset workflow

The existing six-dataset share bundle represents BTC/ETH/SOL × 15m/1h and does not provide the full paired Last/Mark candle contract required by the lifecycle runner. Its current Funding adapter fetches settlement rates and a one-minute Mark Price proxy; that is not a substitute for complete Mark OHLC execution/risk series.

Therefore, the six-dataset workflow **must not be pointed at the lifecycle runner using its current incomplete bundle contract**. Before migration, either:
- extend the bundle contract to provide and validate paired Last/Mark series, explicit Funding events, and the instrument/risk metadata needed for every supported symbol; or
- explicitly narrow/deprecate the legacy six-dataset workflow rather than fabricate missing inputs.

This is a hard data precondition, not an implementation detail. No scope expansion to additional instruments is implied by H2 or by this document.

## 5. Legacy EMA/ATR strategy preservation

The legacy engine currently combines EMA crossover signal generation, ATR-based stop placement, position sizing, fills and accounting.

During consolidation:

- Preserve the existing EMA/ATR signal definitions and their current configured periods/threshold semantics as a legacy baseline.
- Do not tune EMA, ATR, stop multiple, reward/risk, risk budget or leverage to improve results.
- Extract strategy decisions from execution only as required by the common contract.
- Verify signal parity against the current legacy implementation on fixed deterministic fixtures before comparing execution.
- Any signal difference caused by Decimal conversion, warm-up, candle indexing or rounding must be explained and covered by tests; do not silently accept it as an execution-engine effect.
- Do not treat the legacy EMA/ATR result as H1. H1 is a separately registered hypothesis with its own immutable rules and prior Validation disposition.

The legacy CLI defaults (including 3x leverage and 0.02% slippage) are not Stage 9.3 assumptions and must not silently override the frozen research configuration.

## 6. H1 regression gate before H2

H1 v1 remains `REJECTED_ON_VALIDATION`. Its original specification, source revision, parameters, dataset, report and rejection status must not be modified to make it pass.

After the shared execution path is consolidated:

1. Run the existing H1 Validation-only runner against the same frozen reference dataset and exact registered configuration.
2. Preserve the half-open Validation range and all six pre-registered walk-forward folds.
3. Compare trade ledger, completed trade count, net expectancy, profit factor, drawdown, net return and fold dispositions with the accepted H1 Validation report.
4. Expected disposition remains rejection, with negative Validation expectancy and 0/6 positive folds.
5. Explain any numerical difference at event/ledger level. A report-hash change caused solely by revision metadata is not a financial difference.
6. If H1's rejection is not reproduced, or any material ledger/metric discrepancy is unexplained, **stop**. Do not launch H2. Investigate and correct the common engine first.

No H1 final Test access is authorized.

## 7. H2 v1 criteria — frozen, not to be retuned

H2 remains registered as `H2-v1.0.0`, status `IMPLEMENTED_NOT_EVALUATED`. Its registered configuration SHA-256 is:

`687035a88eeb08e443276ea79aa41bba544229787a604257a9f9d70ccaa2d38b`

The strategy rules and parameters in `research-results/hypotheses/H2-v1.json` and `docs/futures-core/stage-9.1-h2-hypothesis-proposal.md` are immutable for this experiment:

- BTCUSDT, Bybit linear, 15m, Last Price OHLCV signals.
- Donchian: 32 preceding closed candles.
- Volume mean: 20 preceding closed candles.
- Signal volume: at least 1.50 × prior mean.
- LONG: strict close above prior 32-candle high; close location ≥ 0.75.
- SHORT: strict close below prior 32-candle low; close location ≤ 0.25.
- Signal at close N; entry no earlier than open N+1.
- Stop at signal candle low (LONG) or high (SHORT); target 2R from simulated average entry.
- One position maximum; no pyramiding or reversal.
- Isolated / One-Way; risk budget 0.5%; maximum leverage 2x.
- Frozen Stage 9.3 costs and lifecycle execution.

### Validation gate

H2 may proceed from implementation to Validation only after the user separately authorizes that run and the engine consolidation/H1 regression gate is complete. Existing acceptance conditions remain:

- strictly positive net expectancy;
- at least 5 of 6 positive pre-registered walk-forward folds;
- no lookahead;
- complete and reconciled ledger;
- frozen cost and risk assumptions;
- Validation-only date boundaries enforced.

If Validation fails, H2 is rejected. Do not tune H2 v1 or open final Test.

### Final-Test gate (still closed)

Only if Validation passes and the user explicitly authorizes final-Test access, the already-registered gates apply:

- at least 100 completed trades;
- positive net expectancy;
- profit factor ≥ 1.10;
- maximum drawdown ≤ 20%;
- positive expectancy under the registered +50% spread/impact stress;
- Bonferroni-adjusted lower confidence bound strictly greater than zero.

Multiple-testing family remains H1-v1 and H2-v1, family-wise error rate 5%, Bonferroni correction across two hypotheses, per-hypothesis two-sided alpha 0.025 and 97.5% confidence interval. Bootstrap remains 10,000 seven-calendar-day moving-block replicates, seed 20261206, percentile bounds 1.25/98.75. H1's historical report is not recalculated under this H2 adjustment.

No parameter, criterion, test boundary, confidence procedure or family membership may be changed after viewing H2 results. Any additional candidate requires prospective registration and multiplicity-plan review before Test access.

## 8. Required implementation sequence after approval

1. **Contract and tests:** define a typed strategy-decision/intent interface compatible with the lifecycle runner. Add contract tests for LONG/SHORT/NO_TRADE, timestamp semantics, invalid inputs and next-open execution.
2. **Legacy migration:** separate EMA/ATR signal generation from legacy execution. Preserve signal semantics; route intents through the canonical Decimal lifecycle. Do not change margin/liquidation/ledger formulas.
3. **Paired comparison:** run legacy and lifecycle execution on identical frozen market inputs and identical signal intents where the input data supports both. Report signal parity separately from execution/accounting differences. Do not compare unlike strategies as if they were identical.
4. **H1 regression:** rerun H1 Validation and six folds. Stop on unexplained discrepancy or failure to reproduce rejection.
5. **H2 Validation:** only after H1 gate and a separate explicit user authorization. The current task authorization does not open this gate.
6. **CLI/workflow:** migrate the single-dataset CLI and six-dataset workflow only when their input contracts satisfy the lifecycle's paired Last/Mark/Funding/metadata requirements. No silent fallbacks.
7. **Legacy retirement:** deprecate `engine.py` only after all callers and tests are migrated. Physical deletion is a separate commit/PR and requires separate user approval.

## 9. Acceptance criteria

The consolidation is accepted only when all are true:

- All backtest trade execution and accounting paths use the canonical Decimal lifecycle.
- Strategy code does not perform fills, fee accounting, Funding posting, margin or liquidation.
- One frozen source supplies Stage 9.3 fees, spread, impact and partial-fill policy.
- Identical signals and supported data inputs are used for old/new comparison.
- Every material difference is explained and regression-tested.
- H1 Validation rejection and all six negative folds are reproduced before H2 evaluation.
- H2 v1 configuration hash and all registered criteria remain unchanged.
- Every required test passes; CI is green; no unexplained test-count decrease exists.
- No missing Mark/Funding/metadata input is synthesized or silently substituted.
- Legacy engine is deprecated only after all callers are migrated; deletion is separately approved.
- Documentation, CLI help, workflows and reports describe the actual engine and data requirements.

## 10. Explicit non-goals and prohibitions

This work does not authorize:

- historical H2 Validation or final-Test access by itself;
- H1 final-Test access;
- strategy optimization or parameter search;
- new strategies, symbols for Stage 9, timeframes or indicators;
- changing fees, spread, impact, partial-fill rules, Funding ordering or risk assumptions;
- changing initial/maintenance margin, liquidation, bankruptcy, risk-tier or ledger formulas;
- live trading, private API access, order placement, paper trading or testnet;
- bypassing Bybit geographic/account restrictions;
- changing database schemas, RLS, Edge Functions, deployment or external services.

## 11. Verification plan

Before merging any implementation:

- Focused unit tests for the strategy contract, Decimal conversion, next-open timing, partial fills, fees, Funding ordering and ledger reconciliation.
- Regression tests for every legacy behavior intentionally retained.
- H1 Validation-only rerun with exact frozen inputs and six folds.
- Same-signal/same-data old/new comparison with event-level difference report.
- Full `pytest` suite and relevant GitHub Actions workflows.
- Static review of every import/call site to prove no active backtest path still invokes legacy execution.
- Final diff review for float-based financial calculations, hidden defaults, data-source substitution, lookahead and documentation drift.

Tests must be offline and deterministic except for explicitly authorized, separately reported data-acquisition work. No H2 historical run is part of this verification plan until its separate gate is approved.

---

**Approval record (2026-12-06):** The user explicitly approved this Step 0 execution contract. Implementation and audit steps 1–4 and 6–7 are authorized within the scope above. H1 Validation recheck is authorized as a required regression gate; H2 historical Validation and all final-Test access remain unauthorized. No changes to frozen strategy rules, risk/cost assumptions, or historical research results are authorized.


## Implementation progress — Step 1 contract slice (2026-12-06)

**Status: implemented; legacy-engine migration remains in progress.**

- Added `src/backtesting/strategy_contract.py` with an immutable
  `StrategyDecision` contract. It requires the source candle open and exact
  decision close timestamps, explicit strategy identity/version, a direction
  or NO_TRADE, and a reason code. Only LONG/SHORT decisions can become an
  `EntryIntent`; the supplied quantity remains the responsibility of the
  separate risk-sizing layer.
- Adapted the H1 and H2 Validation runners to normalize their existing signal
  records through this contract before invoking the unified lifecycle.
- Added deterministic contract tests for LONG/SHORT conversion, NO_TRADE
  rejection, exact close-time semantics, malformed fields and invalid
  intervals.
- No H1/H2 signal rules, risk sizing, lifecycle behavior, cost assumptions,
  funding policy, ledger logic, registered hashes or historical results were
  changed. H2 historical Validation and all final-Test access remain closed.

Commits: `eb514fae4d241085305643784146190614301c01` (contract),
`90c44890f3812e04f0074800327ff6cb459a77d8` (contract tests),
`7483c7d91676e72facd8d8c0f183c884f11ca415` (H1 adapter), and
`be4ec11fb1770a6cd2fc2d30d5ac573635faaafb` (H2 adapter).

GitHub Actions on the subsequent documentation commit
`a77146facc257c650be50051bf71f9558766c5d6` passed:

- Python tests: **672 passed** (run `47671536284`).
- Python unit tests: **672 passed** (run `47671536169`).

Local pytest was not run in this environment. The full CI suite is the current
verification evidence. No historical strategy evaluation was triggered by
these commits.


## Implementation progress — EMA/ATR extraction and dynamic Stop Loss (2026-12-06)

**Status: functional runtime consolidation complete. H1/H2/Random Entry use the Decimal lifecycle; legacy CLI/workflow paths are disabled; the float engine is not exported or imported by runtime source and remains only as a compatibility-test reference.**

- Added `src/backtesting/ema_atr_strategy.py`: Decimal EMA and Wilder ATR signal generation. It emits normalized `StrategyDecision` records only; it does not size, fill, or account.
- Added parity tests against a frozen copy of the pre-extraction legacy EMA/ATR calculation. The test compares crossover timestamps/directions and ATR stop distances. Future-candle invariance and timestamp/data-quality checks are also covered.
- Extended `StrategyDecision` and `EntryIntent` with optional positive finite Decimal `stop_distance`. H1/H2 continue to omit it and retain their existing signal-candle-extreme Stop Loss rules.
- The unified lifecycle now derives an optional dynamic Stop Loss from the actual ledger average entry fill. LONG levels round down to tickSize; SHORT levels round up. The generated stop uses Last Price triggers and execution continues through the existing Last Price fill / Mark Price liquidation arbitration / Decimal ledger path.
- Dynamic R-multiple Take Profit can now derive its distance from the tick-rounded dynamic Stop Loss. The stop is recalculated from the actual average fill while entry partial fills are still changing the average.
- Added `calculate_risk_limited_quantity_for_stop_distance` for pre-trade sizing. It anchors a tick-rounded sizing stop to the adverse estimated entry; the lifecycle independently recalculates the protective stop from actual fills. This remains an estimate, not a guarantee of maximum realized loss.
- Empty `ProtectiveExitConfig` is permitted only with explicit `allow_empty=True`, for lifecycle-generated levels. Standalone protective-exit simulation still fails closed without an actual configured exit.

Verification after the dynamic Stop Loss implementation was frozen:

- Python tests: **691 passed** (run `47673176386`, commit `8a5bf87d5fdeb5a45356df400c73277e10373ad8`).
- Python unit tests: **691 passed** (run `47673176369`, same commit).
- Added an end-to-end synthetic regression: Decimal EMA/ATR decision → shared `StrategyDecision` → `EntryIntent` → dynamic Stop Loss generated from actual lifecycle average fill → protective exit and ledger reconciliation.
- H1 Validation and all six walk-forward folds were rerun after the dynamic-stop lifecycle changes. Workflow run `47673109858` succeeded on calculation source revision `11da8d39431b91241056b7e8df8fe2117fb42505`. The report retains 559 completed trades, net expectancy `-13.08242774594817584973166369` USDT/trade, PF `0.4205306285340089602709963446`, max drawdown `0.74062819702748287`, and 0/6 positive folds. H1 remains `REJECTED_ON_VALIDATION`; final Test remains unopened.
- Local pytest was not run. No H2 historical evaluation or final-Test access occurred.
- Stage 9.3 Random Entry semantic repeat completed after the lifecycle changes. The frozen report is `COMPLETED`, all 1,000/1,000 paths succeeded, and semantic SHA-256 remained `ee0f5d83455183238fbc803b6cf33e5bdf57522ab8ee50550a3436f1ab08bc73`. The raw gzip artifact changed only because per-path `code_revision` provenance changed; its new SHA-256 is `e660a5539ea49e3b86b7f973ecc5159bdd726e0d4476de60de76d779bd9d9a58`.

Remaining work at that point was to compare identical signals and paired data through the legacy reference and unified lifecycle, then safely disposition the legacy CLI/workflow. Later sections record the controlled synthetic event/ledger comparison and fail-closed retirement. A historical paired Last/Mark/Funding adapter has not been built for the legacy EMA/ATR baseline, and no new historical EMA/ATR hypothesis is authorized. Do not execute H2 Validation without separate authorization.


## Verification update — dynamic-stop integration and H1 regression (2026-12-06)

- Added an end-to-end synthetic test proving a Decimal EMA/ATR decision carries its stop distance through `StrategyDecision` → `EntryIntent` → the unified lifecycle and closes through the dynamic Stop Loss. Commit: `8a5bf87d5fdeb5a45356df400c73277e10373ad8`.
- Added strict interval-label validation: `Candle.interval` must map exactly to `interval_ms`; mismatched labels now fail closed. Regression commits: `87fbb119ca23513d80ceac9169cd46bc0b2a9b77` and `3345e0d96795662a9af383b2d10280cd71063e26`.
- Added a partial-entry regression proving the ATR Stop Loss is re-anchored when the lifecycle's actual average entry price changes after subsequent fills. Commit: `671cde82b23a561ce2bb65c169cfb33a47c37fd8`.
- Python tests and Python unit tests passed **693 tests each** on the latest documentation commit `74addfa889a27ef89f9709dce8c408e47572055c` (runs `47673487225` and `47673487144`). The preceding code commit `671cde82b23a561ce2bb65c169cfb33a47c37fd8` passed 692 tests in each workflow (runs `47673404254` and `47673404285`).
- After the dynamic-stop lifecycle code was in place, the frozen H1 Validation plus all six walk-forward folds were rerun successfully (workflow run `47673109858`). The report was repeated byte-for-byte. The H1 result changed only its provenance `code_revision`; all trade records, configuration hashes and financial metrics remained identical. H1 remains rejected: 559 trades, net expectancy −13.0824 USDT/trade, PF 0.4205, max DD 74.0628%, 0/6 positive folds. Final Test remains unopened.
- The synthetic EMA/ATR lifecycle test is not a historical performance run. No H2 historical evaluation or final-Test access occurred.

This earlier progress note is superseded by the later event/ledger parity and CLI retirement sections below. The six-dataset Last-only contract remains a blocker for direct lifecycle migration.


## Additional parity and partial-fill regression (2026-12-06)

- EMA/ATR extraction now rejects interval-label / interval-millisecond mismatches and supports only explicitly mapped Bybit candle intervals.
- Added a direct parity test comparing extracted Decimal EMA/ATR decisions against actual legacy `run_backtest` trade entry timestamps and directions on the same deterministic OHLC fixture. The fixture contains two crossovers, one while a legacy position is open; the parity assertion applies the legacy flat-only gate before comparing accepted entries.
- Added a lifecycle regression where a two-candle partial entry changes average entry price; the dynamic Stop Loss reanchors from the updated ledger VWAP and triggers at the outward tick-rounded level.
- Python tests: **694 passed** (run `47673875451`, commit `309d00eb35dd9953b715aaa117de09427c7bb35e`). Python unit tests: **694 passed** (run `47673875502`, same commit).

This parity is a deterministic synthetic compatibility check, not a historical performance comparison. The old engine still uses float arithmetic and a different execution/accounting model; no profitability conclusion can be drawn from the parity test.


## Verification update — legacy signal parity and Stage 9.3 semantic regression (2026-12-06)

- The EMA/ATR extraction parity fixture contains two crossovers, one while a legacy position is open. The test explicitly applies the legacy flat-only gate and checks that the second crossover is suppressed in the legacy trade-entry stream.
- The extracted Decimal EMA/ATR decisions match the legacy engine's actual trade entry timestamps and directions on that deterministic synthetic OHLC fixture. This is signal/execution compatibility evidence only; it is not a historical performance comparison.
- Partial-entry ATR Stop Loss re-anchoring is covered separately: when a later partial fill changes average entry VWAP, the lifecycle recalculates the protective stop from the new actual average fill.
- Added a controlled one-trade event/ledger parity test between the legacy float engine and the Decimal lifecycle. With identical signal, quantity, zero fees/spread/impact and full fills, entry/exit timestamps, prices, quantity, gross PnL and final ledger balance reconcile. This is a synthetic accounting-contract test, not a historical performance comparison.
- Latest Python tests and Python unit tests each passed **693 tests** on verification commit `221222fbd8ebef82c6688b71d3b9bd31f971e173` (runs `47675054118`, `47675054174`).
- Historical status at the time of this note: the post-change baseline workflow was still in progress. This was superseded by the completed run 47673337441 and matching semantic SHA recorded in the later verification section.

Historical status at the time of this note: the one-trade parity test initially used zero fees and reused the legacy quantity. The later superseding section expands it to a 0.00055 taker-fee vector and independent Decimal sizing on the zero-fee vector. Full parity under Stage 9.3 spread/impact, partial fills, Funding, Mark/Last divergence, liquidation and historical portfolio paths remains unproven. Keep `engine.py` as a parity-test reference; physical deletion still requires separate approval.


## Legacy adapter retirement and event-ledger parity (2026-12-06)

- Added a controlled synthetic one-trade comparison between the legacy float engine and the Decimal lifecycle. Both consume the same Last OHLC and the same EMA/ATR decision. For this isolated fixture the Mark OHLC is a separately supplied synthetic series equal to Last; it is not historical Mark data. The initial vector used zero costs; the later superseding test covers both zero fee and 0.00055 taker fee, with spread, impact and Funding zero, full fills and no Mark liquidation.
- The test verifies next-open entry, stop-distance-derived SL/2R target, entry/exit event timestamps and prices, quantity, realized PnL, fees, funding cashflow and final balance. The Decimal risk-sizing helper also matches legacy quantity on this zero-cost vector. This is a narrow contract-parity test only; it does not establish parity for production costs, partial fills, liquidation, funding, Last/Mark divergence or historical portfolio paths.
- Removed the obsolete bundle_cli.py Last-only CSV parser and historical Funding adapter that sampled a one-minute Mark Price candle as a settlement proxy. bundle_cli.py is now a fail-closed stub with no exchange HTTP client or legacy-engine imports. cli.py remains a fail-closed stub; the six-dataset Actions workflow remains disabled.
- Tests on commit 221222fbd8ebef82c6688b71d3b9bd31f971e173: Python tests 693 passed (run 47675054118); Python unit tests 693 passed (run 47675054174).
- Local pytest was not run because the execution environment could not resolve github.com for a repository clone. No H2 historical Validation or final-Test access occurred.

**Historical note:** when this section was first written, the post-dynamic-stop Stage 9.3 Random Entry semantic regression was still running. That status was superseded by the completed run documented below. Remaining engine-parity limits are unchanged: Stage 9.3 spread/impact, partial fills, Mark Price liquidation, Funding events and portfolio-level ledger behavior are not fully comparable to the legacy engine.


## Superseding verification — fee parity and Stage 9.3 regression closed (2026-12-06)

- Extended the controlled legacy/lifecycle event-ledger parity test to two vectors: zero taker fee and Bybit research taker fee 0.00055 per side. Both use zero spread, zero impact, zero funding, full fills and a non-triggered liquidation threshold. Entry/exit timestamps, prices, quantity, gross PnL, fees and final balance reconcile in both cases.
- Decimal risk sizing matches the legacy risk quantity only on the zero-fee vector. The nonzero-fee vector deliberately uses a risk fraction that preserves the same 10-unit legacy quantity; it tests fee posting/reconciliation, not independent sizing parity.
- Python tests and Python unit tests passed **694 tests each** on commit d62cc29c5e3afffe5a3a35b48ac5fb94b21df378 (runs 47675500773 and 47675500745).
- The post-dynamic-stop Stage 9.3 semantic regression completed successfully: workflow run 47673337441, code revision 87fbb119ca23513d80ceac9169cd46bc0b2a9b77, 1,000/1,000 Random Entry paths, zero failures. Semantic SHA-256 exactly matches the approved baseline: ee0f5d83455183238fbc803b6cf33e5bdf57522ab8ee50550a3436f1ab08bc73. Report committed to research-results/baselines/stage-9.3-control-baselines.v2.json; artifact ID 15998617112.
- H1 Validation plus six walk-forward folds remain verified after dynamic-stop lifecycle changes (run 47673109858); H1 disposition and metrics unchanged.

**Closure:** the approved runtime consolidation contract is satisfied: one canonical Decimal lifecycle execution/accounting path remains active; legacy CLI and bundle entry points fail closed; the six-dataset workflow is disabled; the old bundle adapters are removed; the legacy engine is not exported and has no runtime source/tool imports. It remains in the repository solely as an explicit compatibility-test reference. The synthetic parity tests do not establish equivalence under Stage 9.3 spread/impact, partial fills, Funding, Mark/Last divergence, liquidation or historical portfolio paths. Physical deletion of engine.py remains separately gated. H2 Validation and final-Test access remain unauthorized.


## Runtime consolidation closure (2026-12-06)

- The package root no longer exports BacktestConfig, BacktestResult or run_backtest from the legacy float engine.
- Static repository audit covered all 52 Python modules under src/ and all four Python research tools. No runtime source/tool module imports src.backtesting.engine. A pytest regression guard now enforces this boundary.
- Legacy single-dataset and six-dataset CLI entry points fail closed; the six-dataset Actions workflow is disabled. The obsolete Last-only parser and one-minute Mark Price Funding proxy adapter were removed.
- Canonical H1, H2 and Random Entry research execution continues through the Decimal lifecycle path. The legacy engine remains directly importable only as a compatibility reference for tests; it has not been physically deleted.
- Python tests: 696 passed (run 47676444257). Python unit tests: 696 passed (run 47676444213), commit 21077099bb3b8565e1f6f0d7d767ca8a05c9912a.
- Post-dynamic-stop Stage 9.3 semantic regression passed 1,000/1,000 paths with the approved semantic SHA (run 47673337441). H1 Validation and six walk-forward folds remain unchanged and rejected. H2 historical Validation and final-Test access remain untouched.

This closes functional runtime consolidation within the approved scope. It does not claim full historical parity between the legacy float engine and the Decimal lifecycle. Physical deletion of the legacy module remains a separate user-approval boundary.


## AST import-boundary regression hardening (2026-12-06)

The existing runtime import-boundary test was strengthened from a regular
expression scan to Python AST inspection. It now scans all Python modules
under `src/` and `tools/` (excluding only `src/backtesting/engine.py`) and
detects absolute imports, package-level imports of the `engine` submodule,
and resolvable relative imports. Detector fixtures cover these forms and
confirm that imports of the Decimal lifecycle are allowed.

The guard only covers static Python import statements; dynamic loading through
`importlib`, `__import__`, or reflection is not established by this check.
This is a narrower, stronger architecture regression check—not proof of
financial parity and not authorization to delete the legacy reference module.
CI passed on PR head `cc630d6661b05ea2a19c677f2e138676938ce1db`:
Python tests **697 passed** (run `47677486438`) and Python unit tests
**697 passed** (run `47677486444`).


## Expanded controlled parity vector (2026-12-06)

A second synthetic one-trade regression extends the narrow shared-model
comparison to 10 bps adverse execution adjustment (mapped to fixed spread in
the Decimal lifecycle), 0.00055 taker fee per side and one Funding event at
the candle boundary while the position remains open. Entry/exit timing and
prices, quantity, gross PnL, fees, funding and final balance reconcile within
an explicit Decimal tolerance. The fixture still uses full fills, zero impact,
Mark Price equal to Last Price and no liquidation. The spread mapping is a
controlled arithmetic equivalence to the legacy slippage parameter, not a
claim that the two models have independently calibrated market microstructure.

CI on commit `73a34d0e30624a6c1621b785250a12de11f064e6` passed **698 tests**
in each Python workflow (runs `47678020855` and `47678020884`). This does
not close parity gaps for impact, partial fills, Mark/Last divergence,
liquidation or historical portfolio paths.
