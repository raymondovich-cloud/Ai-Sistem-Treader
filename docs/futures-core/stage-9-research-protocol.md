# Stage 9 — Strategy Research Protocol

**Status:** Stage 9.0–9.2 complete; Stage 9.3 controls closed; shared risk-sizing extraction passed a full 1,000-path semantic rerun (#52); Stage 9.4 H1 implementation and corrected half-open Validation complete — H1 REJECTED ON VALIDATION; all six walk-forward folds negative; final Test remains unopened.  
**Scope:** Bybit V5, BTCUSDT USDT linear perpetual, historical research and simulation only  
**Protocol version:** 0.2.0
**Experiment-plan freeze:** approved by user on 2026-12-06  
**Prepared:** 2026-12-05

## 1. Purpose and stage boundary

Stage 9 determines whether any simple, deterministic trading hypothesis has repeatable out-of-sample value after realistic costs and futures risk. It does not assume that a profitable strategy exists.

Stage 9.0 is closed on the verified 730-day bundle. Stage 9.1 is complete: the user approved H1, deterministic LONG/SHORT/NO_TRADE rules, stop/target logic, and numeric acceptance/rejection thresholds. Stage 9.2 is complete: the exact dataset artifact and its complete hash inventory are frozen in [the reference dataset record](../../research-results/reference-datasets/BTCUSDT_BYBIT_730D_2024-12-06_2026-12-06.v1.json). Stage 9.3 baseline assumptions and all three controls are complete and independently verified in [stage-9.3-baseline-spec.md](stage-9.3-baseline-spec.md). The remaining experiment-plan inputs were approved and frozen by the user on 2026-12-06: chronological train/validation/test boundaries, six expanding-window walk-forward folds, and a seven-calendar-day moving-block bootstrap. Stage 9.4 implementation and no-lookahead tests are complete. Stage 9.5–9.6 full Validation and six pre-registered walk-forward folds have been executed reproducibly. H1 v1 is REJECTED_ON_VALIDATION: net expectancy is negative and 0/6 folds are positive. The final Test remains unopened; the Stage 9.3 semantic rerun after shared sizing extraction is separately pending. Parameter optimization, paper trading, testnet execution, and live execution remain excluded unless separately authorized.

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

- Verified research dataset: 730 consecutive UTC days, `[2024-12-06T00:00:00Z, 2026-12-06T00:00:00Z)`.
- The exact artifact, archive SHA-256, Git blob identity, top-level manifest, payload hashes, and audit evidence are frozen in [the Stage 9.2 reference record](../../research-results/reference-datasets/BTCUSDT_BYBIT_730D_2024-12-06_2026-12-06.v1.json). This is the only approved reference dataset for the current experiment version.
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

### 3.3 Historical coverage result — audited

Bybit V5 Get Kline and Get Mark Price Kline document a maximum page size of 1,000 rows; Get Funding Rate History documents a maximum of 200 events per response. These limits do not guarantee retention, but the supplied 730-day bundle has now passed the repository's structural and semantic quality audit. Hash agreement proves internal byte consistency, not authenticity of the original exchange responses.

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

H1 (trend continuation after pullback) is the approved primary research hypothesis, specified in [stage-9.1-hypothesis-spec.md](stage-9.1-hypothesis-spec.md). Any additional hypothesis remains unapproved and must be registered before testing. Each candidate must be written in falsifiable form with:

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

A concrete H2 breakout candidate has been prepared for review in [the H2 v1 proposal](stage-9.1-h2-hypothesis-proposal.md). Its status is PROPOSED_NOT_APPROVED: it is not yet a registered experiment and must not be implemented or evaluated until the user approves the complete specification, including multiplicity treatment.

The existing EMA 20/50 + ATR stop + 2R implementation is a software baseline only. It is not H1, is not a validated strategy, and must not be assumed profitable.

## 7. Experiment design and leakage controls

- Preserve chronological order. Random train/test shuffling is prohibited.
- Use the frozen half-open UTC partitions of the 730-day reference interval `[2024-12-06T00:00:00Z, 2026-12-06T00:00:00Z)`: Train `[2024-12-06T00:00:00Z, 2025-12-06T00:00:00Z)` (365 days); Validation `[2025-12-06T00:00:00Z, 2026-06-06T00:00:00Z)` (182 days); Test `[2026-06-06T00:00:00Z, 2026-12-06T00:00:00Z)` (183 days).
- Boundaries are half-open and aligned to the 15m UTC grid. No candle belongs to more than one partition. The exact reference dataset end remains exclusive.
- H1 is a fully specified, non-optimized hypothesis. Train is historical context and may be used for indicator warm-up and descriptive diagnostics only; it is not permission to fit or select H1 parameters. Validation is used for chronological out-of-sample stability assessment. No H1 rule, EMA length, signal condition, stop, target, risk parameter, or cost assumption may be selected by looking at validation outcomes.
- Validation uses six consecutive monthly OOS folds, each with expanding historical context and a one-month evaluation window: WF-1 `[2025-12-06, 2026-01-06)`, WF-2 `[2026-01-06, 2026-02-06)`, WF-3 `[2026-02-06, 2026-03-06)`, WF-4 `[2026-03-06, 2026-04-06)`, WF-5 `[2026-04-06, 2026-05-06)`, WF-6 `[2026-05-06, 2026-06-06)` (all timestamps UTC). For each fold, only data strictly earlier than its evaluation start may initialize indicators or any permitted state; evaluation metrics include only trades attributed to that fold. H1 has no fitted parameters, so “expanding training window” means expanding causal history, not refitting or tuning.
- Walk-forward consistency is at least 70% positive folds; with six folds this means at least five of six. A fold with no completed trades has undefined expectancy and does not count as positive.
- The final Test period remains closed until H1 implementation, code/config hashes, and all validation decisions are frozen. It is opened once for the frozen candidate. If any test result influences a strategy or protocol change, the test period is consumed and cannot be reused as untouched evidence; a new untouched dataset/window is required.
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
- uncertainty intervals using the pre-registered seven-calendar-day Moving Block Bootstrap described below.

Win rate is descriptive only and never a standalone acceptance criterion. Report the no-trade baseline and compare every candidate on the same eligible time windows and cost model.

No universal numeric pass threshold is set here. Acceptance criteria must be approved before tuning and must consider sample size, uncertainty, drawdown, cost robustness, regime coverage, and consistency across walk-forward folds—not just a positive aggregate return.

### 9.1 Pre-registered uncertainty procedure — frozen 2026-12-06

The final-test net-expectancy interval uses a Moving Block Bootstrap over the
daily test-period series:

- Block length: **7 consecutive UTC calendar days**.
- Input series: one record for every calendar day in the final Test window,
  including zero-trade days, with that day's aggregate realized net PnL and
  completed-trade count. Net PnL includes the frozen fees, spread, impact and
  explicit funding model.
- Sampling unit: contiguous, non-circular seven-day blocks drawn from the
  observed Test daily series with replacement. Concatenate sampled blocks
  until the original Test-window day count is reached; truncate only the final
  sampled block to that exact length.
- Replications: **10,000**; deterministic seed **20261206**. The bootstrap
  algorithm/version and implementation revision must be recorded with every
  result.
- Each replication's net expectancy is total sampled net PnL divided by total
  sampled completed trades. A replication with zero completed trades has
  undefined expectancy; it must be counted and reported as invalid, never
  assigned a synthetic value.
- Report the percentile 95% interval using the 2.5th and 97.5th percentiles,
  plus valid/invalid replication counts. The H1 acceptance gate remains that
  the lower confidence bound is strictly above zero.
- This is a pre-registered uncertainty estimate, not a guarantee of
  independence or stationarity. The seven-day block length is fixed and may
  not be changed after inspecting results.

The same seven-day block length and resampling implementation must be used for
the final-test expectancy interval in the H1 acceptance report. Walk-forward
fold expectancy is reported separately; fold results are not pooled into the
final-test bootstrap.

### 9.2 Multiplicity adjustment for the registered H1/H2 family — frozen 2026-12-06

The current candidate family is fixed as H1 v1.0.0 and H2 v1.0.0, including
H1 even though it failed Validation and its final Test was never opened. The
family-wise error rate is 0.05 and the pre-registered adjustment is Bonferroni
across two hypotheses. For H2 final-Test expectancy, retain the seven-day
Moving Block Bootstrap, 10,000 replications and seed `20261206`, but report a
two-sided 97.5% interval using the 1.25th and 98.75th percentiles. H2 passes
the uncertainty gate only when the adjusted lower bound is strictly above
zero. This is the per-hypothesis two-sided alpha 0.025 required to keep the
Bonferroni family-wise error rate at or below 0.05 for two candidates.

This adjustment applies to H2's future final-Test inference only. It does not
rewrite, recompute, or relabel H1's Validation report or any historical H1
calculation. No final Test has been opened. Any additional hypothesis proposed
for this same untouched Test family must be included in the family and the
multiplicity procedure recalculated and frozen before any Test access; no
candidate may be added after observing Test outcomes.

## 10. Stage 9 sub-gates

1. **9.0 Historical data audit — COMPLETE:** the 730-day bundle passed coverage, ordering, duplicate, OHLC/volume, Last/Mark alignment, exact Decimal 15m→1h aggregation, and manifest SHA-256 checks, with limitations recorded below.
2. **9.1 Hypothesis specification — COMPLETE:** user-approved H1 rules and numeric acceptance/rejection thresholds are recorded in [stage-9.1-hypothesis-spec.md](stage-9.1-hypothesis-spec.md).
3. **9.2 Reference dataset freeze — COMPLETE:** reference `BYBIT_BTCUSDT_LINEAR_730D_2024-12-06_2026-12-06_V1` is frozen in [the machine-readable record](../../research-results/reference-datasets/BTCUSDT_BYBIT_730D_2024-12-06_2026-12-06.v1.json). The record pins the archive SHA-256 and Git blob identity, exact `[start,end)` UTC range, bundle manifest SHA-256, five CSV hashes, five dataset-manifest hashes, two snapshot hashes, and audit-report identity.
4. **9.3 Baselines — COMPLETE:** NO_TRADE, descriptive Buy & Hold and 1,000 Random Entry paths completed on the frozen reference. Run #42 passed with 1,000/1,000 paths and zero failures. Original and repeat path artifacts match under a versioned semantic SHA-256 that excludes only the per-path code-revision provenance field; all trading, event and financial fields remain covered. Details and artifact hashes are in [the Stage 9.3 specification](stage-9.3-baseline-spec.md) and [audit findings](audit-findings.md).
5. **9.4 Backtest — IMPLEMENTED AND EXECUTED:** H1 signals, shared Decimal risk sizing and Validation-only unified lifecycle are implemented. Funding events are filtered to `timestamp_ms < evaluation_end_ms`, enforcing half-open evaluation windows. Corrected Validation v2: 559 completed trades, net return −73.13%, net expectancy −13.0824 USDT/trade, net profit factor 0.4205, maximum drawdown 74.0628%.
6. **9.5–9.6 Validation and walk-forward — EXECUTED; H1 REJECTED:** all six pre-registered monthly folds had negative expectancy (0/6 positive versus the required 5/6). The full Validation and six folds were repeated byte-for-byte. The final 183-day Test remains unopened and untouched.
7. **9.7 Cost sensitivity — NOT RUN FOR H1:** corrected base-cost Validation failed the pre-registered expectancy and walk-forward gates. No stress assumptions were changed.
8. **9.8–9.9 Statistical evaluation — PARTIAL:** corrected Validation expectancy, drawdown, trade count and profit factor are recorded. The approved bootstrap applies to the final Test and was not run; final-Test uncertainty and acceptance remain unavailable.
9. **9.10 Hypothesis catalogue — H1 REJECTED; H2 REGISTERED:** H1 v1 is recorded in `research-results/hypotheses/H1-v1.json` as `REJECTED_ON_VALIDATION`; H2 v1 is recorded in `research-results/hypotheses/H2-v1.json` as `REGISTERED_NOT_IMPLEMENTED`. The H2 specification is approved, but no H2 implementation or evaluation has run. The two-hypothesis Bonferroni family and adjusted bootstrap bounds are frozen above. Stage 9 remains open; no hypothesis has passed the full protocol.

Stage 9 closes only when the chosen research process and its tests are reproducible and the out-of-sample evidence is reviewed. A negative result is a valid research outcome; it does not justify tuning against the final test.

## 11. Current data evidence and limitations

The Stage 9.2 reference dataset is frozen as `BYBIT_BTCUSDT_LINEAR_730D_2024-12-06_2026-12-06_V1`. Its exact artifact and hashes are maintained in the linked reference record above; do not reconstruct this reference from a newer download or substitute another archive.

As of 2026-12-06, the user-supplied Bybit V5 BTCUSDT 730-day bundle was audited over `[2024-12-06T00:00:00Z, 2026-12-06T00:00:00Z)`:

- Last Price 15m: 70,080 rows; Last Price 1h: 17,520 rows.
- Mark Price 15m: 70,080 rows; Mark Price 1h: 17,520 rows.
- Funding Rate: 2,190 events.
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

The Instrument Metadata and Risk Limit snapshots were retrieved on
`2026-12-06` and are current snapshots, not historical parameter records.
They do not prove historical instrument filters, funding interval, or Risk
Limit tier changes over the two-year sample. The 2,189 observed 8-hour
Funding intervals describe the supplied event series, not proof of the
exchange's historical funding-interval configuration.

The 730-day data-quality gate is closed. Remaining limits are explicit:
source authenticity is not cryptographically established by manifest hashes;
historical Funding interval and Risk Limit changes are unknown; current
metadata must not be projected backward. These limits must be reflected in
any experiment assumptions and sensitivity analysis.

The previous GitHub-hosted Bybit request returned HTTP 403 from its runner
environment. The later user-mediated/browser share workflow supplied the
730-day paired bundle that passed the Stage 9.0 audit. Do not infer the cause
of the earlier 403 or bypass regional restrictions.

## 12. Safety boundary

Stage 9 is offline historical research. Public market-data downloads only. No private API credentials, private account reads, order placement, testnet, paper trading, or live trading are introduced by this stage protocol. Paper trading remains a later, separately gated stage after Stage 9 review and explicit user decision.


Stage 9.3 assumptions were approved by the user on 2026-12-06. The specification fixes initial capital, per-trade risk budget, leverage cap, fee/spread/impact scenarios, funding settlement-price convention, random path count/seed, control definitions, output fields, and acceptance checks. See [Stage 9.3 baseline specification](stage-9.3-baseline-spec.md). The approved assumptions do not eliminate limitations in historical Risk Limit, funding-interval, account-specific fee, or order-book spread/impact evidence.


### Stage 9.3 closure record (2026-12-06)

Stage 9.3 passed its implementation, test, full-run and reproducibility
criteria. Run #42 (`47653799523`) completed all three controls; Random Entry
completed 1,000/1,000 paths with zero failures. The full report is committed
in `research-results/baselines/stage-9.3-control-baselines.v2.json`.
Detailed path artifact ID `15990147388` is retained until 2027-03-06.
The semantic checksum over every ordered path record, excluding only
`code_revision`, is
`ee0f5d83455183238fbc803b6cf33e5bdf57522ab8ee50550a3436f1ab08bc73`.
The raw gzip SHA-256 is
`902d6ccb4b5781769ff91517884c82e27d92d5c3f705a2ab6970b508c9e92edd`.
Both Python CI workflows passed 632 tests and Pages build succeeded.

The experiment plan is frozen in Protocol 0.2.0 (user-approved 2026-12-06):
Train `[2024-12-06T00:00:00Z, 2025-12-06T00:00:00Z)` (365 days), Validation
`[2025-12-06T00:00:00Z, 2026-06-06T00:00:00Z)` (182 days), Test
`[2026-06-06T00:00:00Z, 2026-12-06T00:00:00Z)` (183 days); six consecutive
monthly expanding-history validation folds; seven-calendar-day Moving Block
Bootstrap with 10,000 replications, seed `20261206`, percentile 95% interval.
Train is causal indicator history only; H1 has no fitted parameters. The final
Test remains unopened. H1 implementation and corrected half-open Validation are complete; H1 v1 is rejected on Validation because net expectancy is negative and 0/6 walk-forward folds are positive. See the corrected v2 result below.


### Historical H1 Validation v1 report — superseded by boundary audit

The initial v1 Validation and six pre-registered monthly walk-forward folds were executed on the frozen Stage 9.2 archive, but v1 included the Funding event at the exclusive Validation/Test boundary. The metrics in this historical section are not decision-grade. The superseded report is `research-results/validation/stage-9.4-h1-validation-v1.json`; its Actions artifact is ID `15993308108` (expires 2027-03-06). Calculation source revision: `9a213d13d8705fd5a36453d8be85e111bcb0bf48`; H1 configuration SHA-256: `3437282a4f7e56fd896726202bdf8f6b0197864ebad63a3556d19fd95bd05c34`; archive SHA-256 remains `8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf`.

Validation `[2025-12-06T00:00:00Z, 2026-06-06T00:00:00Z)` completed 559 trades. Final equity was 2,686.9821 USDT from 10,000 USDT; net return −73.1302%; net expectancy −13.0823 USDT/trade; net profit factor 0.4205; maximum drawdown 74.0628%. Fees were 5,294.9592 USDT, spread 962.7199 USDT, fixed impact 962.7199 USDT, and funding cashflow −2.1606 USDT. No liquidations occurred.

Walk-forward expectancy was negative in every fold: WF-1 −28.1372, WF-2 −14.8754, WF-3 −24.4947, WF-4 −16.8221, WF-5 −27.9205, WF-6 −14.4374 USDT/trade. Positive folds: 0/6; pre-registered requirement: at least 5/6. The deterministic full run was repeated byte-for-byte successfully (Stage 9.4 workflow run #5, ID `47662822961`). Python tests and Python unit tests each passed 650 tests on commit `2c590d94a6a5c56b7ca4e1ec7472343ce928e529`; Pages deployment succeeded on the report commit.

Do not use the v1 metrics to classify H1. The catalogue is now `REJECTED_ON_VALIDATION` based on corrected half-open Validation v2; v1 metrics remain superseded and must not be used. The final Test `[2026-06-06, 2026-12-06)` was not opened. No parameter tuning, cost-stress sweep, or final-Test bootstrap was performed. The final Test remains available only for a separately pre-registered hypothesis that survives Validation; any new hypothesis must be counted in the multiple-testing record. Historical Risk Limit and funding-interval limitations remain unchanged.


### Validation v1 superseded — exclusive Funding boundary correction (2026-12-06)

Audit of the initial H1 Validation v1 report found that the lifecycle runner passed the entire frozen Funding event series into each subrange. The unified lifecycle correctly includes funding at its final close timestamp; consequently, Validation v1 charged the Funding event at `2026-06-06T00:00:00Z`, exactly the exclusive Validation/Test boundary. The last synthetic terminal trade records that event ID. This is Test-boundary information and must not enter the Validation calculation.

The v1 report `research-results/validation/stage-9.4-h1-validation-v1.json` is retained for audit only and is **superseded, not decision-grade**. The correction filters Funding events to timestamps strictly earlier than the evaluation end. Events at the fold or Validation exclusive end are therefore excluded; events at the evaluation start remain eligible and are processed before any entry at that boundary. The execution policy identifier was versioned to reflect this half-open end rule, and a regression test asserts that a Funding event exactly at evaluation_end_ms is not passed to the lifecycle.

Corrected report path: `research-results/validation/stage-9.4-h1-validation-v2.json`. Its complete Validation and six folds must be repeated byte-for-byte before H1 disposition is finalized. The final Test remains unopened.


### Corrected Stage 9.4–9.6 Validation v2 — H1 rejected (2026-12-06)

The canonical H1 Validation result is `research-results/validation/stage-9.4-h1-validation-v2.json`. The first v1 report is retained but superseded because it included the Funding event at the exclusive Validation/Test boundary. Corrected v2 filters Funding events strictly to timestamps earlier than each evaluation end. The final Test remains unopened.

- Calculation source revision: `ec4bfa81a04f5b2649444793ddb70946650977f5`.
- H1 config SHA-256: `ea6031a0116b4c355eeb7684f4723ade562e3986432c8e3c377e081db83d861a`.
- Frozen archive SHA-256: `8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf`.
- Validation: 559 completed trades; final equity 2,686.9229 USDT; net return −73.1308%; net expectancy −13.0824 USDT/trade; net profit factor 0.4205; max drawdown 74.0628%.
- Fees: 5,294.9592 USDT; spread: 962.7199 USDT; impact: 962.7199 USDT; funding cashflow: −2.2199 USDT; liquidations: 0.
- Walk-forward expectancy: WF-1 −28.1388; WF-2 −14.8754; WF-3 −24.4947; WF-4 −16.8221; WF-5 −27.9205; WF-6 −14.4396 USDT/trade. Positive folds: 0/6; required: 5/6.
- Workflow run #8: `47663720585`; complete Validation and six folds repeated byte-for-byte. Artifact ID `15994080297`, expires 2027-03-06.
- Candidate disposition: `REJECTED_ON_VALIDATION`; rejection reasons are negative full-validation net expectancy and failure of the 5/6 positive-fold requirement.

No H1 parameters were tuned. No cost-stress sweep or final-Test bootstrap was run. A new hypothesis requires separate pre-registration and multiple-testing accounting. Stage 9 as a whole remains open.
