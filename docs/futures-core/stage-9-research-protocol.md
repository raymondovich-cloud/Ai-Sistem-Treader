# Stage 9 — Strategy Research Protocol

**Status:** proposed protocol; data-horizon decision confirmed, remaining research choices require explicit approval  
**Scope:** Bybit V5, BTCUSDT USDT linear perpetual, historical research and simulation only  
**Protocol version:** 0.1.0  
**Prepared:** 2026-12-05

## 1. Purpose and stage boundary

Stage 9 determines whether any simple, deterministic trading hypothesis has repeatable out-of-sample value after realistic costs and futures risk. It does not assume that a profitable strategy exists.

Stage 9 starts with protocol and data verification. No strategy implementation, parameter search, paper trading, testnet execution, or live execution is authorized by this document alone.

The agreed historical-data target is **12 months**, with extension to **24 months** only if Bybit provides a complete, internally consistent, aligned dataset. A shorter or incomplete period must be reported as a data limitation; it must not be silently treated as the agreed sample.

## 2. Research scope and fixed model boundary

- Exchange/API: Bybit V5 public market data.
- Category/contract: `linear`, BTCUSDT USDT perpetual.
- Position/margin model inherited from Stage 8.6: Isolated Margin, One-Way, one position at a time.
- Directions: LONG, SHORT, or NO_TRADE.
- Research intervals: paired 15m and 1h data. 15m is the candidate decision/execution interval; 1h may provide context only from fully closed candles.
- Price-series roles remain distinct:
  - Last Price OHLCV: signal inputs where explicitly specified and simulated execution/volume proxy.
  - Mark Price OHLC: margin, liquidation and Mark Price risk checks.
  - Funding Rate history: timestamped rate events, never interpolated into candles.
- No Cross Margin, Hedge Mode, other symbols, cross-exchange data substitution, private account reads, or order placement.

These are scope boundaries, not claims that the legacy float-based CLI is equivalent to the Decimal lifecycle runner. Research execution must use the unified lifecycle simulator or a separately tested replacement; it must not silently fall back to legacy `engine.py`.

## 3. Historical data target and range semantics

### 3.1 Target windows

- Primary target: 365 consecutive UTC days.
- Extension target: up to 730 consecutive UTC days.
- The end boundary must be the latest fully closed 15m candle boundary common to all required series at acquisition time.
- Use one explicit half-open UTC range `[start, end)` for every candle dataset and funding-event query.
- Both boundaries must align to the 15m grid; 1h alignment must also be exact.
- Record the actual UTC boundaries and retrieval timestamp. “12 months” or “24 months” in a report must be accompanied by exact start/end timestamps and observed coverage.

Planning row counts for exactly 365 days (not acceptance evidence): 35,040 15m candles and 8,760 1h candles per price series. For 730 days: 70,080 and 17,520 respectively. Funding-event counts must be measured from the returned event series; do not assume a constant 8-hour schedule.

### 3.2 Required datasets

For BTCUSDT / linear, acquire and preserve:

1. Last Price 15m OHLCV.
2. Mark Price 15m OHLC.
3. Last Price 1h OHLCV.
4. Mark Price 1h OHLC.
5. Historical Funding Rate events.
6. Timestamped instrument metadata and Risk Limit tiers used by the simulator.

Every dataset must preserve endpoint, API version, category, symbol, price type, interval/event semantics, requested range, retrieval time, code revision, row count, quality report, and SHA-256. Metadata snapshots must be stored as experiment inputs rather than treated as timeless constants.

### 3.3 Acquisition feasibility — not yet established

Bybit V5 Get Kline and Get Mark Price Kline document a maximum page size of 1,000 rows and reverse chronological response ordering. Get Funding Rate History documents a maximum of 200 events per response. The repository loader paginates these endpoints and splits capped funding windows, but endpoint page limits do **not** prove that the exchange retains or returns the full requested 12–24 month history.

The official Funding Rate History contract does not state a guaranteed historical-retention period. Therefore 12 months is a target to verify, not a promise. The first data task is an actual acquisition and coverage audit. Do not infer availability from current API documentation or from the already verified 90-day Mark Price-only bundle.

Official contracts checked 2026-12-05 (Bybit V5):
- `GET /v5/market/kline`: https://bybit-exchange.github.io/docs/v5/market/kline
- `GET /v5/market/mark-price-kline`: https://bybit-exchange.github.io/docs/v5/market/mark-kline
- `GET /v5/market/funding/history`: https://bybit-exchange.github.io/docs/v5/market/history-fund-rate

## 4. Data acceptance and audit rules

A dataset is eligible for research only when all applicable checks pass:

