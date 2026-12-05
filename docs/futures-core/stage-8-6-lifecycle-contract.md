# Stage 8.6 — Unified Simulation Lifecycle Contract

**Status:** Complete and merged into `main` through PR #3. Merge commit `10ddbcff685a972d64f4e323af9b94807d37678d`. Post-merge GitHub Actions on that exact `main` commit passed: `build`, `test`, and `unit-tests`; the Pages `deploy` and build-status report also succeeded.  
**Date:** 2026-12-05  
**Scope:** Bybit V5 BTCUSDT USDT linear perpetual, Isolated Margin, One-Way mode.  
**Parent baseline:** `main` after documentation reconciliation PR #2.

## 1. Purpose and non-goals

Stage 8.6 orchestrates the entry, partial-fill, Mark Price risk, protective-exit, liquidation-execution, funding, and Decimal-ledger primitives through one deterministic simulation lifecycle.

The result must represent one coherent position and account state from signal-close entry eligibility through the final available candle. It must not duplicate margin, PnL, fee, funding, liquidation, or ledger formulas.

This stage does **not**:
- generate LONG/SHORT/NO_TRADE strategy signals;
- optimize strategy parameters or claim profitability;
- add Cross Margin, Hedge Mode, additional symbols, or contracts;
- retrieve market data or funding over the network during simulation;
- add private Bybit endpoints, real order placement/cancellation, testnet execution, or live trading;
- replace the legacy float-based `engine.py` unless a separately justified migration is approved.

## 2. Existing components and integration gaps

The implementation must inspect and reuse these current interfaces:

- `run_integrated_entry_simulation`: next-candle entry, Last Price partial fills, Mark Price updates, explicit funding, and ledger replay. It stops at a liquidation trigger; it does not execute liquidation or protective exits.
- `simulate_partial_fills`: deterministic Last Price volume-capped fills.
- `simulate_protective_exit_candle` / `run_protective_exit_simulation`: SL/TP trigger and partial execution. The multi-candle runner starts from an already-open position and currently reports a liquidation trigger without executing the liquidation ladder.
- `arbitrate_intrabar_events`: open-gap precedence and same-bucket ordering. Liquidation wins unresolved conflicts; SL/TP tie-break is configurable.
- `simulate_liquidation_execution`: isolated Risk Limit reduction IOC and Bankruptcy Price takeover. It requires the current ledger events and the candle that triggered liquidation.
- `replay_ledger`: canonical Decimal account/position state and event-by-event snapshots.

The unified runner in `src/backtesting/lifecycle_simulation.py` owns the event loop and ordered event history. It calls the single-candle fill and exit primitives directly, and invokes the liquidation execution primitive with the complete preceding ledger history. It does not sequence the old multi-candle entry and protective runners.

### Required risk-price consistency

There is a material integration seam to close before orchestration:

- The liquidation execution primitive originally calculated its adjusted liquidation threshold from actual allocated isolated position margin, while the entry/protective contours used a different theoretical isolated liquidation estimate.
- Stage 8.6 increment 1 now exposes `calculate_adjusted_isolated_liquidation_price` in `src/backtesting/liquidation_execution.py`. Liquidation execution and protective-exit arbitration both use this helper, so funding-driven reductions to allocated margin are reflected consistently in those paths.
- The entry-only `run_integrated_entry_simulation` still returns the distinct Stage 4 theoretical estimate; it is not the new unified runner and must not be used as the arbitration threshold in Stage 8.6.

The shared helper has hand-calculated LONG/SHORT, Risk Limit tier selection, funding-margin and invalid-input tests. Both Python GitHub Actions workflows passed with 522 tests each on PR code head `d4117db3d0ae7efb29cb39803b0fdc430051311d`. The unified runner must use this helper and must not duplicate its formula. The Stage 4 theoretical estimate remains a distinct documented calculation; do not silently redefine it.

## 3. Proposed public runner contract

