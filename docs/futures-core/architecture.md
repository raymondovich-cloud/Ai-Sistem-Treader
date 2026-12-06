# BTCUSDT Futures Core — Architecture Specification

**Document version:** 1.0.0  
**Status:** Design baseline; Stage 9.0–9.3 complete; H1 v1 rejected on corrected Validation (0/6 positive walk-forward folds); H2 v1 signal engine and Validation-only unified-lifecycle runner implemented with deterministic synthetic tests passing; no historical H2 evaluation has run; final Test unopened; shared Decimal sizing, dynamic 2R, synthetic terminal close and approved funding-first 15m boundary ordering integrated; no live execution  
**Scope:** Bybit V5 USDT linear perpetual futures, BTCUSDT only

## 1. Product objective

Build a research-first algorithmic trading system for BTCUSDT USDT perpetual futures. The system must support both LONG and SHORT positions and be designed around futures mechanics: leverage, margin, funding, contract quantity rules, mark price, liquidation distance, fees, slippage, and exchange execution state.

The objective is positive risk-adjusted performance over a statistically meaningful out-of-sample sample. A target such as +10% per day is an aspiration to evaluate, not a system requirement, forecast, or promise. The strategy must never increase risk or force trades merely to pursue a daily return target.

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

Each non-NO_TRADE intent must include symbol and contract category; decision timestamp and source candle close timestamp; direction; strategy/version identifier; entry method and reference price; stop/invalidation price; target or exit policy; estimated reward/risk; reason codes and feature snapshot; and signal expiry time.

Signals are evaluated only after the relevant candle is confirmed closed. A signal derived from candle N may not be filled earlier than the next executable event. No look-ahead data, future candle values, or unfinished candle close may influence a historical decision.

## 5. Approved research hypothesis H1 (not yet an accepted strategy)

Use a multi-timeframe research framework:
- 1h: context / regime classification.
- 15m: setup and entry timing.
- Candidate regimes: directional uptrend, directional downtrend, range, high-volatility / unstable, and unavailable / no-trade.
- Candidate evidence: market structure, realized volatility / ATR, volume expansion, momentum, and distance to recent swing levels.

The first strategy candidate should be simple, deterministic, explainable, and falsifiable. Compare trend continuation after a confirmed pullback, range reversion only when a range is objectively identified, and a no-trade baseline. Each feature must have a stated hypothesis and be tested for incremental out-of-sample value. Select parameters on training data and freeze them before validation/test periods. Avoid repeated optimization against the same test set.

H1 is specified in `stage-9.1-hypothesis-spec.md` and approved by the user. The Decimal signal engine in `src/backtesting/h1_strategy.py`, shared sizing in `src/backtesting/risk_sizing.py`, and Validation-only runner in `src/backtesting/h1_backtest.py` are implemented. The runner uses the unified lifecycle simulator. Corrected half-open Validation v2 and six walk-forward folds completed; H1 v1 was rejected (net expectancy −13.0824 USDT/trade, 0/6 positive folds). The earlier v1 report is superseded due to an exclusive-end Funding leak. The final Test remains unopened. H1 is not an accepted production strategy.

### Approved H2 v1 — implemented, not evaluated

H2 v1 is the separately registered Donchian breakout with volume confirmation in `stage-9.1-h2-hypothesis-proposal.md` and `research-results/hypotheses/H2-v1.json`. `src/backtesting/h2_strategy.py` implements the fixed 32-candle prior Donchian extrema, 20-candle prior base-volume mean, 1.50 volume multiple and 0.75/0.25 close-location thresholds using Decimal only. `src/backtesting/h2_backtest.py` routes H2 decisions through the shared Decimal risk sizing and unified lifecycle, restricted to the frozen Validation interval and half-open evaluation ranges. Synthetic strategy and lifecycle tests pass in CI. No historical dataset backtest or Validation has been executed; H2 is not a validated or profitable strategy. H1 code and reports remain unchanged.

### Dynamic ATR Stop Loss execution contract

The legacy EMA/ATR signal extraction is implemented separately in
`src/backtesting/ema_atr_strategy.py` and emits a Decimal stop distance, not a
precomputed price. `StrategyDecision` carries that optional distance into
`EntryIntent`. When present, the unified lifecycle calculates the protective
Stop Loss from the actual average entry fill on each entry-fill update:
LONG rounds down to tickSize; SHORT rounds up. Stop triggers use Last Price;
execution uses Last Price fills; liquidation arbitration remains Mark Price
based. A dynamic R-multiple Take Profit is derived from the tick-rounded stop.

Pre-trade quantity sizing uses
`calculate_risk_limited_quantity_for_stop_distance`, which anchors a sizing
stop to the estimated adverse entry. This estimate can differ from actual
partial-fill VWAP and execution costs; the lifecycle stop is therefore
recomputed from actual fills and realized risk is not guaranteed to equal the
budget.

The extraction's deterministic regression suite also compares signal timestamps
and directions with actual legacy engine trade entries on a synthetic OHLC fixture where the legacy one-position-at-a-time gate
suppresses a crossover while the first trade remains open, and verifies that
a partial-entry VWAP change reanchors the lifecycle Stop Loss. These tests establish interface/behavioral compatibility
only; they do not establish parity of legacy float execution costs or historical
strategy performance. Existing H1/H2 runners omit `stop_distance` and retain their frozen
signal-candle-extreme stops. This dynamic-stop capability is a shared engine
primitive; it does not mean the legacy EMA/ATR strategy has been historically
backtested on the canonical paired dataset.


## 6. Futures accounting and execution assumptions

Backtests and paper trading must model:
- linear USDT contract PnL for both directions;
- entry and exit maker/taker fees according to simulated order type and verified account fee tier;
- adverse slippage and spread, with sensitivity analysis;
- funding payments at applicable funding timestamps and direction;
- tick size, quantity step, minimum quantity, and minimum notional from current instrument metadata;
- mark price versus last traded price, including mark-price liquidation and trigger semantics;
- partial fills, rejected/cancelled orders, latency, gaps, and stop execution beyond trigger price.

Never assume funding is zero for a performance claim. If historical funding is missing, mark the result incomplete and not decision-grade. Initial future pilot preference: isolated margin and one-way position mode to simplify exposure accounting. Verify actual account settings and exchange support; code must not silently change them. Use minimum practical leverage; leverage is not a strategy signal and must not increase the risk budget.

## 7. Risk policy and hard safety invariants

The Risk Engine is independent from the Strategy Engine and can veto every signal. Required controls: fixed maximum risk budget per trade based on equity and stop distance; maximum gross notional/leverage; maximum open positions (initially one BTCUSDT position); daily realized plus unrealized loss limit; peak-to-trough drawdown circuit breaker; minimum stop distance and liquidation-distance safety buffer; stale-data and clock-skew checks; duplicate-intent/order protection using deterministic client order IDs; maximum order size and price-deviation guard; kill switch; fail-closed behavior on unknown position state, API errors, missing instrument metadata, or unconfirmed protective orders.

No martingale, automatic risk increase after losses, averaging down, or removal/widening of a protective stop to avoid realizing a loss. A stop order does not guarantee its trigger price. All numeric limits must be explicit configuration, validated at startup, logged with each decision, and covered by tests. Calibrate them using drawdown and tail-risk analysis; existing backtest defaults are not automatically approved risk settings.

## 8. Backtest validity requirements

A result is not decision-grade unless input data is verified, closed, continuous, correctly aligned, and from the intended Bybit linear contract; train/validation/final test periods are chronologically separated; fees, slippage, spread, and historical funding are included or clearly marked missing; signal/fill timing prevents look-ahead; intrabar ambiguity is handled conservatively or resolved with finer data; and metrics include net return, max drawdown, profit factor, expectancy, win rate, average win/loss, exposure time, turnover, and risk-adjusted metrics.

Results must be stable across market regimes and reasonable parameter perturbations. Report out-of-sample separately from in-sample optimization and retain trade-level logs plus exact config/data hashes. Win rate alone is not an acceptance criterion.