- Exact exchange/category/symbol/price type/interval identity.
- UTC timestamps, ascending order, exact interval alignment and declared `[start, end)` semantics.
- Every requested candle open exists exactly once; no gaps, conflicting duplicates, out-of-range rows, malformed rows, invalid OHLC, non-finite values, or negative Last Price volume.
- Last Price and Mark Price 15m timestamps match exactly.
- Both 1h series are independently complete and timestamp-aligned; every 1h OHLC bar must exactly equal aggregation of its four 15m source bars.
- Funding timestamps are unique, sorted, in range, and rates parse exactly as Decimal. Irregular settlement spacing or schedule changes are reported, not filled or normalized away.
- The funding series is checked for suspicious gaps against observed cadence, but no constant cadence is assumed from current instrument metadata alone.
- Dataset hashes match the manifest; bundle manifest hashes match the exact stored bytes.
- No interpolation, cross-exchange substitution, or synthetic Mark Price/volume is allowed.

Structural validity and hash integrity do not cryptographically authenticate the original exchange response. Reports must distinguish uploader/manifest provenance from independently verified source authenticity.

If a required dataset is incomplete, the research run is blocked or explicitly diagnostic-only; it is not decision-grade.

## 5. Signal timing and no-lookahead contract

Every evaluation returns exactly one deterministic outcome: `LONG`, `SHORT`, or `NO_TRADE`.

- Decisions use only information available after the decision candle has fully closed.
- A signal timestamp identifies the decision time and source candle close; it cannot be backdated to the candle open.
- Earliest entry is the next executable interval/event, consistent with the Stage 8.6 lifecycle contract.
- A 1h feature may be used only after its 1h candle is closed. No partial 1h candle may leak into a 15m decision.
- Rolling indicators, regime labels, normalization, thresholds, and feature selection must use past/training data only.
- Any fitted transformation is fit on the training fold and then frozen for validation/test.
- Signal generation is pure and deterministic for a fixed data snapshot, code revision, and parameter set.
- If required data is stale, missing, ambiguous, or invalid, output is `NO_TRADE`.

Each signal record must include strategy ID/version, decision timestamp, source candle timestamps, side, reason codes, feature snapshot or reproducible feature reference, invalidation/exit policy, and parameter/config hash.

## 6. Hypothesis register — candidates, not approved strategies

No candidate below is selected or endorsed yet. Before implementation, each hypothesis must be written in falsifiable form with:

- market mechanism being tested;
- exact feature and signal definitions;
- LONG/SHORT symmetry or explicit asymmetry rationale;
- entry timing and invalidation/exit rules;
- parameter search space, if any;
- expected regime dependence;
- conditions that would falsify the hypothesis;
- comparison against a no-trade baseline and a simple benchmark.

Candidate families for later review:
1. Trend continuation after a confirmed pullback.
2. Range reversion only when a range is objectively classified using past data.
3. Range breakout with volatility/volume confirmation.
4. A transparent trend/momentum baseline.

The existing EMA 20/50 + ATR stop + 2R implementation is a software baseline only. It is not a validated strategy and must not be assumed profitable.

## 7. Experiment design and leakage controls

- Preserve chronological order. Random train/test shuffling is prohibited.
- Split into training, validation, and one final untouched test period.
- Use walk-forward folds that simulate repeated historical deployment: fit/select on past data, evaluate only on the next unseen window, then roll forward.
- Exact split boundaries, fold count, minimum sample size, and statistical acceptance thresholds must be fixed in a reviewed experiment plan **before** strategy tuning. They are intentionally not invented in this protocol draft.
- The final test period is opened once for the frozen candidate set. If test results influence a strategy change, that period becomes development data and a new untouched test window is required.
- Record every experiment, including failed hypotheses and parameter variants, to expose multiple-testing and selection bias.
- No feature, parameter, or hypothesis may be selected by inspecting final-test outcomes.
- Include market-regime coverage and avoid claiming robustness if a regime is absent or underrepresented.

## 8. Cost, risk, and execution assumptions

The Stage 8.6 model boundary remains Isolated / One-Way BTCUSDT linear. Mark Price drives margin/liquidation; Last Price drives simulated fills. Funding is posted only from explicit historical events.

Before a decision-grade run, freeze and record:
- entry/exit fee rates and maker/taker classification;
- spread and adverse slippage assumptions, including sensitivity scenarios;
- funding event application and settlement-price convention;
- position sizing/risk budget, leverage and notional caps;
- tick size, quantity step, minimum quantity/notional, and Risk Limit snapshot;
- protective exit rules and conservative intrabar arbitration.