Implemented module: `src/backtesting/lifecycle_simulation.py`.  
Public entry point: `run_unified_lifecycle_simulation(...)`.

The public runner accepts:

- one explicit `EntryIntent` timestamped by the signal candle open, with LONG or SHORT side and requested positive Decimal quantity;
- a continuous sequence of paired `ExecutionMarketBar` values (Last Price OHLCV + Mark Price OHLC);
- one interval in integer milliseconds;
- the existing `LedgerConfig` and `PartialFillConfig`;
- one explicit `ProtectiveExitConfig` (SL and/or TP, each with its own Last/Mark trigger source);
- one explicit `LiquidationExecutionConfig` (IOC participation, spread and impact; no guessed defaults);
- an explicit `IntrabarArbitrationPolicy`;
- explicit ordered `FundingSettlementEvent` values;
- optionally, complete validated 1m refinements keyed by parent candle open timestamp, using the existing aggregation contract. The runner validates exact Last Price OHLCV and Mark Price OHLC aggregation and passes the minute series to the arbitrator for event ordering only. Entry/protective/liquidation fills, volume participation and `max_candles` remain on the parent interval; 1m input does not imply 1m execution-price or fill-volume resolution.

All financial values remain `Decimal`. All timestamps are UTC epoch milliseconds. The runner is pure/offline: no API, filesystem, global state, or hidden data retrieval. It returns entry-order status, actual fills, protective state, liquidation result(s), processed funding IDs, final ledger/position, resolution granularity and lifecycle transitions.

### Result contract

Return at least:
- terminal status distinguishing `unfilled`, `expired`, `open_at_end`, `closed`, and `liquidated`;
- entry requested, normalized, filled, and cancelled/unfilled quantities;
- protective exit reason and all actual entry/exit fills;
- liquidation execution result(s), including IOC fills, cancelled IOC remainder, Bankruptcy Price takeover if any, and whether the position survived a reduction;
- processed funding event IDs in posting order;
- final `LedgerResult` and the final signed position quantity;
- enough event/transition information to audit why the simulation stopped.

Do not label a position `closed` merely because an exit order was triggered. It is closed only when the ledger position is exactly zero. A liquidation IOC that restores the margin threshold but leaves a position open is not a liquidation takeover and must remain distinguishable from `liquidated`.

## 4. Position lifecycle and state transitions

The runner owns one position lifecycle:

1. **ENTRY_PENDING** — signal candle N has closed; no entry fill may occur before candle N+1.
2. **POSITION_OPEN** — actual entry fills create exposure. If entry is partial, only the actually filled quantity is exposed and protected.
3. **PROTECTIVE_EXIT_PENDING** — once SL or TP wins arbitration, cancel the unfilled entry remainder. Carry only the remaining protective exit quantity according to the existing protective partial-fill policy. Never reopen or add exposure after an exit trigger.
4. **LIQUIDATION_REDUCTION** — if liquidation wins arbitration, cancel the unfilled entry remainder and invoke the existing liquidation execution primitive. If the IOC restores safety, keep the remaining position open and continue monitoring from the next candle; do not process a competing protective event from the unresolved liquidation candle.
5. **CLOSED** — ledger signed position quantity reaches exactly zero after protective fills.
6. **LIQUIDATED** — liquidation takeover posts the Bankruptcy Price settlement and ledger signed position quantity reaches exactly zero.
7. **OPEN_AT_END** — market data ends while a position remains open. Preserve the final Mark Price, unrealized PnL, IM/MM, and equity; do not synthesize a close.

An entry order that remains partially unfilled at data end must report its unfilled remainder separately. If an exit or liquidation event occurs, that pending entry remainder is cancelled and cannot fill later.

## 5. Candle event ordering

The event loop must be deterministic and documented. For each continuous paired candle:

1. Append the candle-open Mark Price event.
2. If the entry order is still pending, simulate at most the allowed entry slice using Last Price volume and the existing partial-fill model. Append only actual fills and their exact fees to the ledger.
3. Read the resulting ledger snapshot. If a position exists, derive its adjusted liquidation threshold from the current ledger state and adverse Mark Price extreme (LONG uses Mark low; SHORT uses Mark high).
4. Arbitrate protective SL, TP, and liquidation against the same candle. Use Last Price or Mark Price according to each protective trigger's declared source; liquidation always uses Mark Price.
5. If liquidation wins, fail closed if funding is present in the unresolved candle; otherwise invoke the liquidation execution primitive using that candle and the complete prior event history. Do not also execute SL/TP in that candle. If the IOC leaves a safe open position, continue at the next candle; if Bankruptcy Price takeover settles it, terminate as LIQUIDATED.
6. If SL or TP wins, fail closed if funding is present in the same unresolved candle. Execute through the existing protective fill primitive using Last Price, adverse slippage, tick/quantity filters, and actual position quantity. Cancel any unfilled entry remainder. Carry an unfilled protective remainder only according to the configured existing carry/cancel policy.
7. If no trigger wins, post each explicit funding settlement assigned to this candle exactly once, in timestamp order. A fill and funding settlement at the same timestamp are rejected. A funding settlement and liquidation settlement at the same timestamp are rejected. Candle-open entry fills may precede a same-candle liquidation settlement because the model explicitly orders the entry at the candle open; the ledger rejects any non-entry/non-IOC fill at that timestamp and any fill ordered after the liquidation settlement.
8. Append the candle-close Mark Price event and reconcile the ledger before advancing.

### Same-candle policy

- An event already crossed at candle open precedes an event only observed later inside that candle, according to the existing arbitrator.
- For unresolved same-bucket conflicts, liquidation wins.
- If only SL and TP are both touched, use the configured tie-break; default is `stop_loss_first`.
- OHLC does not reveal the path within a candle. The result must retain whether resolution used coarse OHLC or validated 1m refinement. It must not claim tick-level chronology.
- If funding and a liquidation/protective trigger share an unresolved candle, fail closed rather than invent event order. If a protective order was triggered in an earlier candle but produces no fill in the current candle, the current funding settlement is still posted against the open position; if the carried order produces a fill in that candle, the runner fails closed when funding is also present.

### Funding boundary convention

A funding event at a candle close boundary is assigned to the candle ending at that timestamp and is posted once, including a zero-cashflow event while flat so a subsequent fill at the same timestamp cannot silently bypass the ambiguity check. Its explicit settlement Mark Price is used for the funding cashflow. Event IDs are deduplicated. If a fill is also timestamped at that same boundary, ledger replay rejects the ambiguity; it is not resolved by arbitrary list order.

## 6. Ledger and position invariants

After every accepted event/snapshot, verify:

- `equity == balance + unrealized_pnl`;
- `balance == initial_balance + realized_pnl - fees_paid + funding_cashflow + external_cashflows`;
- ledger event IDs are non-empty and unique;
- event timestamps are non-decreasing;
- signed quantity and average entry price agree (flat means zero quantity and no average entry);
- a protective exit never closes more than the actual open position;
- a liquidation takeover closes exactly the remaining position at the modeled Bankruptcy Price;
- no new entry fill is posted after a protective or liquidation trigger cancels the entry remainder;
- no funding event is posted twice;
- no unverified liquidation fee is invented (current modeled perpetual/futures takeover fee remains zero as documented);
- Mark Price drives margin/liquidation, while Last Price drives simulated market fills and volume.

A failure of any invariant aborts the simulation with a specific error; it must not return a superficially successful partial result.

## 7. Required test matrix