## 9. Development gates

- **Gate A — Specification and contracts:** agree on evaluation timing, state models, risk configuration, and accounting conventions. No order code.
- **Gate B — Research strategy:** implement deterministic feature calculations and candidate signals; test boundaries and no-look-ahead behavior.
- **Gate C — Backtest engine:** improve simulator where needed; add realistic funding/execution assumptions; test LONG and SHORT against hand-calculated cases.
- **Gate D — Out-of-sample evaluation:** walk-forward/chronological validation, regime breakdowns, sensitivity analysis; reject unstable or overfit strategies.
- **Gate E — Paper trading:** use live public market data with simulated fills; compare expected and observed spread/latency. No private API key required for signal-only paper mode.
- **Gate F — Testnet execution:** only after explicit approval; implement private API, reconciliation, protective-order verification, restart recovery, and failure-injection tests.
- **Gate G — Live pilot:** separate explicit approval; dedicated API key without withdrawal permission, minimum practical capital/leverage, strict loss limits, monitoring, and tested emergency shutdown. Do not bypass regional or account eligibility restrictions.

A gate requires documented evidence and passing tests; code merely running is insufficient.

## 10. Current repository baseline and immediate next work

As of 2026-12-05, Stage 8.6 is implemented and integrated into `main`
through PR #3. Merge commit:
`10ddbcff685a972d64f4e323af9b94807d37678d`.

The unified runner is
`src/backtesting/lifecycle_simulation.py`,
`run_unified_lifecycle_simulation(...)`. It owns one deterministic event
loop and ordered Decimal-ledger history, composing next-candle partial
entries, Mark Price liquidation checks, SL/TP arbitration and partial exits,
isolated liquidation IOC reduction / Bankruptcy Price takeover, explicit
funding settlements, and ledger replay. Synthetic lifecycle cases and the
Stage 8.5 real-history SHORT/LONG regression scenarios run through this
single runner. Optional complete 1m data refines event ordering only;
execution fills, volume participation and `max_candles` remain on the parent
interval. Funding at a 15m boundary is posted after the preceding candle's
modeled events and before next-candle fills; funding strictly inside a candle
and invalid same-timestamp event ordering fail closed. Ledger invariants are
checked.

Post-merge GitHub Actions on the current `main` commit
`10ddbcff685a972d64f4e323af9b94807d37678d` completed successfully on
2026-12-05:
- Python tests: success.
- Python unit tests: success.
- GitHub Pages build: success.
- GitHub Pages deployment: success.

Stage 8.6 is closed for its documented Isolated / One-Way BTCUSDT model
scope. This is not a claim of tick-level exchange execution fidelity or
strategy profitability. The legacy float-based `engine.py` has not been
replaced. Cross Margin, Hedge Mode, private account state, and live order
execution remain out of scope.