Do not reuse Stage 8.5 fixture assumptions (0.001 taker fee, zero spread/impact, funding Mark Price proxy) as production research defaults. They were regression-fixture assumptions. Account-specific fee tier is not established by public candle data. If a verified account fee tier is unavailable, the research must declare a conservative fee scenario and test a range; the selected rates require explicit review before results can be called decision-grade.

All financial values remain Decimal. No live orders or private account endpoints.

## 9. Evaluation metrics

Report per fold, aggregate out-of-sample, and by market regime:

- net expectancy per trade and per unit of risk;
- net return and profit factor;
- maximum drawdown and drawdown duration;
- average win/loss and payoff ratio;
- trade count, exposure time, turnover, and time in market;
- gross PnL separately from commissions, funding, spread and slippage;
- long/short breakdown;
- distribution of trade returns and tail losses;
- sensitivity to fees, slippage, funding and reasonable parameter perturbations;
- uncertainty intervals / resampling method, with assumptions documented.

Win rate is descriptive only and never a standalone acceptance criterion. Report the no-trade baseline and compare every candidate on the same eligible time windows and cost model.

No universal numeric pass threshold is set here. Acceptance criteria must be approved before tuning and must consider sample size, uncertainty, drawdown, cost robustness, regime coverage, and consistency across walk-forward folds—not just a positive aggregate return.

## 10. Stage 9 sub-gates

1. **9.0 Protocol and data audit:** protocol approved; 12-month target acquisition attempted; actual coverage, hashes, alignment, gaps, funding history and metadata snapshots audited. Extend toward 24 months only if the complete aligned set is available.
2. **9.1 Hypothesis specification:** candidate hypotheses and falsification rules approved before coding.
3. **9.2 Feature/signal implementation:** deterministic LONG/SHORT/NO_TRADE contract with unit tests and no-lookahead regression tests.
4. **9.3 Lifecycle evaluation:** use the Decimal unified simulator; verify costs, funding, fills, Mark Price risk and ledger invariants.
5. **9.4 Walk-forward/out-of-sample review:** frozen experiment plan, untouched final test, robustness and uncertainty analysis, documented acceptance/rejection.

Stage 9 closes only when the chosen research process and its tests are reproducible and the out-of-sample evidence is reviewed. A negative result is a valid research outcome; it does not justify tuning against the final test.

## 11. Current data evidence and limitations

As of 2026-12-05, the user-supplied Bybit V5 BTCUSDT 365-day historical
bundle was audited over the half-open UTC range
`[2025-12-05T20:00:00Z, 2026-12-05T20:00:00Z)`:

- Last Price 15m: 35,040 rows; Last Price 1h: 8,760 rows.
- Mark Price 15m: 35,040 rows; Mark Price 1h: 8,760 rows.
- Funding Rate: 1,095 events.
- All five CSV SHA-256 values match their per-dataset manifests.
- The four candle series are strictly ascending, complete on their expected
  grids, and duplicate-free. Last/Mark timestamps align at both intervals.
- Last and Mark 1h OHLC match aggregation of four 15m bars; Last Price volume
  also matches aggregation, using Decimal comparisons.
- Funding timestamps are strictly ascending and every observed adjacent
  interval is eight hours in this sample.
- The original bundle has been augmented with current Instrument Info and
  Risk Limit JSON snapshots; the top-level bundle manifest references their
  hashes and timestamps. See the metadata snapshot evidence recorded in
  `audit-findings.md` and the snapshot manifest under
  `docs/futures-core/bybit-snapshots/2026-12-05/`.

The metadata snapshots are point-in-time captures at
`2026-12-05T20:47:23.959Z` (Instrument Info) and
`2026-12-05T20:47:44.672Z` (Risk Limit). They do not prove historical
instrument filters, funding interval, or Risk Limit tier changes over the
365-day sample. The observed 8-hour Funding spacing is a property of the
retrieved event series, not proof that the instrument's funding interval was
unchanged throughout the year.

The 24-month dataset has not been established. Stage 9.0 remains open while
the 24-month extension is attempted and audited; do not begin strategy
experiments before the data gate and research protocol approvals are complete.

The previous GitHub-hosted Bybit request returned HTTP 403 from its runner
environment; a later user-mediated/browser share workflow succeeded for the
90-day Mark-only bundle and the subsequent 365-day bundle. Do not infer the
cause or bypass regional restrictions.

## 12. Safety boundary

Stage 9 is offline historical research. Public market-data downloads only. No private API credentials, private account reads, order placement, testnet, paper trading, or live trading are introduced by this stage protocol. Paper trading remains a later, separately gated stage after Stage 9 review and explicit user decision.