### Deterministic synthetic cases
- LONG and SHORT: complete entry → TP → flat ledger.
- LONG and SHORT: complete entry → SL → flat ledger.
- Partial entry followed by protective trigger in the same candle; unfilled entry remainder is cancelled.
- Partial protective exit carried over multiple candles; every fill is capped by current open quantity and fees reconcile.
- Entry order expires/cancels with zero fill and with a partial fill.
- Liquidation trigger followed by IOC reduction that restores safety; remaining position continues open and is protected on later candles.
- Liquidation trigger followed by Bankruptcy Price takeover; final position is flat and liquidation result is distinct from market fills.
- Risk-tier transition between candle open and adverse Mark Price extreme.
- Same-candle SL/TP conflict; configured tie-break applied.
- Same-candle liquidation + SL/TP conflict; liquidation wins.
- Opening gap precedence.
- Funding before/after a position exists, at candle close boundary, duplicate ID, same timestamp as fill, in a trigger candle, and during a carried protective order that has no fill.
- Missing candle, misaligned timestamp, Last/Mark timestamp mismatch, malformed OHLC, incomplete 1m refinement, and data exhaustion.
- End-of-data with an open position: final mark/equity/unrealized PnL preserved.
- Every ledger snapshot satisfies all accounting invariants.

### Real-history regression
Extend the supplied Stage 8.5 fixture to call the single unified runner, not manually compose the current runners:
- one SHORT lifecycle covering next-candle entry, two funding settlements, Mark Price TP and carried partial exits;
- one LONG lifecycle covering entry, Mark Price liquidation trigger and modeled isolated Bankruptcy Price takeover;
- preserve fixture provenance and existing exact expectations where the new event contract makes them applicable.

The real-history fixture is a 61-candle sample from the user-provided seven-day bundle, not a 90-day history or an independently authenticated exchange archive. Preserve the Stage 8.5 limitations: fixed test instrument/risk tiers, 0.001 taker fee, zero spread/impact for those vectors, funding Mark Price proxy, and OHLC path ambiguity.

## 8. Implementation sequence and acceptance gate

Implement in small reviewable increments:

1. **Complete in this PR:** extract and test the shared adjusted isolated liquidation-price helper; route protective-exit arbitration and liquidation execution through the same calculation.
2. **Implemented:** unified lifecycle result/state contract and one event loop using existing primitives; no duplicate margin, liquidation or ledger formulas.
3. **Implemented:** synthetic LONG/SHORT, partial-entry, protective-carry, IOC-survival/takeover, arbitration, funding-boundary and end-of-data tests.
4. **Implemented:** Stage 8.5 real-history SHORT and LONG scenarios now execute through the unified runner.
5. **Implemented:** optional validated 1m event-order refinement (parent-candle fill cadence preserved), funding settlement during an unfilled carried protective order, and ledger ordering checks for same-bucket entry/liquidation events.
6. **Complete:** latest-head CI, final PR review, merge, and post-merge verification on `main`. Both Python workflows passed with 548 tests each on the PR implementation history; the post-merge runs on `10ddbcff685a972d64f4e323af9b94807d37678d` also completed successfully.

**Acceptance: passed.** The unified runner passed the documented synthetic and real-history test matrix; the merge was integrated into `main`, and post-merge `build`, `test`, and `unit-tests` all succeeded. Stage 8.6 is closed for the declared model scope. Stage 9 strategy research may now begin, subject to the research controls in the architecture specification.

## 9. Explicit model assumptions and exclusions

- Bybit V5, BTCUSDT, linear USDT perpetual; Isolated Margin; One-Way; LONG or SHORT; single position, no pyramiding or reversal.
- Entry and protective fills use existing Last Price candle volume, participation, slippage and taker-fee configuration.
- Liquidation uses Mark Price trigger semantics and the existing isolated liquidation ladder; IOC uses explicit Last Price adverse OHLC reference, participation, spread/impact and taker fee.
- Bankruptcy Price takeover is a modeled ledger settlement, not a market fill or proof of exchange matching-engine behavior.
- Funding rate and settlement Mark Price are explicit input events. The runner does not infer a rate, settlement time, or settlement price.
- OHLC path and event timestamps are bucket-level approximations. The conservative tie-break is not tick-level reconstruction.
- No Cross Margin, Hedge Mode, private account state, live order execution, or profitability claim.