**Stage 9.0 — historical data quality gate complete (2026-12-06).**
The 730-day Bybit BTCUSDT bundle
`[2024-12-06T00:00:00Z, 2026-12-06T00:00:00Z)` passed semantic audit:
70,080 Last/Mark 15m candles each, 17,520 Last/Mark 1h candles each, and
2,190 funding events. There are no candle gaps, duplicates, invalid/out-of-
range rows, Last/Mark grid mismatches, Decimal 15m→1h aggregation mismatches,
or manifest hash mismatches. The detailed evidence and archive hash are in
[the Stage 9.0 audit findings](audit-findings.md#stage-90--730-day-bundle-audit-2026-12-06).

Limitations remain explicit: current Instrument Metadata and Risk Limit
snapshots do not establish historical parameter values; 8-hour spacing in
the observed Funding series does not prove the historical exchange funding
interval; SHA-256 agreement proves internal consistency, not source
authenticity.

**Stage 9.1 — H1 and H2 hypothesis approval COMPLETE (2026-12-06).** H1 was approved and subsequently rejected on Validation. H2 v1's fixed Donchian/volume rules and Bonferroni multiplicity treatment were separately approved and registered; its Decimal signal module and Validation-only lifecycle runner are implemented and covered by synthetic tests. No historical H2 evaluation has run. See [H2 specification](stage-9.1-h2-hypothesis-proposal.md) and [H2 registry record](../../research-results/hypotheses/H2-v1.json). Approval and implementation do not establish profitability.

**Stage 9.2 — reference dataset freeze COMPLETE (2026-12-06).** The immutable
reference is `BYBIT_BTCUSDT_LINEAR_730D_2024-12-06_2026-12-06_V1`, recorded in
[the reference dataset manifest](../../research-results/reference-datasets/BTCUSDT_BYBIT_730D_2024-12-06_2026-12-06.v1.json).
It pins the exact ZIP SHA-256, Git blob identity, UTC `[start,end)` range,
bundle manifest SHA-256, all five CSV and per-dataset manifest hashes, and
both current metadata snapshot hashes. Audit status remains
`PASS_WITH_LIMITATIONS`; see [audit findings](audit-findings.md).

**Current research status: Stage 9.4 implementation and Stage 9.5–9.6 corrected Validation complete for H1 v1; candidate rejected.** The corrected half-open Validation v2 produced 559 completed trades, net expectancy −13.0824 USDT/trade, net profit factor 0.4205 and maximum drawdown 74.06%. The original v1 report is superseded. All six walk-forward folds were negative (0/6 positive versus 5/6 required). The final Test was not opened. Stage 9.3 Random Entry semantic repeat after lifecycle changes is complete: 1,000/1,000 paths and the approved semantic SHA-256 match. No H1 tuning, paper trading, testnet or live execution is implied.

## 11. Non-negotiable safety rule

Until Gates A–E pass and separate explicit authorization is given, the system must not place real orders. `ENABLE_LIVE_TRADING=false` remains the required default. A configuration flag alone is not proof that live execution is implemented or safe.


## 12. Historical implementation status note (2026-12-05)

This section records the earlier adapter milestone only. Its statement that margin, liquidation and intrabar checks remained future gates was accurate at that point in the implementation history, but is superseded by Sections 18–27 below and the current repository status in Section 10. The read-only Bybit adapter remains the public-data boundary; later sections document the subsequent risk primitives, simulation contours, historical bundle and regression coverage. See [audit-findings.md](audit-findings.md) for the current evidence-based status.


## 13. Mark Price adapter correction (2026-12-05)

The read-only Mark Price Kline adapter now follows the documented Bybit reverse-chronological page order: when a page reaches 1000 rows, the next request moves its `end` boundary backwards from the oldest candle in that page. It validates source symbol/category, aligned timestamps, OHLC values, duplicate conflicts, and requested-range completeness. This remains an adapter-level milestone, not proof of persistence or backtest integration. Official endpoint contract checked 2026-12-05: https://bybit-exchange.github.io/docs/v5/market/mark-kline.


## 14. Mark Price persistence and provenance (2026-12-05)

A separate Mark Price data path now exists:
- downloader CLI: `python -m src.market_data.mark_price_cli`;
- accepted intervals: BTCUSDT 15m and 1h;
- output: `data/mark_price/BTCUSDT_<interval>_mark_price.csv` plus a JSON manifest;
- range contract: UTC `[start, end)`, closed candles only;
- manifest includes source endpoint, API version, category, symbol, price type, interval, requested range, retrieval timestamp, code version, row count, quality summary, and CSV SHA-256;
- incomplete or structurally invalid datasets are rejected instead of being silently repaired.

This is still a separate research dataset. It has not been wired into the backtest or liquidation model. A real downloaded range must be inspected before Gate 1 can close. The official Mark Price endpoint contract was checked on 2026-12-05: https://bybit-exchange.github.io/docs/v5/market/mark-kline.


## 15. Real Mark Price source validation workflow (2026-12-05)

A manual-only GitHub Actions workflow, .github/workflows/mark-price-real-data-check.yml, downloads actual public Bybit V5 Mark Price candles for BTCUSDT at 15m and 1h over one shared UTC [start, end) range. It persists both CSV datasets and manifests and uploads them as one 14-day artifact. It uses no API credentials or private endpoints. The workflow must be started manually; its existence is not evidence that the API was reached. GitHub runner geolocation may result in HTTP 403. Stage 1 remains open until a successful artifact is inspected and independently validated.


### 15.1 First real-data attempt (2026-12-05)

The manual workflow was run once (`47523530010`). The GitHub-hosted AWS `us-west-2` runner received HTTP 403 from the public Bybit Mark Price endpoint on the first 15m request. No CSV/manifest was produced and the 1h request did not run. The artifact step found no files. This is a runner access restriction, not a successful data validation; Gate 1 remains open. Do not bypass Bybit regional restrictions or treat retries from the same runner region as meaningful.


## 16. Real Mark Price dataset validation (2026-12-05)

The user-provided 90-day BTCUSDT Mark Price bundle (Bybit V5 Mark Price Kline, linear) has been independently audited from its stored Workers KV record. The 15m series contains 8,640/8,640 candles and the 1h series 2,160/2,160. Both are ascending, aligned, in-range, structurally valid, and gap/duplicate-free. Recomputed CSV SHA-256 hashes match the manifests. All 2,160 1h OHLC bars exactly match aggregation of the four corresponding 15m bars.

This completes the historical Mark Price data acquisition/quality gate for the supplied sample. It does not integrate Mark Price into the backtester or liquidation logic. Source attribution remains based on the uploader-provided manifest and share service; hashes verify stored-byte integrity, not the original exchange response cryptographically. The share is retained in Workers KV for 30 days, not as a permanent archive. See [audit-findings.md](audit-findings.md) for hashes and detailed counts.



## Instrument metadata input contract (verified 2026-12-05)

The current Bybit V5 BTCUSDT linear perpetual specification is obtained from
`GET /v5/market/instruments-info?category=linear&symbol=BTCUSDT`.
The adapter must preserve the response's exchange `time` in milliseconds and
parse financial filters/rates directly from strings into `Decimal`.

The minimum normalized contract includes:

- Contract identity: symbol, contract type, status, base, quote, and settlement coin.
- Price filter: minimum/maximum price and tick size.
- Quantity filter: minimum quantity, quantity step, maximum limit quantity,
  maximum market quantity, and minimum notional.
- Leverage filter: minimum/maximum leverage and leverage step.
- Funding metadata: interval in minutes and upper/lower instrument funding bounds.
- Unified-margin support flag and exchange response timestamp.

Instrument filters are mutable exchange inputs. In particular, maximum order
quantities must not be treated as permanent constants. Every experiment that
uses them must record the exact timestamped metadata snapshot. The 2026-12-05
BTCUSDT snapshot and exact values are recorded in
`docs/futures-core/audit-findings.md`.

This metadata contract does not define Risk Limit tier selection or IM/MM
calculations. Those belong to the next gate and must use separately verified
risk-limit data and formula tests.

## 17. BTCUSDT Risk Limit input contract (verified 2026-12-05)

The current Bybit V5 endpoint is
`GET /v5/market/risk-limit?category=linear&symbol=BTCUSDT`.
The supplied successful response contains 35 tiers, from a 300,000 USDT
position limit to 1,200,000,000 USDT.

The API's `maintenanceMargin` and `initialMargin` values are fractional
rates, not percentage-point values requiring division by 100. For example,
the first tier's `0.0033` means 0.33%, and the second tier's `0.005`
means 0.5%. The adapter must preserve these exact Decimal values.

The lowest tier has an empty `mmDeduction`; it is the base tier and its
deduction is zero. Empty deductions on any higher tier are invalid. For each
subsequent tier, Bybit's published recurrence is:

`deduction[n] = limit[n-1] * (MMR[n] - MMR[n-1]) + deduction[n-1]`.

The complete 35-tier snapshot was checked against this recurrence. The API
response timestamp is `1796480749323` (2026-12-05T14:25:49.323Z).
The normalized snapshot is covered by an offline fixture and exact Decimal
assertions. These inputs are time-sensitive and must be refreshed and stored
with each reproducible experiment.

This contract only validates and normalizes exchange inputs. It does not by
itself implement position-tier selection, Initial Margin, Maintenance Margin,
fee reserves, or liquidation. The formula stage must explicitly declare
margin mode, position mode, leverage, and fee treatment before calculation.


## 18. Isolated IM/MM calculation contract (2026-12-05)

**Scope fixed by user:** Bybit V5 BTCUSDT USDT linear perpetual, Isolated
Margin, One-Way mode, LONG or SHORT, Auto Add Margin disabled, constant
leverage for the life of a position, and no open-order margin in this first
position-only calculation. Cross Margin and Hedge Mode are out of scope.

The deterministic calculation lives in `src/backtesting/isolated_margin.py`.
It accepts normalized Risk Limit tiers and has no network or filesystem I/O.

Let:
- `Q` = positive BTC position quantity;
- `E` = average entry price;
- `M` = current Mark Price;
- `L` = selected constant leverage;
- `f` = estimated closing taker fee rate;
- `V_entry = Q × E`;
- `V_mark = Q × M`.

The Risk Limit tier is selected using `V_mark`: the first tier whose
inclusive `riskLimitValue` is greater than or equal to the current Mark Price
position value. A value above the highest tier is rejected. The selected
tier's `maxLeverage` is enforced. The API `initialMargin` rate is not
substituted for the user's leverage; it is the tier's maximum-leverage
requirement (for example, 0.0066 corresponds to 1/150, rounded by Bybit).

Bybit's isolated USDT formula uses entry-price notional for position IM and
Mark Price notional for position MM:

- Estimated close fee, LONG:
  `Q × E × (1 − 1/L) × f`.
- Estimated close fee, SHORT:
  `Q × E × (1 + 1/L) × f`.
- Position IM:
  `V_entry / L + estimated_close_fee`.
- Base position MM:
  `V_mark × selected_tier.MMR − selected_tier.mmDeduction`.
- Position MM including estimated close fee:
  `base_position_MM + estimated_close_fee`.

For the supplied account fee screenshot, the model uses the standard crypto
futures taker rate `f = 0.001` (0.1%). The maker rate `0.00036` is recorded
as account tariff context but is not used for the conservative estimated
closing fee: Bybit's published position IM/MM display formulas explicitly use
the taker closing fee. Actual execution fees remain fill-specific and are not
simulated by this calculation. The opening fee is an execution cashflow and
is not added to this position IM formula.

All values are exact `Decimal`; no rounding is applied inside the formula.
Exchange tick/quantity rounding belongs at order construction, not in this
pure calculation. This calculation does not yet calculate liquidation price,
bankruptcy price, isolated wallet equity, funding, liquidation fee, or actual
liquidation execution.

Official Bybit Help Center materials checked 2026-12-05:
- Initial Margin (USDT Perpetual and Expiry Contracts):
  https://www.bybit.com/en/help-center/article/Initial-Margin-USDT-Contract
- Maintenance Margin (USDT Perpetual and Expiry Contracts):
  https://www.bybit.com/en/help-center/article/Maintenance-Margin-USDT-Contract
- Updated margin calculation logic:
  https://www.bybit.com/en/help-center/article/Understanding-the-Adjustment-and-Impact-of-the-New-Margin-Calculation

The user-provided 35-tier BTCUSDT Risk Limit snapshot timestamped
2026-12-05T14:25:49.323Z is used by regression fixtures; it is not a permanent
exchange constant and must be refreshed for future experiments.

### Correction of the isolated IM basis note (2026-12-05)

The appended note below this section previously claimed that isolated position IM uses Mark Price. That interpretation was incorrect because it applied the generic Initial Margin article without the margin-mode-specific rule. The current Bybit article “The New Margin Calculation: Adjustments and Implications” explicitly states that in USDT/USDC Isolated Margin, Position IM remains entry-price based while Position MM uses Mark Price. The formula contract in Section 18 above is authoritative for this repository's Isolated + One-Way scope. The code and regression tests now use `V_entry / L + estimated_close_fee` for IM.

Official source checked 2026-12-05; article last updated 2026-06-18: https://www.bybit.com/en/help-center/article/Understanding-the-Adjustment-and-Impact-of-the-New-Margin-Calculation.


## 19. Isolated liquidation-price estimate (Stage 4, 2026-12-05)

The pure calculation is implemented in
`src/backtesting/isolated_liquidation.py` for the same scope as Section 18:
Bybit V5 BTCUSDT USDT linear perpetual, Isolated Margin, One-Way, fixed
leverage, Auto Add Margin disabled, no open orders, and extra margin added
fixed at 0 USDT.

Inputs:
- `Q`: positive BTC quantity;
- `E`: average entry price;
- `M`: current Mark Price;
- `L`: constant leverage;
- `r`: tier Maintenance Margin Rate;
- `D`: tier Maintenance Margin Deduction.

Bybit's isolated USDT liquidation-price equations are:

- LONG: `LP = (Q*E - Q*E/L - D) / (Q - Q*r)`.
- SHORT: `LP = (Q*E + Q*E/L + D) / (Q + Q*r)`.

These are the official equations with `Extra Margin Added = 0`. Therefore
the taker-fee adjustment applied to non-zero extra margin has no effect on
this LP calculation. Estimated closing taker fee remains included in the
position IM/MM calculation from Section 18; do not add it a second time to
this published LP equation.

**Tier selection at LP is a model inference explicitly approved by the user,
not a documented step-by-step Bybit algorithm.** The current tier is first
selected from `Q × M`. For the LP, the implementation evaluates each tier's
candidate equation and accepts only a candidate for which `Q × LP` lies in
that tier's interval: `(previous tier riskLimitValue, current tier
riskLimitValue]`. Exactly one candidate is required; zero or multiple
candidates fail closed. The selected tier supplies both MMR and
mmDeduction. This resolves the price/tier circular dependency without
silently freezing the current-Mark tier. The reported current tier and LP
tier are kept separately.

Risk Limit tiers are based on position value (quantity × Mark Price), not
leverage or entry price. Open limit orders are excluded from this first
position-only model. Bybit states that order value can contribute to
account-level tier/MM requirements, but this implementation does not
simulate order MM; the position LP estimate remains position-only.

No tick-size rounding is applied to theoretical LP. Tick rounding and actual
liquidation execution belong to later execution/intrabar modeling. LP is not
bankruptcy price and does not model liquidation execution price or fees.

**BTCUSDT snapshot warning:** an illustrative example sometimes shown in
Bybit's general MM article uses 2.5% and 500 USDT for a generic example.
Those are not the supplied BTCUSDT tier-2 values. The user-provided
BTCUSDT V5 snapshot dated 2026-12-05 has tier 2 MMR 0.5% and
mmDeduction 510 USDT. The fixture, not a generic illustration, is used for
BTCUSDT calculations.

Official Bybit Help Center source checked 2026-12-05; article last updated
2026-06-18:
https://www.bybit.com/en/help-center/article/Understanding-the-Adjustment-and-Impact-of-the-New-Margin-Calculation
Maintenance Margin article, last updated 2026-04-16:
https://www.bybit.com/en/help-center/article/Maintenance-Margin-USDT-Contract

**Stage 4 status:** formula and self-consistent tier inference are
implemented with deterministic Decimal tests, including LONG/SHORT and
the full 35-tier snapshot. The implementation and its regression coverage
are complete for the declared Isolated / One-Way model; this does not model
actual liquidation execution.


## 20. Stage 4 boundary: 1x LONG may have no positive liquidation price

The Bybit isolated LONG equation has numerator
`Q × E − (Q × E / L) − mmDeduction` when extra margin is zero.
At exactly 1x leverage (`L = 1`), the first two terms cancel. The lowest
BTCUSDT tier has zero deduction, yielding a theoretical LP of exactly zero;
all higher tiers have a positive deduction and therefore a negative
candidate. None is a positive, self-consistent Mark Price liquidation
threshold. A zero/negative LP is not a usable positive market price.

The calculator therefore fails closed with
`no positive liquidation price exists under the supplied isolated-margin assumptions`
when every tier candidate is non-positive. This is distinct from a positive
candidate that cannot be assigned uniquely to a tier. The 35-tier regression
test explicitly covers the 1x LONG boundary instead of incorrectly requiring
every tier/side/leverage combination to produce a positive LP.

This does not change Bybit's formula or imply that a 1x LONG position cannot
lose value. It states only that the specified theoretical isolated-margin
equation has no positive liquidation trigger under these assumptions.


**Stage 4 verification:** the 1x LONG non-positive-price boundary is covered
by an explicit fail-closed regression. GitHub Actions on commit
`abdf00e8b83c201a3245f8c2544a5ed99df79868` reported 389 passing tests in
both the full Python and offline unit-test workflows. Stage 4 is closed for
the declared model scope and supplied BTCUSDT tier snapshot; this is not
backtester integration or validation of exchange liquidation execution.


## 21. Stage 5 — intrabar liquidation trigger detection

The isolated liquidation-price equation in
`src/backtesting/isolated_liquidation.py` is unchanged. Stage 5 is a
separate detector in `src/backtesting/intrabar_liquidation.py`: it accepts
a previously calculated positive liquidation-price Decimal and one
`MarkPriceBar`. It neither derives nor adjusts the liquidation price.

For a LONG, liquidation is considered touched when Mark Price low is less
than or equal to the supplied liquidation price. For a SHORT, it is touched
when Mark Price high is greater than or equal to that price. Equality counts.
An opening gap through the threshold is flagged separately and records the
candle open as the first observable Mark Price; an intrabar wick records the
threshold as the crossed level. Neither value is an actual liquidation fill.

The detector validates positive finite Decimal OHLC, OHLC relationships,
timestamp, side, and liquidation price. It accepts only the typed Mark Price
bar; Last Price candles are not an input. Candle interval alignment and
series completeness remain responsibilities of the upstream Mark Price
loader/quality gate.

OHLC does not reveal the path within a candle. If a later simulator
integration finds liquidation and a protective stop or target both touched
in one candle, the conservative policy is to classify liquidation as the
outcome (worst case for the position). This detector alone does not model
protective orders, event timestamps, liquidation fees, bankruptcy price, or
execution/fill price. It is a trigger-observation primitive, not a liquidation
execution simulator.

**Stage 5 verification:** focused and full Python CI on commit
`b9f67ac7a3a7cc355f9835dfd9c2f8136900bd8a` both passed (408 tests each).
The pure detector and tests are separate from and do not modify the Stage 4
formula. Backtester integration and combined stop/target event resolution
remain explicitly unimplemented.


## 22. Stage 6 — partial-fill simulation (2026-12-05)

A separate deterministic simulator is implemented in
`src/backtesting/partial_fills.py`. It is not integrated into the baseline
backtester and does not alter the Stage 4 liquidation formula or Stage 5
Mark Price trigger detector.

### Input contract and timing

Each execution interval is a paired record:
- Last Price OHLCV candle, including base-coin volume in BTC and optional
  quote turnover in USDT;
- Mark Price OHLC candle with the exact same candle-open timestamp.

A signal derived from the close of candle N may execute no earlier than the
open of candle N+1. The simulator rejects a first execution candle that is
not the immediate next interval and rejects gaps in the supplied paired
series. It uses only the Last Price open as the execution reference. Mark
Price is required in the paired input for downstream risk/liquidation work,
but is never substituted for Last Price and never used to calculate fills.

Bybit V5 `GET /v5/market/kline` documents that for USDT linear contracts
`volume` is in base coin (BTC for BTCUSDT), while `turnover` is in quote
coin (USDT). The two fields are not interchangeable. Mark Price Klines
contain OHLC only; no volume is synthesized for them.

### Order and fill policy

- Order quantity is expressed in BTC and rounded down to the instrument
  `qtyStep`. `quantity_from_usdt_notional` converts a requested USDT
  notional to BTC using an explicit reference price and quantity step.
- Each candle's maximum simulated slice is
  `floor_to_qtyStep(candle_base_volume × participation_limit)`, capped by
  the instrument's current `maxMktOrderQty`.
- `carry` models sliced/TWAP-like execution, not a resting remainder of a
  real market order. The remainder is retried at each subsequent candle open
  for at most `max_candles`.
- `cancel` is IOC-like: the unfilled remainder is cancelled after the first
  execution candle.
- Entry and stop-exit participation limits are independent configuration
  values. A stop exit can therefore use a higher participation limit; no
  universal stop-exit multiplier is assumed.
- A remainder below `minOrderQty`, `qtyStep`, or the instrument minimum
  notional at the current reference open is cancelled. A slice below the
  exchange minimum quantity/notional is not filled.
- Each fill has its own timestamp, reference open, execution price,
  participation ratio, slippage, and fee. The result exposes cumulative
  filled quantity and volume-weighted average fill price. For an opening
  order, these are the quantity and average entry price that a later
  liquidation calculation must consume; it must not use the requested
  quantity.

### Slippage and rounding

For each fill:
`slippage_bps = fixed_spread_bps + impact_bps_at_full_participation × (filled_qty / candle_base_volume)`.

The fixed spread and impact coefficient are explicit configuration inputs,
not calibrated Bybit market facts. This linear participation-impact curve is
a transparent v1 approximation; it does not reconstruct the order book,
queue position, latency, or actual market impact. Sensitivity analysis and
calibration against trade/order-book data remain necessary.

BUY execution prices are rounded up to `tickSize`; SELL execution prices
are rounded down to `tickSize`, preserving adverse rounding. Fees are
calculated separately on each actual simulated fill:
`fee = fill_qty × fill_price × fee_rate`.

The simulator converts float inputs through `Decimal(str(value))` at its
boundary, then performs quantity, price, slippage, notional, and fee
arithmetic using `Decimal`.

Official Bybit V5 Kline contract checked 2026-12-05:
https://bybit-exchange.github.io/docs/v5/market/kline

**Scope limitation:** this is a standalone fill primitive, not a complete
broker or order lifecycle. It does not integrate with strategy signals,
existing position state, the baseline backtester, liquidation detection,
stop/target arbitration, or the financial ledger. It does not place or
cancel real exchange orders. The Mark Price series is required as a paired
input contract, but the Stage 1 persistence CLI currently documents 15m/1h;
a 5m experiment must first acquire and validate both Last Price and Mark
Price 5m datasets. The public Mark Price adapter accepts the Bybit 5m
interval, but adapter support alone is not proof of a persisted 5m dataset.


**Stage 6 verification:** commit
`3551a270bbadb907b9b0bbd830473ce33ebc5891` passed both GitHub Actions
Python workflows on 2026-12-05: the full Python suite and offline unit-test
workflow each reported **427 passed**. The Pages build and deployment also
completed successfully. Stage 6 is closed as a standalone, tested partial-fill
primitive only; it is not integrated into the baseline backtester and does
not close Stage 7 (ledger).


## 23. Stage 7 — event-based financial ledger

`src/backtesting/ledger.py` implements deterministic event replay for the
declared BTCUSDT USDT linear, Isolated Margin, One-Way model. It uses
`Decimal` for all financial arithmetic and reuses
`calculate_isolated_margin` rather than duplicating the Stage 3 formula.

### Event contract

The ledger accepts ordered, uniquely identified events:
- `MarkPriceEvent`: updates the valuation Mark Price. A fill requires a
  Mark Price update at exactly the same timestamp.
- `FillEvent`: records one actual simulated BUY/SELL fill, its execution
  price, quantity, and already-calculated fee. The helper
  `fill_event_from_partial_fill` adapts Stage 6 `Fill` records without
  recalculating the fill price or fee.
- `FundingSettlementEvent`: records the signed funding rate and Mark Price
  at settlement. Positive rate means LONG pays and SHORT receives; negative
  rate reverses the cashflow.
- `ExternalCashFlowEvent`: records explicit deposits, withdrawals,
  liquidation fees, or other externally supplied cash adjustments. Debits
  are negative values.

Events must be nondecreasing by timestamp. Same-timestamp events are replayed
in the supplied order, allowing Mark Price update before a fill at candle
open. A fill and funding settlement at the same timestamp are rejected:
OHLC/history does not establish their order.

### Position and balance conventions

The ledger maintains one net signed position (positive quantity = LONG,
negative = SHORT). Same-direction fills update quantity-weighted average
entry price. Opposite fills realize PnL only on the closed quantity; a fill
larger than the existing position closes it and opens the residual in the
opposite direction at that fill price.

- `realized_pnl` is cumulative gross realized PnL.
- `fees_paid` is the sum of actual positive fee amounts supplied per fill.
- `funding_cashflow` is signed: credits positive, payments negative.
- `external_cashflows` is signed and includes explicitly supplied cash
  adjustments.
- `balance = initial_balance + realized_pnl - fees_paid + funding_cashflow + external_cashflows`.
- `unrealized_pnl = signed_position_quantity × (Mark Price − average_entry_price)`.
- `equity = balance + unrealized_pnl`.

Initial Margin and Maintenance Margin are recalculated through the existing
Stage 3 function after each relevant event, using the current Mark Price and
current position notional. The current Risk Limit tier ID is exposed in each
snapshot. Initial Margin is a reservation, not a cash debit; therefore
`available_balance = balance − initial_margin`. Estimated closing taker
fee inside the Stage 3 margin reserve is not charged again as a realized fee.
Actual fees are charged only from fill events.

### Scope and exclusions

The ledger is a standalone event-replay component; it is not wired into the
baseline `engine.py` or a strategy/backtest run. It accepts actual simulated
fill events, including a fill tagged `liquidation`, and can record an
explicit liquidation-fee cash debit, but it does not generate liquidation
fills, estimate liquidation execution price/fee, or infer a liquidation
loss from the Stage 5 trigger detector. The fee amount must be supplied
explicitly; no unverified liquidation-fee rate is assumed.

Funding settlements must be supplied as explicit historical events. This
module does not fetch or synthesize historical funding data. It does not
implement cross margin, hedge mode, multiple simultaneous positions,
Auto Add Margin, or real exchange account reconciliation.


### Hand-calculated ledger reference

For a LONG of 0.010 BTC opened at 50,000 USDT with a 0.50 USDT
opening fee and initial balance 1,000 USDT:
- After entry: balance = 999.50 USDT; at Mark Price 51,000, unrealized
  PnL = +10 USDT and equity = 1,009.50 USDT.
- At positive funding rate 0.001 and settlement Mark Price 51,000:
  funding cashflow = `-0.010 × 51,000 × 0.001 = -0.51 USDT`.
- Closing at 52,000 realizes gross PnL
  `0.010 × (52,000 − 50,000) = 20 USDT`; with 0.52 USDT closing
  fee, final balance = `1,000 + 20 − 0.50 − 0.52 − 0.51 = 1,018.47 USDT`.
- At entry, Stage 3 IM reserve is
  `0.010 × 50,000 / 10 + 0.45 = 50.45 USDT` (tier 1 and
  0.001 taker close-fee assumption). It is reserved, not debited again.


## 24. Stage 8 — first integrated simulation contour

Added `src/backtesting/integrated_simulation.py` as a first vertical integration
slice. It accepts an explicit, externally generated entry intent; it does not
generate strategy signals.

The contour performs the following sequence:
1. Requires continuous, timestamp-aligned Last Price OHLCV and Mark Price OHLC
   candles beginning at the candle immediately after the signal candle.
2. Simulates entry fills at Last Price opens using the Stage 6 partial-fill
   primitive, one candle at a time. This allows risk checks between carried
   slices and preserves the actual fill quantity, execution price, and fee.
3. Posts Mark Price updates and actual fills to the Stage 7 Decimal ledger.
4. Uses the ledger's actual position quantity and weighted average entry price
   to recalculate isolated IM/MM and the Stage 4 liquidation-price estimate.
5. Checks each Mark Price candle's high/low with the Stage 5 intrabar detector.
6. Posts only explicitly supplied historical funding settlement events and
   Mark Price close updates to the ledger.

The contour uses the established model: Bybit V5 BTCUSDT USDT linear,
Isolated Margin, One-Way, fixed 10x in the reference tests, Auto Add Margin
disabled, no added margin, Mark Price for margin/liquidation and Last Price
for simulated execution. Leverage, fees, metadata, risk tiers, execution
participation, spread, impact, and funding events are explicit inputs.

**Important boundary:** a liquidation touch halts the contour and returns the
trigger observation plus the ledger state immediately before any hypothetical
liquidation execution. It does not create a liquidation fill, bankruptcy
price, liquidation fee, or final post-liquidation balance. Protective
stop/target execution and strategy signal generation are not yet integrated.
A liquidation touch and funding settlement in the same candle is rejected
because OHLC cannot establish their order. This first slice is not a complete
Stage 8 closure and does not replace the legacy float-based baseline engine.


For the intrabar LP estimate, the integration contour selects the current
Risk Limit tier using the adverse Mark Price extreme in that candle
(LONG: Mark Price low; SHORT: Mark Price high). The ledger's balance and
unrealized PnL remain marked only at the candle open/close values; the OHLC
extreme is used for conservative risk-tier validation and the Stage 5 trigger
check, not treated as an exact-time ledger event.


## 25. Stage 8 — protective Stop Loss / Take Profit execution v1

Added `src/backtesting/protective_exits.py` and
`tests/test_protective_exits.py`. This is a separate multi-candle exit
simulation contour that starts from an already-open ledger position; it does
not yet combine entry generation/fills and protective exits in one public
entry-simulation call.

Each protective order independently declares:
- Stop Loss or Take Profit trigger level (positive Decimal).
- Trigger source: `last_price` or `mark_price`.

Trigger rules:
- LONG Stop Loss: selected-source low <= level; LONG Take Profit:
  selected-source high >= level.
- SHORT Stop Loss: selected-source high >= level; SHORT Take Profit:
  selected-source low <= level.
- The trigger is evaluated from the selected source's OHLC.
- On a gap through the trigger at the selected source's candle open,
  execution reference is the Last Price candle open.
- Otherwise the trigger level is clamped into the Last Price
  [low, high] range; if the trigger is outside that range, the nearest
  Last Price boundary is used.
- Execution always uses Last Price, never Mark Price, and adverse slippage
  is added after selecting the execution reference.
- The first partial slice is simulated in the trigger candle. A carried
  remainder uses Last Price open on each subsequent candle.
- Volume participation uses Last Price base volume and the independent
  `stop_exit_participation_rate`; quantity is capped by the actual open
  position, `maxMktOrderQty`, `qtyStep`, `minOrderQty`, and min notional.
- Each actual fill and its actual fee are replayed through the existing
  Decimal ledger. The caller supplies the initial open position and prior
  ledger events; the simulator does not create an entry.

Because OHLC cannot establish intrabar event time, fill timestamps are
bucketed at the candle-open epoch for deterministic ledger ordering. This is
not a claim that the fill occurred exactly at candle open.

Arbitration was deliberately outside this v1 implementation and is added in
Section 26 below. Actual liquidation execution and automatic integration into
`run_integrated_entry_simulation` remain out of scope.


## 26. Stage 8 — intrabar arbitration of SL / TP / liquidation

Added `src/backtesting/intrabar_arbitration.py` and connected it to
`run_protective_exit_simulation`.

### Event ordering policy

- Trigger sources remain independent for SL and TP: Last Price or Mark Price.
- Liquidation is evaluated only from Mark Price and a liquidation-price
  estimate recalculated from the current ledger position and the adverse
  Mark Price extreme (LONG low, SHORT high).
- When an opening gap has already crossed an event level, that open event is
  ordered before a different event that is only touched later in the candle.
- When multiple events are touched in the same unresolved OHLC bucket,
  liquidation wins over any protective event.
- When SL and TP are the only simultaneous protective events, the default is
  `stop_loss_first`. The caller may explicitly choose
  `take_profit_first` using `IntrabarArbitrationPolicy`. This setting does
  not override liquidation priority.
- Without 1m refinement, the parent candle is one unresolved OHLC bucket.
  A tie-break is a conservative modeling policy, not recovered price path.

### Optional 1m refinement and execution

`run_protective_exit_simulation` accepts optional
`one_minute_bars_by_timestamp`, keyed by each parent candle's open epoch
milliseconds. If supplied:
- Every parent candle must have exactly one complete 1m segment.
- Segment timestamps must be continuous and minute-aligned.
- Last Price OHLCV and Mark Price OHLC must aggregate exactly to the parent.
  Quote turnover is also checked when the parent carries that field.
- Missing minutes, conflicting aggregates, or incomplete mappings fail closed.
- This behavior belongs to the separate `run_protective_exit_simulation`
  contour. The unified lifecycle runner does not flatten minute bars for fills:
  it uses validated 1m data only to refine event arbitration, while entry,
  protective and liquidation fills plus `max_candles` remain parent-interval
  based. This avoids silently changing order carry cadence in the unified run.
- If SL and TP both trigger in the same 1m candle, the configured protective
  tie-break applies. If liquidation also triggers in that same minute,
  liquidation wins. No order is inferred inside a 1m candle.
- A fill or liquidation event in the same unresolved minute as a funding
  settlement is rejected. Events in distinct minute buckets are ordered by
  their bucket timestamps.

The arbitration result records the winning event, trigger source/level,
minute or parent bucket timestamp, whether the event was at open, and the
resolution granularity. Intrabar timestamps remain bucket labels, not exact
trigger timestamps.

### Liquidation boundary

A liquidation winner returns `status="liquidation_triggered"`, the
liquidation-price estimate, arbitration details, and the ledger state marked
at the event bucket's open. It does **not** create a liquidation fill,
bankruptcy price, liquidation fee, or final post-liquidation balance. Those
belong to Stage 8 point 3 and require a separately agreed execution model.
The protective-exit contour still starts from an already-open position; it
does not yet combine the entry and exit lifecycle in one integrated run.


## 27. Stage 8 — isolated liquidation ladder and bankruptcy settlement

Implemented:
- `src/backtesting/liquidation_execution.py`;
- `LiquidationSettlementEvent` and allocated isolated position margin in
  `src/backtesting/ledger.py`;
- `tests/test_liquidation_execution.py`.

### Assumptions and account model

Scope remains Bybit V5 BTCUSDT USDT linear perpetual, Isolated Margin,
One-Way, fixed leverage, Auto Add Margin disabled, no active orders, no
extra margin, and no live execution.

The ledger's `balance` remains total wallet cash after realized PnL, fees,
funding and external cashflows. `isolated_position_margin` is the allocated
subset of that balance, not an additional asset and not an extra equity
component. It is initialized from entry notional / leverage (without adding
the estimated close-fee reserve), increased by same-direction entries, and
released pro rata on position reductions. IM reported by Stage 3 continues to
include the estimated close-fee reserve; this is kept distinct from allocated
collateral used by the Bankruptcy Price derivation.

For a funding payment:
1. Compute free balance above the greater of current required IM and
   allocated position margin.
2. Consume that free amount first.
3. Deduct any remainder from allocated isolated position margin.
4. Fail closed if the payment exceeds both sources.

Funding credits increase wallet balance and are not automatically added to
allocated position margin. Realized PnL on partial IOC fills is posted to
wallet balance; it is not automatically reallocated to remaining position
margin. This is a declared model assumption. Bybit documents that when
Available Balance is insufficient, funding may be deducted from position
Initial Margin, but the exact account-internal waterfall is not publicly
specified in the cited formula.

### Risk-tier reduction IOC

The liquidation tier is selected from current position value
`Q × adverse Mark Price`. If it is above the lowest tier, the modeled IOC
quantity is:

`floor_to_qtyStep(max(0, (Q × Mark Price − lower_tier.riskLimitValue) / Mark Price))`.

At the lowest tier, the partial-reduction IOC is skipped. The IOC is capped
by an explicit `ioc_participation_rate` against Last Price candle base volume
and Bybit `maxMktOrderQty`. The unfilled IOC remainder is cancelled; it is
never carried into a later candle.

OHLC cannot identify the exact time at which Mark Price crossed the
liquidation threshold or the contemporaneous Last Price. Therefore this
model uses the adverse Last Price boundary as the IOC execution reference
(LONG liquidation: Last low / SELL; SHORT liquidation: Last high / BUY),
then applies explicit spread/impact slippage and the configured taker fee.
This is a conservative bucket-level approximation, not an exchange IOC
execution reconstruction.

### Recheck and liquidation-engine takeover

After IOC replay, the remaining quantity, Mark Price tier and liquidation
threshold are recalculated using the remaining allocated position margin.
The adjusted LP generalizes the existing isolated formula by replacing
`Q × Entry Price / leverage` with the actual allocated margin `A`:

- LONG: `LP = (Q × E − A − mmDeduction) / (Q × (1 − MMR))`.
- SHORT: `LP = (Q × E + A + mmDeduction) / (Q × (1 + MMR))`.

This is a mathematical extension for the model's funding-adjusted isolated
margin balance; it is not a separately published Bybit formula. With
`A = Q × E / leverage`, it reduces to the Stage 4 Bybit equation.

If Mark Price still reaches the adjusted LP, a distinct
`LiquidationSettlementEvent` closes the remaining quantity at Bankruptcy
Price. The model uses:

- LONG: `BP = E − A / Q`, rounded up to tickSize.
- SHORT: `BP = E + A / Q`, rounded down to tickSize.

The ledger records the settlement as realized PnL, releases the remaining
allocated position margin, and charges no additional liquidation fee. The
event is not an ordinary Last Price market fill. The insurance fund's
surplus/deficit handling, actual market execution and ADL are not modeled.

### Official Bybit sources checked 2026-12-05

- UTA Trading Rules: Liquidation Process (article last updated 2026-10-15):
  https://www.bybit.com/en/help-center/article/UTA-Trading-Rules-Liquidation-Process
- Bankruptcy Price (article last updated 2026-08-11):
  https://www.bybit.com/en/help-center/article/Bankruptcy-Price-Perpetual-and-Expiry-Contracts
- Bybit Fees That You Need to Know (confirms no liquidation fee for
  Perpetual and Futures trading):
  https://www.bybit.com/en/help-center/article/Bybit-Fees-You-Need-to-Know

These are Help Center rules, not a guarantee that every private UTA account
path is reproduced. Cross Margin, Hedge Mode, open-order cancellation,
liquidation-engine market matching, insurance-fund accounting and ADL remain
outside this model.


## 19. Stage 8 — paired historical market and funding bundle (2026-12-05)

The Stage 8 historical input bundle is acquired from three independent public
Bybit V5 series for BTCUSDT linear perpetual:

- Last Price OHLCV: `GET /v5/market/kline`, 15m and 1h.
- Mark Price OHLC: `GET /v5/market/mark-price-kline`, 15m and 1h.
- Funding Rate settlement events: `GET /v5/market/funding/history`.

The CLI is `python -m src.market_data.bybit_history_bundle`. It accepts a
single UTC half-open range `[start, end)` aligned to both candle intervals.
The generated package stores Last Price and Mark Price in separate CSV files,
funding events in a separate CSV, and a manifest with row counts, quality
reports, retrieval time, source endpoints, and SHA-256 hashes.

Last/Mark candle timestamps must match exactly for each interval. Every 1h Last Price OHLCV and Mark Price OHLC bar must also match aggregation of its four 15m bars. No series is
filled from another source. Funding is not interpolated into candles. The
funding endpoint is limited to 200 rows per request; a full page causes the
requested time window to be split recursively until each subrequest is below
the cap.

The funding schedule audit uses the current instrument `fundingInterval`
against UTC-aligned expected settlement timestamps. This is a conservative
diagnostic only: the current instrument response does not prove that the
interval remained unchanged throughout historical data. Any missing expected
event or schedule irregularity fails the package validation; no synthetic
funding records are created.

The CLI and offline tests alone do not establish that a requested range is available from the user's network location. Stage 8 point 4 was closed for the user-provided seven-day bundle after inspecting all five CSVs, five dataset manifests and the bundle manifest: hashes matched, all 15m/1h candle series were complete and aligned, and each 1h series exactly matched aggregation of its four 15m bars. This closes the supplied sample only; it is not proof of a 90-day dataset or independent authentication of the archive's origin.

Official V5 endpoint contracts checked 2026-12-05:
- https://bybit-exchange.github.io/docs/v5/market/kline
- https://bybit-exchange.github.io/docs/v5/market/mark-kline
- https://bybit-exchange.github.io/docs/v5/market/history-fund-rate


### Stage 8.5 — real-history regression and integration status

The Stage 8.5 regression changes were merged into `main` on 2026-12-05 (merge commit `fb742a8105dc93f56b33ad02b032a48792af4313`). Both PR-head Python CI workflows passed with 515 tests each. Tests ran in GitHub Actions; no local pytest run is claimed.

The fixture contains 61 continuous paired BTCUSDT 15m Last Price / Mark Price candles and two Funding Rate events. It covers a SHORT entry → funding → Mark Price TP / partial exits path and a LONG entry → Mark Price liquidation trigger → isolated bankruptcy-price ledger settlement path. These are deterministic regression scenarios, not a strategy-performance evaluation or a single unified full-cycle runner.

Assumptions and limitations: Isolated Margin / One-Way; test instrument filters and Risk Limit tiers are fixed fixtures rather than historical metadata snapshots; taker fee 0.001; zero spread and impact for these vectors; Mark Price 15m open at the funding timestamp is used as a proxy because the fixture has no exact settlement Mark Price. OHLC does not reveal intrabar path. These results are not decision-grade evidence and do not establish profitability.

**Stage 8.6 status:** the unified lifecycle runner is implemented and CI-tested on PR #3; it is not yet merged into `main`. Stage 8.5 alone did not replace the legacy float-based baseline engine, and the Stage 8.6 runner does not replace it either.


## 28. Stage 8.5 closure and next gate

Stage 8.5 is complete and integrated into `main` as of merge commit
`fb742a8105dc93f56b33ad02b032a48792af4313`. The two Python CI workflows
passed on the PR head with 515 tests each. The tests validate the committed
regression fixture and declared model assumptions; they do not establish
strategy profitability, tick-level event ordering, or a unified production
runner.

Stage 8.6 implementation is present on PR #3 and passed both Python workflows (541 tests each) on code head `7b70e57afc16c716a67467ee922780408901161e`. It remains unmerged; the merge decision is separate. This PR does not replace legacy `engine.py` and does not add live execution.


## Stage 9.3 baseline assumptions (2026-12-06)

The approved baseline package freezes 10,000 USDT initial capital, 0.5% equity risk per trade, 2x maximum leverage, Isolated / One-Way, 0.055% taker fee on entry and exit, 1 bp spread and 1 bp impact per execution, and a +50% spread/impact stress scenario. Funding uses only explicit events from the frozen reference bundle and Mark Price 15m Open at the exact event timestamp. Random Entry comprises 1,000 reproducible paths with seed 20261206. Full semantics, cost treatment, controls, outputs and limitations are specified in [Stage 9.3 baseline specification](stage-9.3-baseline-spec.md). These are approved research assumptions, not measured historical spread/impact or account-specific fee data. Stage 9.3 implementation, tests and reproducible control outputs were completed and independently verified by run #42.


## Stage 9.3 initial Random Entry result (historical checkpoint)

The initial full run #37 (`47628485151`) completed 1,000/1,000 paths
with zero failures on simulation revision
`9a97ecf5b6bbeb34f605efa6c7de75f8be515734`. It produced mean net return
−93.05%, mean final equity 695.01 USDT, mean maximum drawdown 93.12%, and
mean net expectancy −9.797 USDT per completed trade. Its 158,628,607-byte
gzip artifact SHA-256 was
`ae9765f1e9b80e45c832c1e41f7badb709372008eedb541e2ebfa4b5ed6d37a3`.
The original workflow failed only when it attempted to commit that large
archive through the GitHub Contents API (HTTP 504). The archive was later
retained as an Actions Artifact. This is a historical checkpoint; final
reproducibility and closure evidence is recorded in Section 29.

## 28. Stage 9.3 incremental ledger processing (2026-12-06)

The repeated Random Entry run exposed a computational bottleneck: lifecycle
refreshes replayed the entire accumulated event history and rechecked all
historical snapshots after each candle. This made total work grow
quadratically with the number of events.

`LedgerReplaySession` now applies each event once and retains the Decimal
accounting state and latest snapshot. The lifecycle validates only snapshots
added since its previous validation and creates the immutable `LedgerResult`
once at completion. The original batch `replay_ledger()` remains unchanged
as an independent reference implementation for exact regression comparisons.
Same-timestamp funding, entry, liquidation-IOC and settlement ordering remains
fail-closed.

The baseline workflow fingerprints the complete `src/backtesting` and
`tools/research_results` source trees plus
`src/market_data/models.py`. Because the intentional refactor changes
per-path provenance, reproducibility is checked with a versioned semantic
SHA-256 that excludes only each path's `code_revision`; all decisions,
timestamps, fills, events and financial values remain covered. The raw gzip
SHA-256 remains recorded independently for artifact integrity.

The full 1,000-path calculation completed in run #42 in approximately
13m43s. The previous run #38 reached its 120-minute job timeout before
finishing; no exact speedup ratio is claimed because that run did not
complete. On the follow-up test-only commit
`b0194c384275f454cef001ea8709f3a862492a5e`, Python tests and Python unit
tests each passed 632 tests. The one intermediate test failure on commit
`d4c04a4e7ea58d7da7890245f764c91908683ef3` was a test-fixture shallow-copy
aliasing error; the fixture was corrected without changing simulation code.

## 29. Stage 9.3 closure — verified controls and reproducibility (2026-12-06)

Stage 9.3 is **CLOSED**. GitHub Actions run #42 (`47653799523`) completed
the frozen 730-day BTCUSDT reference calculation and all acceptance checks:

- NO_TRADE: 10,000 USDT final equity, 0% return.
- Buy & Hold: final equity 4,429.0270231671 USDT, net return
  −55.7097297683%, maximum drawdown 67.2562656406%. This remains an
  unleveraged spot-like descriptive control, not a directly comparable
  perpetual strategy.
- Random Entry: 1,000/1,000 paths completed, zero failures, 1,000 unique
  selected timestamps per path from the 70,079-candidate universe.
- Random Entry mean net return −93.0498600982%, median −93.1362847806%,
  mean final equity 695.0139901771 USDT, mean maximum drawdown
  93.1181680621%, and mean net expectancy −9.7970540845 USDT per
  completed trade.

Reproducibility was verified against the original run #37 artifact. The
raw gzip hashes differ because each path embeds its code revision, which
changed after the intentional Ledger performance refactor. A canonical
semantic SHA-256 removes only that per-path provenance field and covers
all other ordered path fields. Both original and repeat artifacts independently
produce semantic SHA-256
`ee0f5d83455183238fbc803b6cf33e5bdf57522ab8ee50550a3436f1ab08bc73`.
The reports' only differences are top-level/per-path code revision, raw
gzip SHA/size, and the added semantic-checksum metadata; every baseline
control value and all path-level decisions, fills, events and financial
metrics are identical.

Run #42 details: simulation code revision
`d4c04a4e7ea58d7da7890245f764c91908683ef3`; frozen archive SHA-256
`8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf`;
Random Entry config SHA-256
`6cac3839766a886aa8a191de3ea2f4afea983fc34aa20e48b7e5798be87afdd7`;
raw gzip SHA-256
`902d6ccb4b5781769ff91517884c82e27d92d5c3f705a2ab6970b508c9e92edd`,
158,624,403 bytes. GitHub Actions Artifact ID `15990147388`, retained
until 2027-03-06. ZIP integrity and gzip integrity passed; the compressed
artifact SHA matched the report and the semantic checksum was independently
recomputed from all 1,000 decompressed path records.

Python tests: 632 passed; Python unit tests: 632 passed; Pages build:
success. Full calculation step duration was approximately 13m43s. The
compact JSON report is committed under
`research-results/baselines/stage-9.3-control-baselines.v2.json`.

This historical status note is superseded: the user froze all remaining protocol inputs in Protocol 0.2.0, and H1 signal/risk/lifecycle integration is now implemented. The full frozen-data Validation run remains pending; final Test is still closed.

## 30. Stage 9.4–9.6 H1 Validation disposition (2026-12-06)

Corrected H1 Validation v2 excludes Funding events at or after the exclusive evaluation end. It produced 559 completed trades, net return −73.13%, net expectancy −13.0824 USDT/trade, net profit factor 0.4205 and maximum drawdown 74.06%. All six walk-forward folds had negative expectancy (0/6 positive versus 5/6 required). H1 is recorded as REJECTED_ON_VALIDATION in research-results/hypotheses/H1-v1.json. The initial v1 report is retained but superseded because it included the Funding event at the exclusive Validation/Test boundary. The final Test remains unopened. No parameter tuning, cost-stress sweep or final-Test bootstrap was performed. Stage 9 remains open.


## 31. Stage 9.4 — EMA/ATR signal extraction and engine consolidation status (2026-12-06)

The legacy EMA/ATR indicator logic has been extracted to `src/backtesting/ema_atr_strategy.py` as a Decimal, execution-agnostic signal generator. Its `StrategyDecision` carries optional ATR stop distance into `EntryIntent`; the unified lifecycle derives the tick-rounded Stop Loss from actual average entry fill and recalculates it when partial fills change the average.

A synthetic signal-parity test compares extracted decisions with actual legacy engine trade entry timestamps and directions. The fixture contains two crossovers, one while a legacy position is open; the assertion verifies the legacy flat-only suppression rule. A separate controlled one-trade fixture compares legacy and Decimal lifecycle entry/exit timestamps and prices, quantity, realized PnL, fees, funding and final balance. The Decimal sizing helper also matches legacy quantity on this zero-cost vector. The test supplies a separate synthetic Mark OHLC series equal to Last only within the fixture. It covers zero-fee and 0.00055 taker-fee cases, with zero funding/spread/impact, complete fills and no liquidation. Decimal sizing matches legacy only on the zero-fee vector. It does not establish parity under production spread/impact, partial fills, Mark/Last divergence or historical portfolio behavior.

The committed Stage 9.3 Random Entry report has been regenerated after the dynamic-stop lifecycle change (workflow run `47673337441`, code revision `87fbb119ca23513d80ceac9169cd46bc0b2a9b77`). All 1,000/1,000 paths completed, zero failed, and semantic SHA-256 matched the approved value `ee0f5d83455183238fbc803b6cf33e5bdf57522ab8ee50550a3436f1ab08bc73`. Report: `research-results/baselines/stage-9.3-control-baselines.v2.json`; detailed artifact ID `15998617112`. CI on package-boundary regression commit `21077099bb3b8565e1f6f0d7d767ca8a05c9912a` passed 696 tests in both Python workflows (runs `47676444257`, `47676444213`).

**Functional runtime consolidation is complete within the approved Step 0 scope.** Legacy `engine.py` still contains float-based execution/accounting but is not exported by the package root and has no runtime imports under `src/` or `tools/`; a regression test enforces this. It is retained only as a direct-import compatibility-test reference. The single-dataset CLI and six-dataset CLI are fail-closed stubs; the obsolete Last-only parser and minute Mark Price Funding proxy adapter have been removed from bundle_cli.py. The six-dataset Actions workflow is explicitly disabled. The bundle lacks paired Mark OHLC and complete Funding/instrument/risk metadata, so it cannot be migrated to the Decimal lifecycle. Do not synthesize Mark candles, substitute Last for Mark, or infer historical Risk Limit values. Physical removal of the legacy engine remains a separate approval boundary.
