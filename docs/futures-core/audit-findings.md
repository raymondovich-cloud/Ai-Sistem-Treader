# Futures Core — Engineering Audit Findings

**Repository:** raymondovich-cloud/Ai-Sistem-Treader  
**Scope reviewed:** Bybit USDT-M linear BTCUSDT research/backtest core  
**Initial audit base:** `main` at `7e180189f5a08eb13f587c8eedb0b160783ee17d` (historical review baseline; current status is maintained in the summary below).  
**Status:** Stage 8.6 and Stage 9.0–9.3 remain complete. Stage 9.4–9.6 corrected H1 Validation/walk-forward are complete; H1 v1 is REJECTED_ON_VALIDATION (0/6 positive folds). H2 v1 is separately approved and registered; its Decimal Donchian/volume signal module and Validation-only unified-lifecycle runner are implemented, and synthetic CI tests pass (693 tests in each Python workflow on verification commit `221222fbd8ebef82c6688b71d3b9bd31f971e173`). No historical H2 dataset backtest or Validation has been executed. The final Test remains unopened. Protocol 0.2.0 freezes 365/182/183-day Train/Validation/Test, six monthly expanding-history folds, seven-day Moving Block Bootstrap and the H1/H2 Bonferroni family. Offline research/simulation only; no private order placement or live trading.

**Current-status precedence:** this top-level status and the H2 implementation note below supersede older dated checkpoint sections. Those sections are retained as audit history, not current status.

## Current implementation state

### Market data evidence

- Public Bybit V5 loaders exist for Last Price OHLCV, Mark Price OHLC and Funding Rate events.
- The Stage 8.5 paired Last/Mark/Funding regression fixture covers 61 continuous 15m candles and two funding events extracted from the user-provided seven-day bundle.
- A separate user-provided 90-day Mark Price-only bundle (15m and 1h) passed coverage, structure, hash and cross-timeframe aggregation checks. It is not a paired 90-day Last/Mark/Funding dataset.
- A paired 730-day Bybit bundle was uploaded and semantically audited on 2026-12-06. Last/Mark 15m contain 70,080 candles each; Last/Mark 1h contain 17,520 candles each; Funding contains 2,190 events. All five datasets pass coverage, ordering, duplicate, OHLC/volume, Last/Mark alignment, exact Decimal 15m→1h aggregation, and manifest-hash checks. The report is `research-results/reports/BTCUSDT_historical_bundle 2.report.json`.
- GitHub-hosted Bybit access previously returned HTTP 403 in one runner environment. This is an environment-specific observation; the cause is not established and no regional restriction is to be bypassed.
- The original Stage 9 target was 12 months, with a conditional extension to 24 months. The 730-day extension is now complete and passed the semantic quality audit below. API page limits do not establish historical retention.

### Simulation and accounting baseline

- `src/backtesting/lifecycle_simulation.py` provides `run_unified_lifecycle_simulation(...)`, the unified Decimal lifecycle runner integrated into `main`.
- `src/backtesting/h2_strategy.py` and `h2_backtest.py` implement the fixed H2 signal and Validation-only runner. The runner uses Last Price 15m signals, Mark Price risk checks, shared Decimal risk sizing, explicit Funding and the same unified lifecycle. H2 has only been verified on deterministic synthetic tests; historical evaluation remains unrun.
- It composes next-candle entry, partial fills, Mark Price risk/liquidation checks, SL/TP arbitration and partial exits, isolated liquidation IOC reduction / Bankruptcy Price takeover, explicit funding events, and ledger replay/invariants.
- Optional validated 1m data refines event ordering only; fill prices, volume participation and `max_candles` remain on the parent interval.
- Stage 8.5 real-history LONG/SHORT scenarios run through the unified runner. Their fixture assumptions remain regression-only: fixed instrument/risk-tier fixtures, 0.001 taker fee, zero spread/impact, funding Mark Price proxy, and OHLC path ambiguity.
- The legacy float-based `src/backtesting/engine.py` remains and is not the Stage 8.6 Decimal lifecycle runner.
- No Cross Margin, Hedge Mode, private account reconciliation, testnet order execution, or live order execution is included.



### Engine consolidation — approved and in progress (2026-12-06)

The user approved the execution contract in
`docs/futures-core/engine-consolidation-step-0.md`. The shared strategy
contract is in place, and the legacy EMA/ATR signal generation has been
extracted into `src/backtesting/ema_atr_strategy.py` using Decimal arithmetic.
Its parity test compares crossover timestamps/directions and ATR stop
distances against a frozen copy of the pre-extraction legacy calculations.

The execution contract now carries an optional positive Decimal
`stop_distance` from `StrategyDecision` to `EntryIntent`. The unified
lifecycle derives a Last Price Stop Loss from the actual ledger average entry
fill, rounding outward to tickSize (LONG down, SHORT up). Dynamic R-multiple
targets use that rounded stop distance. H1/H2 do not supply this field and
retain their existing signal-candle-extreme stops. The risk-sizing module also
has an ATR-distance sizing helper anchored to an adverse estimated entry; it
is a pre-trade estimate, while the lifecycle recalculates the protective stop
from actual fills. Regression coverage includes a partial-entry VWAP change
and outward tick rounding.

An empty `ProtectiveExitConfig` is allowed only with explicit
`allow_empty=True` for lifecycle-generated levels. Standalone protective
simulation continues to require a real configured exit.

The legacy path remains un-consolidated and must not be mistaken for the
canonical lifecycle:

- `src/backtesting/engine.py` still performs strategy, sizing, execution and
  accounting in binary floating point. It has no paired Mark Price risk input
  and is not suitable as a second Stage 9 execution model.
- `src/backtesting/cli.py` is now an explicit fail-closed stub; it no
  longer imports or invokes the legacy engine.
- `src/backtesting/bundle_cli.py` fails closed from both `run_bundle` and
  `main`; it no longer imports `BacktestConfig` or `run_backtest`. The
  six-dataset Actions workflow is disabled with an explicit error. The old
  bundle itself remains Last-only BTC/ETH/SOL OHLCV with a minute Mark proxy
  for Funding, not paired Last/Mark OHLC + explicit Funding + metadata.
- `src/backtesting/engine.py` remains float-based and is retained as a
  compatibility reference for tests only. It is not a supported Stage 9
  execution/accounting path.

GitHub Actions on `f0241de77d670d5ed2ad35eaf5377e499cf57d41` passed 690
tests in both Python workflows (runs `47672821315` and `47672821368`).
The first H1 Validation regression run after the signal-extraction/sizing
changes passed (run `47672725501`) and changed only the report's
`code_revision`; it ran before the final dynamic-stop lifecycle change and
was repeated after that change was frozen (run `47673109858`); it passed and the report changed only its `code_revision` provenance field. H1 metrics and disposition remained identical. Synthetic parity coverage now includes (1) extracted Decimal EMA/ATR signal timestamps/directions versus actual legacy trade entries with the legacy flat-only gate, and (2) a controlled one-trade comparison of legacy versus Decimal lifecycle entry/exit events and ledger accounting with identical quantity and zero costs. These are deterministic synthetic compatibility checks, not a historical same-data event/ledger comparison or a profitability evaluation. Python tests and unit tests passed 693 each on verification commit `221222fbd8ebef82c6688b71d3b9bd31f971e173` (runs `47675054118`, `47675054174`). No H2 historical evaluation has run.

These CLI/workflow paths must be disabled or migrated only after their input
contracts are corrected. Do not feed Last-only data into the lifecycle or
synthesize Mark candles. The legacy engine remains present until callers and
regression coverage are safely migrated; physical deletion remains separately
gated.

### Stage 8.6 verification

- Stage 8.6 merged through PR #3, merge commit `10ddbcff685a972d64f4e323af9b94807d37678d`.
- Both Python workflows passed with 548 tests each on the PR implementation history.
- Post-merge `build`, `test`, `unit-tests`, GitHub Pages `deploy`, and build-status report succeeded on the Stage 8.6 merge commit.
- Documentation was updated through PR #4 and the README current-stage correction through PR #5. Current `main` includes the later README fix at `e4e1a26a9098f3f0b2819097d0aac9630718324d`.

## Current Stage 9 gate

### Stage 9.3 — first full Random Entry run: INCOMPLETE

The first full 1,000-path × 1,000-candidate evaluation ran against the frozen
730-day reference dataset under the previous policy that rejected any
funding/fill/exit timestamp collision. Report:
`research-results/baselines/stage-9.3-control-baselines.v2.json`.

- Dataset archive SHA-256:
  `8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf`.
- Candidate universe: 70,079 eligible 15m signal timestamps.
- Sample: 1,000 unique timestamps per path, partial Fisher-Yates without
  replacement, sorted chronologically.
- Completed paths: 0/1,000; failed paths: 1,000/1,000.
- Failure classes: 553 funding/protective-exit candle ambiguities and 447
  fill/funding same-timestamp ambiguities.
- Random Entry aggregate metrics are null. Partial path metrics before each
  failure are diagnostics only and must not be interpreted as control
  performance.

The run correctly failed closed under the policy active at that time. The
user subsequently approved a deterministic boundary convention, implemented
in lifecycle_simulation.py and ledger.py: funding on an exact 15m boundary
is posted after the preceding candle's modeled intrabar events and before
fills or liquidation settlement at that timestamp; funding strictly inside a
candle remains invalid. A full rerun using the new convention is in progress.
Stage 9.3 remains open and H1 remains blocked until that rerun completes.


### Stage 9.3 — approved funding-boundary policy and rerun

The user approved this event-ordering convention on 2026-12-06. It is an
explicit research assumption, not a claim that Bybit's internal historical
matching/ledger sequence has been independently observed:

- Funding timestamps must align exactly to the 15m candle grid. An event
  strictly inside a candle is rejected.
- At boundary T, modeled events in the preceding candle (including protective
  exits and liquidation handling) are processed first. Funding then applies to
  the remaining position at T.
- Funding is replayed after the preceding candle's Mark Price close observation,
  but before the next candle's Mark Price open observation, any fill, or
  liquidation settlement carrying the same timestamp. A same-timestamp entry
  opened after funding is not included in that settlement. A flat account
  records zero funding cashflow.
- Funding at the first supplied candle open is included and posted before the
  first entry fill. Later boundaries are posted at the end of the preceding
  candle. The synthetic end-of-data close remains after any funding at the
  exclusive data boundary.
- The settlement price remains the exact Mark Price 15m Open at the funding
  event timestamp from the frozen dataset.

Implementation:
- ValidatedFundingSeries.window() now includes the first-open boundary.
- run_unified_lifecycle_simulation() validates 15m boundary alignment,
  posts first-open funding before the next candle's Mark Price open and fills,
  and posts later funding after the preceding candle's protective/liquidation
  events and Mark Price close. A regression test asserts the exact event order
  and verifies that the funding snapshot uses the settlement Mark Price before
  the next candle's open observation replaces the ledger Mark Price.
- replay_ledger() permits same-timestamp funding only when funding precedes
  all fills and liquidation settlement; reversed order fails closed.
- Random Entry no longer rejects candidates merely because the next candle
  opens at a funding boundary; the lifecycle/ledger applies the approved
  funding-first rule.
- Added regression coverage for funding at first open, after TP, after
  liquidation, while a carried protective exit remains open, at flat entry
  expiry, funding-first fill ordering, reversed ordering, and inside-candle
  rejection.

GitHub Actions on commit
4c4f92b319501d0d4c8c2a2791f7123bdc9a0d55:
- Python tests: 624 passed.
- Python unit tests: 624 passed.

The first rerun on code revision
684c6564b99ff67af34539ce63b07088353cbb05 was cancelled before completion
when review found that the preceding candle's Mark Price close observation
was appended after its boundary funding event. The lifecycle was corrected so
the order is now: preceding-candle intrabar events → preceding Mark Price
close → boundary funding → next-candle Mark Price open/fills. A regression test
asserts that the funding snapshot uses the exact settlement Mark Price.
The current full 1,000 × 1,000 rerun is running on code revision
79ed3b464b4d1b8bc0203cd2635ff4aa6ab949d0 (GitHub Actions run 47627186877).
It must complete all paths before Random Entry aggregate metrics can be
accepted. Stage 9.3 remains open; H1 implementation and performance
backtesting remain blocked.


### Stage 9.3 checkpoint — frozen NO_TRADE and Buy & Hold results

The committed runner and workflow validate the frozen archive SHA-256 and
rerun the complete Stage 9.0 semantic audit before computing controls. The
result is committed at
`research-results/baselines/stage-9.3-control-baselines.v1.json`.

- Dataset: `BYBIT_BTCUSDT_LINEAR_730D_2024-12-06_2026-12-06_V1`.
- Last Price 15m: 70,080 rows; CSV SHA-256
  `906b318a2eb2bcb14cff0d42f86f651329bfa3e9a29d0f41936ba88ac68ae7e5`.
- NO_TRADE: initial/final equity 10,000 USDT; zero PnL, costs and drawdown.
- Buy & Hold: gross PnL −5,560.1431 USDT; gross return −55.6014%;
  itemized taker fees 7.9419 USDT, spread 1.4440 USDT and impact
  1.4440 USDT; net PnL −5,570.9730 USDT; net return −55.7097%;
  maximum drawdown 67.2563%; final equity 4,429.0270 USDT.
- Buy & Hold is unleveraged spot-like exposure, descriptive only. It does not
  include perpetual funding, margin or liquidation and is not directly
  comparable to a leveraged perpetual control.

GitHub Actions:
- Stage 9.3 baseline workflow: success; archive audit and report generation
  completed, report committed.
- Python tests and Python unit tests on test-fix commit
  `0cd24ef87849381633cd3a3829c308b9476b5c13`: 582 passed in each workflow.
- Pages deployment was cancelled by workflow concurrency; no frontend files
  changed in this task.
- Local pytest was not run because the execution environment cannot clone
  GitHub.

At this historical checkpoint, these results closed only the execution/reporting
portion of NO_TRADE and Buy & Hold; Random Entry lifecycle paths had not yet
been implemented. The later implementation and first full-run failure are
recorded in the current Stage 9.3 checkpoint above. Stage 9.3 remains open.


### Stage 9.3 implementation checkpoint — deterministic Random Entry primitives

Commit 336591e88994c3194c2f3cda4f2a5a6e8f5328a8 adds
src/backtesting/random_entry.py with SplitMix64-v1, SHA-256 domain-separated
path seeds, rejection-sampled bounded integers, Fisher-Yates candidate-time
unique timestamp samples without replacement, chronological candidate skipping, and balanced LONG/SHORT
assignment. Reference vectors and input validation are covered by
tests/test_random_entry.py.

The same commit adds an optional fixed-impact-per-fill mode to
PartialFillConfig and LiquidationExecutionConfig. The legacy participation-
scaled impact mode remains the default for backward compatibility. Stage 9.3
will explicitly use fixed impact of 1 bp per actual fill, separate from the
1 bp spread assumption.

Commit ff71eeb591126052c5237e3c97ac256b1eca3b4c extends fixed-impact handling
to protective exits and records spread/impact bps separately on each Fill.
The legacy participation-scaled impact behavior remains the default when the
new optional fixed-impact field is omitted, preserving existing callers.

GitHub Actions on commit ff71eeb591126052c5237e3c97ac256b1eca3b4c:
- Python tests: 566 passed.
- Python unit tests: 566 passed.
- Pages build and deployment: success.

Local pytest was not run because the execution environment could not clone
GitHub. Commit da320a5bf0d5323667a32d01492b7a46d4a6c0de adds
src/backtesting/research_baselines.py with Decimal-only NO_TRADE and descriptive
unleveraged Buy & Hold calculations. It also adds hand-calculated cost/return
tests and drawdown/exposure/turnover reporting. Commit
ccc86ccb365b667c2c830ad10969ad875703d7f0 adds 15m continuity validation and
additional baseline metrics; commit
11f1a5963065cbb5025d5b54a1f712f6e82cec37 separates unordered timestamps from
gapped series in fail-closed validation.

GitHub Actions on commit c102d8d66998ba655875f9d918567c026816080c:
- Python tests: 575 passed in 6.25s.
- Python unit tests: 575 passed in 5.51s.
- Pages build/deployment: cancelled by workflow concurrency; no frontend files changed.

The frozen dataset loader in src/backtesting/research_dataset.py now verifies the
archive SHA-256, bundle manifest SHA-256, full Stage 9.0 semantic audit, exact
13-member inventory, UTC range, all five datasets, current metadata snapshot
and 35 Risk Limit tiers. Its integration test loads the actual committed
730-day ZIP in GitHub Actions. This validates data ingestion, not control
performance.

The NO_TRADE and Buy & Hold functions have now been run against the frozen
730-day archive. The committed report
`research-results/baselines/stage-9.3-control-baselines.v1.json` records
NO_TRADE at 10,000 USDT with zero return/drawdown and Buy & Hold at gross
−55.6014%, net −55.7097%, maximum drawdown 67.2563%, final equity
4,429.0270 USDT. Buy & Hold is unleveraged spot-like descriptive exposure,
not a perpetual strategy result. The integrated 1,000-path Random Entry
lifecycle runner remains outstanding. Stage 9.3 remains open, and H1 remains
blocked.


**Stage 9.0 — COMPLETE for the 730-day historical data-quality gate, with documented limitations.**

The Stage 9.0 data gate is closed on the complete 730-day bundle. Stage 9.1 is complete: the user approved H1, deterministic LONG/SHORT/NO_TRADE rules, signal-candle extreme stop, fixed 2R target, and numeric acceptance/rejection criteria. The approved specification is [stage-9.1-hypothesis-spec.md](stage-9.1-hypothesis-spec.md). Stage 9.2 is now complete: exact dataset artifact, range, manifests, payload hashes, and Git object identity are pinned in [the frozen reference record](../../research-results/reference-datasets/BTCUSDT_BYBIT_730D_2024-12-06_2026-12-06.v1.json). Stage 9.3 is now in progress: baseline assumptions and the deterministic SplitMix64-v1 Random Entry selection algorithm are frozen in [stage-9.3-baseline-spec.md](stage-9.3-baseline-spec.md). The PRNG/permutation module and fixed-impact-per-fill support in ordinary/liquidation fills are implemented; NO_TRADE, descriptive Buy & Hold, the integrated 1,000-path runner, and reference-dataset evaluation remain outstanding. No H1 implementation or strategy performance run is authorized before Stage 9.3 is complete. The 730-day extension passed the Stage 9.0 semantic audit with the limitations below.

No strategy code is part of Stage 9.0 or Stage 9.1. Before Stage 9.4 strategy implementation and performance testing, retain the following data limitations explicitly:
- Last Price 15m and 1h;
- Mark Price 15m and 1h;
- Funding Rate events;
- current Instrument Metadata and Risk Limit snapshots (the public endpoints do not establish historical parameter values).

Bybit V5 Kline and Mark Price Kline document a maximum of 1,000 rows per page; Funding Rate History documents a maximum of 200 events per page. These are pagination limits, not guarantees of historical retention. Actual endpoint coverage must be measured. The official Funding Rate History page does not specify a guaranteed retention period.

**Historical log note:** entries below this current-status section preserve implementation history and may describe earlier stage states, sample sizes, or PR states. They are historical snapshots, not the current repository status above.


## Stage 9.0 — 366-day bundle audit (2026-12-06)

The user uploaded `research-results/inbox/BTCUSDT_historical_bundle.zip` in commit
`43611a0c0d26da0702ff2c7b8a721c0b02d6ed93`. The archive SHA-256 is
`c7a0281f7ea89dff3df295c7bae15001ce08d13b9a1b66d45a25ff9fcf231d23`.
The machine-readable report is
`research-results/reports/BTCUSDT_historical_bundle.report.json`.

Audited UTC interval: `[2025-12-05T00:00:00Z, 2026-12-06T00:00:00Z)`
(366 complete UTC days).

| Dataset | Rows | Expected | Missing | Duplicates | Invalid / aggregation mismatches |
|---|---:|---:|---:|---:|---:|
| Last Price 15m | 35,136 | 35,136 | 0 | 0 | 0 |
| Last Price 1h | 8,784 | 8,784 | 0 | 0 | 0 |
| Mark Price 15m | 35,136 | 35,136 | 0 | 0 | 0 |
| Mark Price 1h | 8,784 | 8,784 | 0 | 0 | 0 |
| Funding Rate | 1,098 events | event series | n/a | 0 | 0 |

The audit also confirms Last/Mark timestamp-grid equality at both 15m and 1h,
exact Decimal 15m→1h OHLC aggregation for both price types, and exact Last
Price Base/Quote Volume aggregation. All five dataset CSV hashes, both
snapshot hashes, and the 12-file bundle manifest hash declarations match.
Funding events are spaced exactly 8 hours apart in this observed sample
(1,097 intervals); this does not prove that the exchange's historical funding
interval was 8 hours throughout the full range.

The current snapshots contain one BTCUSDT Instrument Metadata record and 35
BTCUSDT Risk Limit rows. They are snapshots retrieved on 2026-12-06, not
historical parameter records. Historical changes to funding interval and Risk
Limit tiers remain unproven. Hash agreement validates internal byte
consistency, not cryptographic authenticity of the original Bybit responses.

**Result:** semantic data-quality status `PASS`; audit status
`PASS_WITH_LIMITATIONS`. This is a valid 366-day data-quality result, not a
strategy result and not yet the 24-month extension. Do not write or evaluate
strategies until the agreed 24-month acquisition gate and Stage 9.1 research
protocol decisions are addressed.


## Stage 9.0 — 730-day bundle audit (2026-12-06)

The user uploaded `research-results/inbox/BTCUSDT_historical_bundle 2.zip`.
Archive SHA-256:
`8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf`.
Archive size: 20,324,470 bytes. Machine-readable report:
`research-results/reports/BTCUSDT_historical_bundle 2.report.json`.

Audited UTC interval:
`[2024-12-06T00:00:00Z, 2026-12-06T00:00:00Z)`
(730 complete UTC days).

| Dataset | Rows | Expected | Missing | Duplicates | Invalid / aggregation mismatches |
|---|---:|---:|---:|---:|---:|
| Last Price 15m | 70,080 | 70,080 | 0 | 0 | 0 |
| Last Price 1h | 17,520 | 17,520 | 0 | 0 | 0 |
| Mark Price 15m | 70,080 | 70,080 | 0 | 0 | 0 |
| Mark Price 1h | 17,520 | 17,520 | 0 | 0 | 0 |
| Funding Rate | 2,190 events | event series | n/a | 0 | 0 |

All timestamps are within the requested half-open UTC range and strictly
ascending. Last/Mark timestamp grids match at 15m and 1h. Exact Decimal
15m→1h OHLC aggregation passes for both price series; Last Price base and
quote volume aggregation also passes. No missing or duplicate candles,
invalid OHLC/volume rows, or out-of-range records were found. All five dataset
CSV hashes, two snapshot hashes, and the 12 payload-file SHA-256 declarations
match the bundle manifest.

Funding contains 2,190 events with 2,189 observed intervals, all exactly
8 hours. This establishes the cadence of the supplied event series, not the
exchange's historical funding-interval configuration. Current Instrument
Metadata contains one BTCUSDT record; current Risk Limit snapshot contains 35
BTCUSDT rows. Both snapshots were retrieved on 2026-12-06 and do not establish
historical parameter values. Hash agreement establishes internal consistency,
not cryptographic authenticity of the original Bybit responses.

**Result:** `data_quality_status=PASS`, audit status
`PASS_WITH_LIMITATIONS`. The agreed 730-day data horizon is complete and
Stage 9.0 is closed. Historical funding-interval changes and historical
Risk Limit changes remain unverified and must remain explicit assumptions or
limitations in any later research protocol/backtest.

The automated intake initially failed to select the upload because GitHub
renamed the duplicate filename with a space. The workflow was corrected to
accept spaces and select the most recently added archive when reprocessing.
The final intake run succeeded. Both Python GitHub Actions workflows also
passed on the workflow-fix commit.

## Accounting invariants

- Each closed trade must reconcile gross PnL, fees and funding to net PnL.
- The ledger enforces balance reconciliation and `equity = balance + unrealized_pnl` after events.
- Isolated initial margin is tracked as allocated/reserved capital, not posted as a cash expense.
- OHLC-based marks and fills are simulation estimates, not tick-level exchange account statements.

## Safety status

- Public Bybit adapters are read-only.
- No private order placement, cancellation or position modification is implemented.
- `enable_live_trading` remains `false` by default and `trading_mode` remains `signals`.
- No live order placement is authorized by this document.

**Historical log note:** the dated implementation entries below preserve the progression and verification history at the time each change was made. Statements in those historical entries such as “Stage 8 remains open” or “PR #1 is unmerged” are snapshots from earlier commits and are superseded by the current status above and the final Stage 8.5 closure entry below.

## Mark Price pagination correction (2026-12-05)

The Mark Price adapter's page traversal was corrected after checking the official Bybit V5 Get Mark Price Kline contract on 2026-12-05:

- Endpoint: `GET /v5/market/mark-price-kline`.
- Bybit documents a maximum page size of 1000 and returns rows in reverse `startTime` order (newest first).
- The previous implementation advanced the request start from the newest timestamp. With a full page this could terminate beyond the requested end and omit older history.
- The adapter now keeps the requested start fixed and moves the request end backwards to one interval before the oldest row in each full page.
- Returned series are normalized to ascending timestamps and validated for response symbol/category, timestamp alignment, OHLC validity, conflicting duplicates, and complete inclusive range coverage when `require_complete=True`.
- New offline tests cover a 1001-candle two-page response and malformed/misaligned response data.

Official contract checked: https://bybit-exchange.github.io/docs/v5/market/mark-kline (Bybit V5; checked 2026-12-05).

**Stage 1 status:** pagination and response validation are improved and have focused tests. Stage 1 is not yet complete: there is no dedicated persisted Mark Price dataset/provenance manifest, no real-data range audit, and the backtest still does not consume Mark Price candles.


## Mark Price persistence and quality audit (2026-12-05)

Implemented after the pagination correction:

- `src/market_data/mark_price_storage.py` audits Mark Price bars independently of the Last Price Candle model; no synthetic volume fields are introduced.
- The audit checks OHLC validity, interval alignment, requested half-open range, duplicates/conflicting duplicates, and missing candle opens. Missing data is never interpolated.
- Persistence writes an ascending CSV and a JSON provenance manifest. The manifest records Bybit V5 endpoint/category/symbol/price type, interval, UTC range semantics, retrieval time, code version, row count, quality counts, and SHA-256 of the exact CSV bytes.
- Persistence fails closed unless the complete requested range is structurally valid. CSV and manifest are written through temporary files and then replaced.
- `src/market_data/mark_price_cli.py` exposes a closed-candle downloader for BTCUSDT 15m and 1h. Its public range is `[start, end)`; it converts to the adapter's inclusive end and rejects a range extending beyond the latest closed candle boundary.
- Local data is written under `data/mark_price/`, which is ignored by Git.
- Offline tests cover complete/incomplete ranges, duplicate/conflicting rows, invalid OHLC, range boundaries, manifest provenance/hash, fail-closed persistence, and CLI boundary conversion.

Official API contract rechecked on 2026-12-05: Bybit V5 `GET /v5/market/mark-price-kline`. The endpoint documents five OHLC fields, newest-first ordering, and a maximum futures page size of 1000. An unfinished candle's close is not a finalized close; the CLI therefore stops at a closed-candle boundary. Source: https://bybit-exchange.github.io/docs/v5/market/mark-kline.

**Stage 1 status:** adapter, offline quality checks, persistence, provenance manifest, and CLI are implemented with mocked tests. A real historical API download and review of its resulting coverage/manifest have not yet been performed. The backtest still does not consume Mark Price. Stage 1 remains open until an actual historical range is retrieved and inspected and the stored series is validated as a reproducible artifact.


## Manual real-data validation workflow (2026-12-05)

- Added .github/workflows/mark-price-real-data-check.yml, triggered only by workflow_dispatch.
- It downloads BTCUSDT Mark Price history from the public Bybit V5 endpoint for both 15m and 1h over the same UTC half-open range, then uploads CSV and provenance manifests as one GitHub Actions artifact.
- It uses no credentials, private endpoints, or order operations. Artifact retention is 14 days.
- The workflow has been committed but has not yet been run. GitHub-hosted runner geography may cause Bybit HTTP 403; such a result is an environment/network block and does not validate the data.
- Stage 1 remains open until a successful real API run is inspected, including exact row counts (expected count derived from requested range/interval), first/last timestamps, zero missing/duplicate/invalid rows, CSV hashes, and manifest provenance.


## First real Bybit Mark Price workflow attempt (2026-12-05)

Run `47523530010` (workflow_dispatch, commit `bbdb05756ab13fe87a092ad947afbbaca00f0cd3`) was inspected through GitHub Actions job logs:

- GitHub-hosted runner region: AWS `us-west-2`.
- Python setup and dependency installation succeeded.
- The first public request to `https://api.bybit.com/v5/market/mark-price-kline` returned HTTP `403 Forbidden` for BTCUSDT 15m.
- The downloader exited with code 2 before writing either interval dataset. The 1h request was not reached.
- Artifact upload step ran, but no files existed; GitHub reported that no artifact was uploaded.

This is evidence of a network/geographic access block from this GitHub runner, not evidence about the quality or availability of Bybit historical candles. No Mark Price data was obtained, no CSV/manifest exists from this run, and expected candle counts were not validated. Do not retry the same GitHub-hosted runner expecting a different result and do not attempt to bypass regional restrictions. Stage 1 remains open.


## Real Mark Price share-bundle audit (2026-12-05)

A user-provided bundle from the production Market Data Share Worker was retrieved from its Workers KV record and independently checked against the stored CSV bytes and manifests.

- Share record: `b95214fe-93f1-48f4-8459-68f78551d263` (schema version 2, `MARK_PRICE`).
- Declared source: Bybit V5 `/v5/market/mark-price-kline`, category `linear`, symbol `BTCUSDT`.
- Requested half-open UTC range: `[2026-09-06T14:00:00Z, 2026-12-05T14:00:00Z)` (90 days).
- 15m: 8,640 expected and received; 9 pages; first open `2026-09-06T14:00:00Z`; last open `2026-12-05T13:45:00Z`; missing, duplicate, out-of-range, misaligned, invalid-OHLC, schema, and ordering errors: zero.
- 1h: 2,160 expected and received; 3 pages; first open `2026-09-06T14:00:00Z`; last open `2026-12-05T13:00:00Z`; the same quality error counts: zero.
- Independently recomputed SHA-256 values match the manifests: 15m `0e196ea0c1b74bf074614581dec9d41ab3e16ae762becb21b7811abcc0c31992`; 1h `f75019ad40ea90c9a3b90d42fc3baeca9846291991e4f3c843c9d804a616caaf`.
- Cross-timeframe check: all 2,160 hourly OHLC bars exactly match aggregation of their four constituent 15m bars (open from first, high=max, low=min, close from fourth); no missing groups or mismatches.

**Conclusion:** the supplied real-world bundle passes structural, coverage, integrity, and cross-timeframe consistency checks. This closes the historical Mark Price dataset acquisition/quality gate for this 90-day sample. It does not mean Mark Price has been integrated into the backtester or liquidation model.

**Provenance limitations:** the share record and manifest declare the Bybit endpoint and the CSV hashes prove integrity of the stored bytes. The share service does not cryptographically attest the original HTTP response, and this audit did not independently replay all 10,800 candles against Bybit. Treat exchange origin as uploader/manifest provenance, not a cryptographic source signature. The Workers KV record has a 30-day TTL and is not a permanent archive; retain the share URL or export the bundle before expiry.



## BTCUSDT instrument metadata snapshot (2026-12-05)

A user-supplied successful response from the official Bybit V5 endpoint was reviewed:

- Endpoint: `GET /v5/market/instruments-info?category=linear&symbol=BTCUSDT`.
- API version: Bybit V5; official contract checked 2026-12-05: https://bybit-exchange.github.io/docs/v5/market/instrument.
- Response envelope: `retCode=0`, category `linear`, exactly one `BTCUSDT` result.
- Exchange server timestamp: `1796479999453` = `2026-12-05T14:13:19.453Z`.
- Contract identity: `LinearPerpetual`, `Trading`, base `BTC`, quote/settlement `USDT`; `unifiedMarginTrade=true`.
- Price filters: min `0.10`, max `1999999.80`, tick `0.10`.
- Quantity filters: min `0.001`, step `0.001`, limit max `1500.000`, market max `150.000`, minimum notional `5` USDT.
- Leverage filter: min `1`, max `150.00`, step `0.01`.
- Funding metadata: interval `480` minutes; upper rate `0.00333`, lower rate `-0.00333`. These are instrument-level funding bounds, not a historical funding-rate series or the user's account funding payment.
- `maxOrderQty` and `maxMktOrderQty` are dynamic exchange filters. Bybit warns that order quantity caps can be adjusted; do not treat this snapshot as permanently current.

The read-only `InstrumentMetadata` model now parses these values directly from decimal strings into `Decimal`, retains the exchange response timestamp, and fails closed on wrong contract identity, missing fields, non-positive filters, or inconsistent min/max bounds. The mocked regression test reproduces the supplied response values and verifies all parsed fields and exact request parameters.

**Stage 2 status:** current BTCUSDT instrument specification has been acquired, parsed, and covered by deterministic tests. This closes the metadata acquisition/validation gate for the timestamped snapshot. It does not mean these values are yet consumed by position sizing, margin, or the backtest; future experiments must refresh the metadata and persist the exact snapshot with experiment inputs.

No margin or liquidation formula was changed in this stage. Risk Limit tier semantics and IM/MM implementation remain Stage 3.


## BTCUSDT Risk Limit snapshot and parser correction (2026-12-05)

A successful user-supplied Bybit V5 response for
`GET /v5/market/risk-limit?category=linear&symbol=BTCUSDT` was reviewed.
The exchange response timestamp is `1796480749323`
(`2026-12-05T14:25:49.323Z`). It contains 35 BTCUSDT linear tiers, with
position limits from 300,000 to 1,200,000,000 USDT.

Important parser defect found during review: the existing adapter divided
`maintenanceMargin` and `initialMargin` by 100. The real response proves
these fields are already fractional rates: tier 1 MMR is `0.0033` (0.33%)
and tier 2 MMR is `0.005` (0.5%). The previous conversion understated every
rate by a factor of 100. The first tier also returns an empty `mmDeduction`;
it is now accepted only when `isLowestRisk=1` and normalized to zero.
Empty deductions on higher tiers fail closed.

The adapter now checks:
- response category and every row's symbol;
- unique positive tier IDs and position limits;
- exactly one lowest tier, which must be the first after sorting;
- positive rates and `MMR < IMR`;
- non-decreasing MMR across tiers;
- every subsequent deduction against
  `previous_limit * (current_MMR - previous_MMR) + previous_deduction`.

All 34 recurrence checks match the supplied snapshot. The offline test fixture
contains all 35 rows in reverse order to also verify sorting, exact rate
normalization, and the highest-tier values.

Official sources checked 2026-12-05:
- Bybit V5 Get Risk Limit:
  https://bybit-exchange.github.io/docs/v5/market/risk-limit
- Bybit Help Center, Maintenance Margin (USDT Perpetual and Expiry Contracts):
  https://www.bybit.com/en/help-center/article/Maintenance-Margin-USDT-Contract

**Stage 3 status:** exchange input parsing and snapshot validation are now
corrected and covered by tests, but IM/MM formula implementation is not
complete. Tier selection and calculation still require a declared margin
mode, position mode, leverage policy, and fee treatment. Do not treat this
parser correction as completion of Stage 3.


## Isolated IM/MM calculation implementation (2026-12-05)

Implemented `src/backtesting/isolated_margin.py` for the user-confirmed
Bybit BTCUSDT USDT linear perpetual assumptions: Isolated Margin, One-Way,
Auto Add Margin off, constant leverage, and Mark Price-based risk-tier
selection. The pure calculation accepts the normalized Risk Limit tier
sequence and performs no exchange or filesystem I/O.

The selected tier is the first inclusive `riskLimitValue` covering
`quantity × Mark Price`; positions above the highest tier fail closed.
Leverage above that tier's `maxLeverage` is rejected.

Formula contract (official Bybit Help Center checked 2026-12-05):
- IM = Entry Price notional / leverage + estimated taker closing fee.
- MM = Mark Price notional × selected MMR − selected mmDeduction
  + estimated taker closing fee.
- Estimated closing fee uses entry notional and the direction factor:
  LONG `(1 − 1/leverage)`; SHORT `(1 + 1/leverage)`.

The user's displayed standard-crypto futures tariff is recorded as maker
0.036% and taker 0.1%. The position margin estimate uses taker 0.1% for the
estimated close fee because Bybit's published position IM/MM formulas specify
the taker closing fee. Maker is not used for this reserve. Actual realized
execution fees remain outside this module.

Added offline hand-calculated LONG/SHORT tests, tier boundary and deduction
tests, maximum-leverage rejection, highest-tier rejection, and invalid-input
tests. The module does not calculate liquidation price, bankruptcy price,
wallet equity, funding, liquidation fees, or fills. Stage 3 is not closed
until the focused and full pytest suites pass in CI and the resulting commit
is reviewed.


### Correction of the isolated IM basis (2026-12-05)

A previous note incorrectly applied the generic Initial Margin article's
Mark Price basis to Isolated Margin. The margin-mode-specific Bybit article
states that for USDT/USDC Isolated Margin, position IM remains based on Entry
Price; position MM is based on Mark Price. The source also confirms that the
estimated closing taker fee is based on average entry price and differs by
LONG/SHORT direction. The implementation and reference tests now calculate
`IM = quantity * entry_price / leverage + estimated_close_fee`. Risk tier
selection and MM continue to use current Mark Price notional. The 35-tier
regression now uses different entry and mark prices to detect accidental
basis substitution.

Official source checked 2026-12-05 (article last updated 2026-06-18):
https://www.bybit.com/en/help-center/article/Understanding-the-Adjustment-and-Impact-of-the-New-Margin-Calculation


## Full 35-tier regression coverage added (2026-12-05)

Added `tests/test_risk_limit_35_tiers.py` with the complete 35-tier BTCUSDT
Risk Limit snapshot supplied by the user. Coverage includes 35 inclusive
upper boundaries, 34 next-tier transitions, 34 deduction recurrences,
maintenance-margin continuity at each preceding tier cap, IM/MM calculations
through all 35 tiers, tier-specific max leverage rejection, and rejection
above the highest tier. The snapshot is dated evidence and must be refreshed
before future experiments; it is not treated as a timeless constant.

Stage 3 formula correction and the complete 35-tier regression suite passed GitHub Actions on commit `f2a637d1da9badd3f2b9c11d91d3f95003b03b19`. Stage 3 is closed for the supplied timestamped BTCUSDT snapshot and declared Isolated + One-Way assumptions. The snapshot must be refreshed before future experiments.


**Stage 3 status:** closed for the current snapshot and declared assumptions. The corrected IM/MM model, all 35 tiers, and the focused/full Python CI passed on commit `f2a637d1da9badd3f2b9c11d91d3f95003b03b19`.


## Stage 4 — isolated liquidation price implementation (2026-12-05)

Implemented `src/backtesting/isolated_liquidation.py` as a pure Decimal
calculation for BTCUSDT linear USDT perpetual, Isolated Margin, One-Way,
fixed leverage, Auto Add Margin disabled, no open orders, and zero extra
margin added.

The module implements Bybit's USDT isolated LP equations:
- LONG: `(Q*E - Q*E/L - mmDeduction) / (Q - Q*MMR)`.
- SHORT: `(Q*E + Q*E/L + mmDeduction) / (Q + Q*MMR)`.

The current Mark Price tier is selected using `Q × Mark Price`. Because
Bybit's public article says tiers dynamically change with Mark Price but
does not specify a step-by-step LP/tier iteration algorithm, the user
explicitly approved a self-consistency inference: calculate a candidate
under each tier and accept only the tier whose interval contains
`Q × candidate LP`. The chosen tier provides both MMR and mmDeduction.
The current tier and LP tier are separately returned. If there is not
exactly one consistent tier, calculation fails closed.

The formula's extra-margin fee adjustment has no effect because extra
margin is fixed at zero. Estimated closing taker fee remains in the
separate position IM/MM calculation. Open-order MM is not modeled; no
orders are assumed. Theoretical LP is not tick-rounded.

Added `tests/test_isolated_liquidation.py` for hand-calculated LONG/SHORT
vectors, current-tier-to-LP-tier transition, invalid inputs, leverage
ceiling, maximum tier, and zero-extra-margin behavior. Extended the
35-tier regression suite to check LP tier consistency across all supplied
BTCUSDT tiers in both directions.

Important data distinction: Bybit's general MM article contains generic
illustrative values (including 2.5% / 500 USDT); these are not the supplied
BTCUSDT tier-2 values. The BTCUSDT snapshot used here has MMR 0.5% and
mmDeduction 510 USDT for tier 2.

Official sources checked 2026-12-05:
- Bybit “The New Margin Calculation: Adjustments and Implications”,
  last updated 2026-06-18:
  https://www.bybit.com/en/help-center/article/Understanding-the-Adjustment-and-Impact-of-the-New-Margin-Calculation
- Bybit “Maintenance Margin (USDT Perpetual and Expiry Contracts)”,
  last updated 2026-04-16:
  https://www.bybit.com/en/help-center/article/Maintenance-Margin-USDT-Contract

**Initial CI status:** the first regression run exposed the 1x LONG boundary
case documented below. Stage 4 was not considered closed until the correction
and passing rerun recorded at the end of this audit.


## Stage 4 regression finding — 1x LONG boundary (2026-12-05)

The full 35-tier regression run exposed one failing case: LONG at the highest
risk tier, whose maximum leverage is 1x. Investigation showed that the
production equation was behaving consistently with the documented isolated
LONG formula; the test incorrectly assumed every tier/side combination must
yield a positive liquidation price.

With extra margin set to zero and leverage exactly 1:
`Q × E − Q × E / L = 0`. The lowest tier's deduction is zero, so its
candidate LP is exactly zero; every higher tier has a positive
`mmDeduction`, making its LONG numerator negative. Therefore no positive
self-consistent LP exists for this test vector. This is not a positive LP
tier-selection defect.

The calculator now distinguishes this mathematical boundary from the
separate case where positive candidates exist but no unique tier can be
resolved. It raises an explicit fail-closed error when all candidate prices
are non-positive. The 35-tier test now asserts that expected boundary result
for 1x LONG and continues to assert self-consistency for cases with positive
LPs. Formula, risk-tier data, and leverage constraints are unchanged.

**Stage 4 status:** correction committed; focused and full CI must pass before
the stage can be marked closed. No Stage 5 work is authorized by this change.


**Final Stage 4 verification (2026-12-05):** commit
`abdf00e8b83c201a3245f8c2544a5ed99df79868` passed both GitHub Actions
Python workflows: full Python suite and offline unit-test workflow each
reported **389 passed**. No failures or skipped tests were reported in
those runs. The isolated liquidation calculation and 35-tier boundary
regression are therefore closed for the supplied 2026-12-05 BTCUSDT snapshot
and the assumptions stated above. This does not mean the calculation is
integrated into the baseline backtester, nor does it validate actual
liquidation execution. Stage 5 remains a separate next gate.


## Stage 5 — Mark Price intrabar liquidation detection

Implemented a separate pure detector at
`src/backtesting/intrabar_liquidation.py`. It consumes one typed
`MarkPriceBar`, LONG/SHORT direction, and a precomputed positive
liquidation-price Decimal. It does not import or call the Stage 4 formula
module and does not change its equations or tests.

- LONG touch: Mark Price low <= liquidation price.
- SHORT touch: Mark Price high >= liquidation price.
- Exact equality is a touch.
- An opening gap through the threshold is distinguished from an intrabar
  crossing; the opening Mark Price is retained as the first observable
  price. For a wick-only touch, the threshold is recorded as the crossed
  level.
- The result is a trigger observation only, never a claimed fill or actual
  liquidation execution.
- Invalid/non-finite prices, invalid OHLC, invalid timestamp, and unsupported
  side fail closed. No Last Price series is accepted by the API.

OHLC cannot establish the order of intrabar events. For a future integrated
simulator, if liquidation and a stop/target are both touched in the same
candle, liquidation must take precedence as the conservative worst-case
classification. Stop/target collision handling and backtester integration
are not implemented in this stage.

Stage 5 focused and full Python CI passed on commit
`b9f67ac7a3a7cc355f9835dfd9c2f8136900bd8a`: 408 tests in each workflow.
Stage 4 remains closed and unchanged. The detector is tested as a separate
primitive; it is not integrated into the baseline backtester.


## Stage 6 — standalone partial-fill simulation (2026-12-05)

Implemented a pure Decimal execution primitive in
`src/backtesting/partial_fills.py` with offline tests in
`tests/test_partial_fills.py`.

Confirmed behavior and assumptions:
- Signal candle N executes no earlier than the open of N+1; the simulator
  rejects same-candle execution and gaps in the paired execution series.
- Inputs require Last Price OHLCV and Mark Price OHLC with matching
  candle-open timestamps. Mark Price is mandatory for the paired market-data
  contract but is never used as the execution price or volume source.
- For Bybit V5 linear BTCUSDT, Last Price Kline `volume` is BTC base volume;
  `turnover` is USDT quote turnover. Participation uses only base volume.
- `carry` explicitly models multi-candle sliced/TWAP-like execution up to
  `max_candles`; `cancel` models immediate IOC-like cancellation of the
  remainder. No real market order is claimed to leave a resting remainder.
- Entry and stop-exit participation caps are independently configurable.
- Each candle slice is rounded down to `qtyStep`, limited by
  `maxMktOrderQty`, and checked against `minOrderQty` and min notional.
  Residuals below the instrument minimums are cancelled.
- Each fill uses that candle's Last Price open plus adverse slippage. The
  configured v1 slippage curve is fixed spread bps plus a linear impact
  coefficient multiplied by that fill's `filled_qty / candle_volume`.
  These coefficients are model inputs, not verified market measurements.
- BUY prices round up and SELL prices round down to `tickSize`.
  Fees are charged per fill using the actual simulated fill quantity/price.
- Result quantity and volume-weighted average fill price are based only on
  executed fills. The requested quantity is not passed to liquidation as
  if it had all filled.

Official Bybit V5 Kline documentation was checked 2026-12-05:
https://bybit-exchange.github.io/docs/v5/market/kline. It specifies base-coin
volume for USDT contracts and quote-coin turnover; these units must not be
mixed. Mark Price Kline documentation separately provides OHLC without
volume: https://bybit-exchange.github.io/docs/v5/market/mark-kline.

**Important limitations:** this stage adds a standalone simulator only.
It is not integrated into `engine.py`, does not calculate portfolio
position state, does not arbitrate stop/liquidation events, and does not
write a ledger. Carry is a research execution policy, not exchange market
order behavior. The linear slippage curve is not calibrated to order-book
or trade data. No private API, real order placement, or real cancellation
was added. For 5m backtests, both Last Price and Mark Price 5m histories
must be acquired and quality-checked first; existing verified Mark Price
persistence evidence covers 15m and 1h, not 5m.

**Initial CI findings:** the first workflow run failed during test collection
because several new test calls omitted the `config=` keyword. After that
syntax correction, 426 tests passed and one assertion expected a more
specific next-candle validation message than the implementation emitted.
The validation message was made explicit; no fill formula or execution rule
was changed to satisfy the assertion.

**Final Stage 6 verification:** commit
`3551a270bbadb907b9b0bbd830473ce33ebc5891` passed both GitHub Actions
Python workflows on 2026-12-05: full Python suite **427 passed**, offline
unit-test workflow **427 passed**. The Pages build and deployment also
completed successfully.

**Stage 6 status:** closed for the standalone partial-fill primitive and
its declared assumptions. It is not integrated into the baseline backtester.
Stage 7 (event-based ledger) remains the next gate; do not infer ledger
completion or complete position-state integration from this primitive.
Stage 5 remains unchanged and is still not integrated into the baseline
backtester.


## Stage 7 — event-based ledger verification (2026-12-05)

Implemented:
- `src/backtesting/ledger.py`: ordered event replay using Decimal.
- `tests/test_ledger.py`: hand-calculated LONG and SHORT round trips,
  positive/negative funding, partial close, position flip, weighted average
  entry, IM/MM recalculation, Risk Limit tier transition, explicit liquidation
  fee cashflow, deposits/withdrawals, event ordering, duplicate IDs, invalid
  fills, and per-event accounting invariants.
- `fill_event_from_partial_fill` preserves the Stage 6 fill timestamp,
  execution side, actual filled quantity, execution price, and fee without
  recalculation.

Verification on commit `70d218b0b9a18b1a690ede5a77aaf0169bd9c840`,
2026-12-05:
- Python unit workflow: **451 passed**.
- Full Python workflow: **451 passed**.
- Pages build and deployment: success.

**Stage 7 status:** closed for the standalone event-replay ledger and its
documented assumptions. It is not integrated into the baseline backtester.
The ledger can record a supplied liquidation fill/fee but does not model the
actual liquidation process or invent an unverified liquidation fee. Stage 8
remains open: integrate and regression-test the analytical core as a whole.


## Stage 8 — first integration slice (2026-12-05)

Added `src/backtesting/integrated_simulation.py` and
`tests/test_integrated_simulation.py`.

**Integrated and covered by the new tests:**
- Signal-close to next-candle-open timing and continuous paired market data.
- Last Price partial entry fills with carry/cancel policies.
- Exact actual fill quantity, price, and fee passed to the ledger.
- Mark Price updates, ledger IM/MM recalculation, and liquidation-price
  estimate based on actual filled position state.
- Mark Price high/low liquidation trigger checks for LONG and SHORT.
- Explicit funding settlements and equity/balance reconciliation.
- Fail-closed handling for gaps, out-of-range funding, and ambiguous funding
  versus liquidation in the same candle.

**Not integrated / not claimed:**
- Strategy signal generation.
- Protective stop-loss and take-profit orders or their collision arbitration.
- Actual liquidation execution, liquidation fee, or post-liquidation balance.
- Automated funding retrieval/provenance validation.
- Full dataset bundle loading/provenance enforcement.
- Migration or replacement of the legacy float-based `engine.py`.

A liquidation touch is a halt/observation, not a closing fill. The open
position remains in the returned ledger snapshot. Stage 8 remains in progress
until protective exits, full event-ordering regression, real-data bundle
validation, and the complete CI suite are addressed.


**Initial Stage 8 CI findings:** the first full workflow reported 459 passed
and two failures in new test fixtures. One funding test supplied a Mark Price
close above its declared high (invalid OHLC); the other placed its funding
event in the preceding, non-liquidation candle. Both were fixture defects:
the valid high/close relationship and funding timestamp were corrected. No
production formula or execution rule was changed in response. The corrected
fixtures must pass both Python workflows before this integration slice is
accepted.


**Risk-tier intrabar review:** the first contour revision calculated the
liquidation estimate from Mark Price open. Review identified that the
Risk Limit tier can change at the adverse intrabar extreme. The contour now
resolves the current tier using Mark Price low for LONG and Mark Price high
for SHORT, while keeping ledger valuation at observed open/close prices.
A regression test crosses the 300,000 USDT threshold between candle open and
the LONG adverse low. This does not claim tick-level tier transition timing.


**Stage 8 first-slice verification (2026-12-05):** after correcting the
invalid OHLC/funding test fixtures and adding the adverse-extreme Risk Limit
regression, commit `d43b12689caa20e881bbf1bed889e622e31e98d8` passed:
- Full Python workflow: **462 passed**.
- Offline Python unit workflow: **462 passed**.
- GitHub Pages build and deployment: success.

Tests were executed by GitHub Actions on Python 3.12; no local test run is
claimed. The integration contour is accepted as a first vertical slice only.
Stage 8 remains open for stop/target execution and arbitration, liquidation
execution/accounting policy, historical bundle provenance, and broader
end-to-end regression scenarios.


## Stage 8 — protective exits v1 implementation (2026-12-05)

Added `src/backtesting/protective_exits.py` with offline tests in
`tests/test_protective_exits.py`.

Implemented in this increment:
- Independent Stop Loss / Take Profit trigger source selection
  (`last_price` or `mark_price`).
- Same-candle trigger and Last Price execution reference selection.
- Gap handling at Last Price open.
- Mark-trigger execution price clamped to Last Price candle range.
- Adverse slippage, tick rounding, stop-exit volume participation,
  instrument quantity/notional filters, and partial remainder carry/cancel.
- Exit quantity is capped by the supplied actual open position quantity.
- Actual protective fills and fees are replayed through the Stage 7 Decimal
  ledger using `run_protective_exit_simulation`.
- Tests include LONG/SHORT, Last/Mark trigger, gaps, range clamping,
  partial fills over subsequent candles, fee/PnL ledger reconciliation,
  and invalid/ambiguous configurations.

Known boundaries:
- This contour starts from an already-open ledger position. It is not yet
  folded into `run_integrated_entry_simulation` as a single entry-to-exit
  lifecycle.
- If SL and TP are both touched in one candle, it fails closed. The agreed
  pessimistic SL-first policy and optional 1m reconstruction are the next
  arbitration increment.
- It does not resolve a same-candle protective-exit versus liquidation
  conflict; liquidation remains a separate Mark Price detector. The next
  increment must make liquidation the conservative winner when order cannot
  be established.
- Intrabar fills use candle-open epoch milliseconds as deterministic bucket
  timestamps because OHLC provides no exact trigger/fill timestamp.
- The model uses candle volume, not order-book depth; slippage coefficients
  remain explicit uncalibrated assumptions.

No live orders or private exchange endpoints were added. Stage 8 remains
open.

**Initial CI finding:** the first full run exposed two invalid Last Price OHLC
fixtures: their close was above the declared high. Only the test candle closes
were corrected; production logic was unchanged.

**Final CI verification:** commit `88bd426bfbb1f80a6b9c3234ae533dc9aec9dd02`
passed on GitHub Actions / Python 3.12:
- Full Python workflow: **475 passed in 0.94s**.
- Offline Python unit workflow: **475 passed in 0.86s**.
- GitHub Pages build, deploy, and build-status report: success.

Tests were executed by GitHub Actions; no local test run is claimed.


## Stage 8 — same-candle event arbitration (2026-12-05)

Added:
- `src/backtesting/intrabar_arbitration.py`: pure event ordering for
  Stop Loss, Take Profit, and Mark Price liquidation.
- Integration into `run_protective_exit_simulation`: liquidation price is
  recalculated from the actual current ledger position and adverse Mark Price
  extreme on each processed candle.
- Optional validated 1m refinement keyed by parent candle timestamp. When
  supplied, the runner processes minute candles individually, so protective
  fills and carried partial slices use the correct minute's Last Price open,
  OHLC range, volume cap, and timestamp.
- Configurable SL/TP tie-break: default `stop_loss_first`, optional
  `take_profit_first`. Liquidation remains the winner for unresolved
  same-bucket conflicts.
- Opening-gap ordering: an event already crossed at a candle open precedes a
  different event only observed later inside that candle. Simultaneous opening
  conflicts still use liquidation-first, then configured SL/TP policy.

1m input is accepted only with complete continuous coverage for every
supplied parent candle and exact aggregation to parent Last Price OHLCV and
Mark Price OHLC. Quote turnover is checked when available on the parent.
Malformed, missing, or conflicting 1m refinement fails closed. OHLC within a
1m candle still does not disclose event order.

A liquidation winner returns a trigger observation and the ledger state
marked at that bucket's open. It does not generate a liquidation fill,
bankruptcy price, liquidation fee, or post-liquidation account balance.
Funding settlements in the same unresolved event bucket are rejected.
Cross Margin, Hedge Mode, and live execution remain out of scope.

### Verification history

The first CI run on `e42968d1a4c3e1799b29fc81bb54387f001fad62`
reported 490 passed and one failed assertion: the result object exposed the
last no-trigger minute rather than retaining the minute that had resolved the
protective event. The runner was corrected to retain the first/latest actual
winning arbitration result; fill calculations were not changed.

Final code commit `88a412c97fef84835281365edfd220c4ea9b3e92` passed on
GitHub Actions / Python 3.12:
- Full Python workflow: **491 passed in 1.28s**.
- Offline Python unit workflow: **491 passed in 0.77s**.
- GitHub Pages build/deploy: success.

Tests were executed by GitHub Actions. No local test run is claimed.
Stage 8 remains open for the agreed liquidation-execution policy, complete
historical Last Price + Mark Price + Funding data validation, and real-data
end-to-end regression scenarios.


**Final follow-up validation:** the arbitrator also rejects Stop Loss / Take
Profit levels that are ordered incorrectly for the selected position side.
Commit `4062474f6be55edb00dd2f13bedffe428b349f94` passed on GitHub Actions /
Python 3.12:
- Full Python workflow: **492 passed in 1.00s**.
- Offline Python unit workflow: **492 passed in 0.87s**.
- GitHub Pages build/deploy: success.

This is the latest verified code state for Stage 8 point 2.

## Stage 8 — isolated liquidation execution implementation (2026-12-05)

Implemented:
- `src/backtesting/liquidation_execution.py`: a standalone one-bucket
  liquidation ladder for BTCUSDT Isolated / One-Way.
- `src/backtesting/ledger.py`: explicit allocated isolated position margin,
  funding debit from available balance then allocated margin, and a distinct
  `LiquidationSettlementEvent`.
- `tests/test_liquidation_execution.py`: ledger allocation/release,
  funding-margin fallback, bankruptcy settlement, lowest-tier direct takeover,
  above-lowest-tier IOC, IOC cancellation, SHORT settlement and fail-closed
  trigger checks.

The model follows the documented Bybit ladder: above the lowest Risk Limit
tier, it calculates an IOC reduction toward the previous tier's position
limit, then recalculates risk; if the position remains beyond its liquidation
threshold, the remainder is taken over at Bankruptcy Price. At the lowest
tier, it skips the partial IOC. The IOC uses a separate required
participation/slippage configuration, Last Price adverse OHLC boundary,
taker fee, and same-bucket execution. IOC remainder is cancelled rather than
carried.

The ledger's allocated margin is the entry notional divided by leverage,
excluding the Stage 3 estimated close-fee reserve. Partial reductions release
allocated margin pro rata. Funding payments first consume balance above the
greater of required IM and allocated margin; the residual reduces allocated
margin. This is a declared model waterfall based on Bybit's statement that
funding may be deducted from position IM when Available Balance is
insufficient. Realized PnL from IOC fills remains in wallet balance and is
not automatically reallocated to remaining position margin. These internal
accounting details are not fully specified by the public Help Center rules.

The adjusted LP replaces the original `Q × Entry / leverage` collateral term
with the remaining allocated margin. The Bankruptcy Price is derived from
zero remaining isolated margin:
LONG `Entry − margin / quantity`; SHORT
`Entry + margin / quantity`, with Bybit's documented tick rounding
(LONG up, SHORT down). The takeover is a ledger settlement at BP, not a Last
Price market fill. Bybit confirms no liquidation fee for Perpetual/Futures.
Insurance-fund settlement, actual market execution and ADL remain excluded.

**Known limitation:** the new liquidation runner is a standalone primitive;
it is not yet called automatically by `run_protective_exit_simulation` or
`run_integrated_entry_simulation`. The protective runner still reports the
liquidation trigger without automatically invoking this policy. The complete
entry-to-exit lifecycle is not yet unified. The adverse Last Price boundary
used for IOC is a conservative OHLC proxy, not tick-exact matching-engine
execution. Funding and liquidation in the same timestamp are rejected.

Official sources checked 2026-12-05:
- Bybit UTA Trading Rules: Liquidation Process (last updated 2026-10-15).
- Bybit Bankruptcy Price (last updated 2026-08-11).
- Bybit Fees That You Need to Know (no liquidation fee for Perpetual/Futures).

**Verification status:** the initial run found two invalid test OHLC
fixtures; they were corrected in commit
`f7c8629d43924f67c7cfa77ac2ab567963bd0f1e`. The corrected code passed both
full and offline Python workflows with **502 passed** on Python 3.12.


## Stage 8 — paired Last Price, Mark Price and Funding data acquisition

Added `src/market_data/bybit_history_bundle.py` and
`tests/test_bybit_history_bundle.py`.

Implemented in this increment:
- Read-only Bybit V5 BTCUSDT Last Price Kline download with reverse-time
  pagination, Decimal parsing, OHLC/volume validation, and exact half-open
  range completeness.
- Reuse of the dedicated Mark Price Kline adapter for matching 15m/1h ranges.
- Funding Rate History download using both `startTime` and `endTime`.
  Responses at the 200-row cap trigger recursive time-window splitting.
- Funding events are deduplicated by settlement timestamp; conflicting rates
  at the same timestamp are rejected.
- Paired-series quality audit checks exact Last/Mark timestamp equality,
  and 1h bars against the aggregation of their four 15m source bars,
  complete candle coverage, OHLC, volumes, duplicates, range and alignment.
- Funding quality audit checks duplicate/conflicting timestamps, invalid or
  out-of-range events, missing expected timestamps, and irregular schedule.
- Bundle persistence writes four distinct price CSVs, one funding CSV and a
  manifest with source endpoints, range, counts, quality reports and SHA-256
  hashes. Generated data is ignored by Git under `data/bybit_history/`.

CLI example:

```bash
python -m src.market_data.bybit_history_bundle \
  --start 2026-09-06T14:00:00Z \
  --end 2026-12-05T14:00:00Z
```

The same 90-day half-open UTC range previously audited for Mark Price is used
as the first comparison window. The package downloads both 15m and 1h
Last/Mark candles and one interval-independent Funding Rate event series.

**Important funding limitation:** the endpoint returns settlement rates and
the current instrument metadata provides the current funding interval only.
It does not provide a historical interval schedule. The manifest explicitly
records this limitation. The quality gate compares events to the current
interval as a diagnostic and fails closed on missing expected settlements or
irregular timestamps; it does not interpolate or synthesize rates.

Official Bybit V5 endpoint contracts checked 2026-12-05:
- Get Kline: https://bybit-exchange.github.io/docs/v5/market/kline
- Get Mark Price Kline: https://bybit-exchange.github.io/docs/v5/market/mark-kline
- Get Funding Rate History: https://bybit-exchange.github.io/docs/v5/market/history-fund-rate

**Status update (2026-12-05):** Stage 8 point 4 is closed for the user-provided 7-day bundle, not for a 90-day range. The 11-file ZIP contains five CSV datasets, five dataset manifests and one bundle manifest. All five CSV SHA-256 hashes match their manifests; Last Price 15m/1h contain 672/168 rows, Mark Price 15m/1h contain 672/168 rows, and Funding contains 21 events. The four candle series are gap/duplicate/invalid-free, Last/Mark 15m timestamps align, and all 168 Last Price and 168 Mark Price 1h bars exactly match aggregation of their four 15m bars. Funding events show 8-hour spacing in this sample. The archive hash and source CSV hashes are recorded in `tests/fixtures/bybit/btcusdt-real-15m-regression.json`. Hash agreement proves internal package consistency; it does not independently authenticate the exchange origin. No private endpoints or live orders were used.



### Stage 8 point 4 — implementation verification (2026-12-05)

The historical bundle downloader and quality gate are implemented and
documented. GitHub Actions on commit
`066bb6716966a128035a40cfbf1bff65381abe17` passed:
- Full Python workflow: **511 passed in 0.98s**.
- Offline Python unit workflow: **511 passed in 0.91s**.
- GitHub Pages build/deployment: success.

The later CLI timestamp-precision and code-revision manifest changes
passed on commit `cb298ca2196c527d91ca4ce217d1bb5f7eb417c3`:
- Full Python workflow: **512 passed in 1.32s**.
- Offline Python unit workflow: **512 passed in 1.12s**.

A manual-only GitHub Actions workflow,
`.github/workflows/bybit-history-bundle-check.yml`, is active. It downloads
the selected range from public Bybit V5 endpoints, validates the complete
bundle, and uploads one ZIP artifact containing the CSVs and manifest
(retention: 14 days). It requires no secrets and does not place orders.

**Historical note:** this was the status at the time the initial loader implementation was reviewed. It is superseded by the user-provided seven-day bundle inspection documented immediately above. The seven-day sample closes Stage 8 point 4 for that range only; it does not establish a 90-day history.


## Stage 8.5 — end-to-end regression on user-provided real history (2026-12-05)

A compact, deterministic regression fixture was extracted from the user-provided Bybit V5 bundle:
- 61 continuous paired BTCUSDT 15m Last Price/Mark Price candles from 2026-12-04 22:30 UTC through 2026-12-05 13:30 UTC.
- Two historical Funding Rate events at 2026-12-05 00:00 and 08:00 UTC.
- Fixture provenance records the source ZIP SHA-256 and the full source CSV hashes. The fixture is a sample of the seven-day bundle, not a replacement for the complete datasets.

The regression scenarios exercise:
1. SHORT entry at the next candle open, two funding settlements, Mark Price Take Profit, and carried partial exits through the Decimal ledger.
2. LONG entry, Mark Price intrabar liquidation trigger during the observed high-volatility candle, and the isolated bankruptcy-price takeover through the liquidation ledger event.
3. Fixture timestamp continuity, Last/Mark pairing and source provenance.

Declared test assumptions:
- Bybit V5 BTCUSDT USDT linear perpetual, Isolated Margin, One-Way.
- Scenario leverage: 10x SHORT and 12x LONG; position quantity 0.010 BTC.
- Test instrument filters and two Risk Limit tiers are deterministic test fixtures, not a versioned historical metadata snapshot.
- Taker fee assumption: 0.001; modeled spread and impact: zero for these regression vectors.
- Protective exit participation: 0.000001 of each candle's Last Price base volume, carry policy, maximum three candles.
- Funding history supplies the rate but not the exact settlement Mark Price in this bundle. The tests use the Mark Price 15m candle open at the settlement timestamp as an explicit proxy; the resulting funding cashflow is not tick-exact.
- OHLC does not reveal intrabar path. Liquidation is evaluated on Mark Price low/high; execution and protective fills use the documented Last Price OHLC proxies. Modeled bankruptcy takeover is not a real exchange fill.

The protective-exit replay tracks processed funding event IDs so a settlement at a candle boundary is not posted again by the following candle. This is covered by the real-history scenario. GitHub Actions on PR head `d73e072f782fa39ab410aee23ec88205716bb2a6` passed both Python workflows: Python unit tests **515 passed** and full Python tests **515 passed**. Tests ran in CI; no local pytest run is claimed. PR #1 was subsequently merged into `main` on 2026-12-05; merge commit `fb742a8105dc93f56b33ad02b032a48792af4313`. Stage 8.5 is therefore integrated into `main`. The legacy float-based `engine.py` is not replaced and no live order execution is added. Stage 8.6 — unified lifecycle integration — remains the next unimplemented gate.


## Stage 8.6 — unified lifecycle integration (closed 2026-12-05)

**Integration:** PR #3 merged into `main`; merge commit
`10ddbcff685a972d64f4e323af9b94807d37678d`.

**Implementation:** `src/backtesting/lifecycle_simulation.py` exposes
`run_unified_lifecycle_simulation(...)`. One event loop composes next-candle
partial entry fills, Mark Price risk/liquidation checks, protective SL/TP
arbitration and partial exits, isolated liquidation IOC reduction and
Bankruptcy Price takeover, explicit funding settlements, and Decimal ledger
replay. Stage 8.5 real-history SHORT and LONG regression scenarios are routed
through the unified runner. Optional validated 1m data refines event ordering
only; fill prices, volume participation and `max_candles` remain on the
parent interval.

**Model scope and limitations:** Bybit V5 BTCUSDT USDT linear perpetual,
Isolated Margin, One-Way. Mark Price is used for margin/liquidation and Last
Price for simulated fills. Funding is supplied as explicit events. OHLC
cannot reconstruct tick-level chronology; 1m refinement is still candle
resolution. Bankruptcy takeover is a modeled ledger settlement, not actual
matching-engine execution. No Cross Margin, Hedge Mode, private account state,
or live orders are included. The legacy float-based `engine.py` remains.

**Post-merge verification on 2026-12-05**, exact main commit
`10ddbcff685a972d64f4e323af9b94807d37678d`:
- GitHub Actions `build`: success.
- GitHub Actions `test`: success.
- GitHub Actions `unit-tests`: success.
- GitHub Pages `deploy`: success.
- Build-status reporting job: success.

Both Python workflows on the PR implementation history reported 548 tests
passing each; post-merge workflows completed successfully on the merge
commit. Tests ran in GitHub Actions. No local pytest run is claimed.

**Next gate:** Stage 9 — strategy research, beginning with falsifiable
hypotheses, LONG/SHORT/NO_TRADE decisions, chronological train/validation/
test splits, walk-forward analysis, and net expectancy after fees, funding
and slippage plus drawdown. Stage 8.6 completion does not establish strategy
profitability or readiness for paper/live execution.


## Bybit BTCUSDT metadata snapshots — refreshed capture (2026-12-05 20:47 UTC)

Two successful user-supplied Bybit V5 public API responses were archived under
`docs/futures-core/bybit-snapshots/2026-12-05/`:

- `instrument-info.json`: `GET /v5/market/instruments-info?category=linear&symbol=BTCUSDT`,
  exchange timestamp `1796503643959` = `2026-12-05T20:47:23.959Z`, one BTCUSDT
  LinearPerpetual instrument row, `retCode=0`.
- `risk-limit.json`: `GET /v5/market/risk-limit?category=linear&symbol=BTCUSDT`,
  exchange timestamp `1796503664672` = `2026-12-05T20:47:44.672Z`, 35 BTCUSDT
  Risk Limit tiers, `retCode=0`, empty `nextPageCursor`.
- `manifest.json` records endpoint, exchange timestamps, row counts, source-capture
  caveat, limitations, and SHA-256 hashes of both stored JSON files.

SHA-256 (stored UTF-8 JSON files):

| File | SHA-256 |
|---|---|
| `instrument-info.json` | `1c5cc3081a2b80c642121eb6234ce91da3571fdeeb761796cd8915b4b4bf26db` |
| `risk-limit.json` | `419d50c4052975fb6346862c57a59e012af8a60f06f44348ed7f917b3878f2d7` |

The files are reconstructed from the JSON values pasted by the user and
pretty-serialized for storage. Therefore, these hashes identify the repository
artifacts, **not** byte-for-byte original HTTP response bodies. The user-supplied
responses report success from the official public Bybit V5 endpoints; this
capture was not independently re-fetched by the repository runner.

**Current values only:** Instrument Info reports `tickSize=0.10`,
`qtyStep=0.001`, `minOrderQty=0.001`, `minNotionalValue=5`,
`maxLeverage=150.00`, and `fundingInterval=480` minutes. The Risk Limit response
contains 35 tiers from 300,000 to 1,200,000,000 USDT. These snapshots do not
prove that filters, funding interval, tier thresholds, MMR, IMR, or deductions
were unchanged over the preceding 365 days. In particular, the current
8-hour funding interval cannot establish the historical funding schedule.

The existing parser contract remains unchanged: Bybit IM/MM rates are already
fractional values; the empty `mmDeduction` is accepted only for the lowest tier
and normalized to zero by the parser. The snapshots are evidence artifacts,
not a claim that the historical parameter history has been reconstructed.


### 365-day bundle manifest integration (2026-12-05)

The refreshed Instrument Info and Risk Limit JSON snapshots were also added to
the user's 365-day historical ZIP. The archive's top-level
`BTCUSDT_historical_bundle_manifest.json` now references both snapshot files,
their endpoints, exchange timestamps, record counts, SHA-256 values, and the
historical-coverage limitations. The updated archive is
`BTCUSDT_historical_bundle_with_metadata.zip`; SHA-256:
`0ab415a9bb31f59cbfca931159e3bf812af8070d13cd859d05932f8b1669978e`.

The updated archive was re-opened and checked: all five original CSV hashes
still match their dataset manifests; 15m/1h Last and Mark grids are strictly
ascending and gap-free at 35,040/8,760 rows; Last/Mark timestamps align at
both intervals; 1h OHLC (and Last Price volumes) match aggregation of four
15m bars numerically using Decimal; Funding contains 1,095 strictly ascending
events with 8-hour spacing in this observed sample. Both metadata JSON hashes
match the top-level bundle manifest. These checks validate internal package
consistency and the supplied data's structural properties; they do not
cryptographically authenticate the original exchange HTTP responses.

**Stage 9.0 remains open:** the 365-day five-series bundle passes the
structural and integrity checks, but the next data gate is the 24-month
extension. Historical changes to funding interval and Risk Limit tiers remain
unproven; current metadata snapshots must not be projected backward.


## Stage 9.3 — approved baseline specification (2026-12-06)

The user approved the experiment package: 10,000 USDT initial capital; 0.5% equity risk budget per trade; 2x maximum leverage; Isolated / One-Way; 0.055% taker fee per entry/exit; 1 bp spread and 1 bp impact per execution; +50% spread/impact stress; explicit historical funding events with Mark Price 15m Open at the exact event timestamp; 1,000 Random Entry paths with seed 20261206. These assumptions and the full control definitions are frozen in [the Stage 9.3 specification](stage-9.3-baseline-spec.md). The fee is not account-specific; spread/impact are scenario assumptions, not measured order-book history. Historical funding interval and Risk Limit changes remain unverified. Stage 9.3 remains OPEN pending implementation, tests, and committed reproducible outputs. No H1 strategy implementation or performance backtest is permitted yet.


### Stage 9.3 Random Entry chronology guard

A review of the frozen SplitMix64/Fisher-Yates scheduler identified a
chronology requirement at the runner boundary: the shuffled permutation is
not itself market-time ordered. Every examined candidate, including one
rejected by stop geometry or risk validation, must advance the chronological
floor. The next candidate must be strictly later than both the previous
processed candidate and the previous trade's exit-candle open. The scheduler
helper now accepts both bounds and has a regression test for backward-time
selection. The integrated 1,000-path runner remains pending; this correction
does not close Random Entry or Stage 9.3.


### Stage 9.3 — execution assumptions frozen (v1)

The user authorized selecting explicit research assumptions on 2026-12-06.
Implemented immutable configuration in `src/backtesting/stage_9_3_execution.py`:

- Entry participation: 5% of each Last Price candle base volume.
- Protective-exit participation: 10%.
- Liquidation IOC participation: 10%.
- Partial fills: carry, maximum 3 candles.
- Base per-fill costs: taker fee 0.055%, spread 1 bp, fixed impact 1 bp.
- Stress per-fill costs: spread 1.5 bp and fixed impact 1.5 bp.
- End-of-data convention: synthetic full close at final closed Last Price
  candle close, full remaining quantity (no candle-volume cap), adverse spread
  and impact plus taker fee. This is terminal accounting, not an executable
  liquidity claim.

The configuration factory and invalid-override cases have deterministic unit
tests. These settings are uncalibrated scenario assumptions, not historical
order-book measurements. The unified lifecycle runner still needs dynamic
2R target calculation from actual average entry fills and explicit terminal
close settlement. Random Entry remains unexecuted and Stage 9.3 remains open.


### Stage 9.3 lifecycle integration checkpoint — dynamic 2R and terminal close

The unified runner in `src/backtesting/lifecycle_simulation.py` now supports
`take_profit_r_multiple` as a positive Decimal. When enabled, static Take
Profit is forbidden; the target is derived from the current actual
weighted-average entry fill and configured Stop Loss, rounded to tickSize
without reducing the target's protective relationship. The target is refreshed
after each partial entry fill. If actual fills make the stop non-protective,
the run fails closed. Stage 9.3 uses 2R.

At data exhaustion, callers may explicitly opt into `close_at_end=True`.
The Stage 9.3 harness must enable it; legacy callers retain `open_at_end`
semantics by default. When enabled, any remaining position is synthetically
closed in the same ledger at the last closed Last Price candle close, with
adverse spread, fixed impact, taker fee, and tick rounding. The event
timestamp is dataset end + 1 ms, after any funding settlement exactly at the
exclusive dataset end.
The returned `terminal_close_fill` exposes the quantity, reference, execution
price, fee and cost components. This is terminal accounting only, not a
claim of available real-market liquidity.

Added LONG/SHORT, partial-entry weighted-average, invalid-stop, static/dynamic
configuration conflict, and terminal adverse-cost regression coverage.
Random Entry has not yet been integrated or run; Stage 9.3 remains open.


### Stage 9.3 Random Entry sample-selection correction

User approved on 2026-12-06 exactly 1,000 unique candidate timestamps per
path. The prior full-permutation-then-chronological-floor method was rejected:
it biased selected timestamps toward record highs in the permutation and did
not produce a uniform chronological sample.

src/backtesting/random_entry.py now uses partial Fisher-Yates sampling
without replacement from the entire frozen eligible timestamp universe,
then sorts the 1,000 selected timestamps chronologically. Each path derives
its own deterministic SplitMix64-v1 seed. The RNG state after sampling is
retained for balanced LONG/SHORT side draws. The plan records both the
candidate-universe SHA-256 and selected-timestamp SHA-256.

This closes only the timestamp-selection primitive. The integrated
1,000-path lifecycle runner has not yet been implemented or executed.
Stage 9.3 remains open and H1 remains blocked.


### Stage 9.3 — Random Entry lifecycle integration

The corrected sample design is implemented in
`src/backtesting/random_entry.py`: partial Fisher-Yates samples exactly
1,000 unique timestamps without replacement from the 70,079 eligible signal
candle opens; each sample is sorted chronologically. Samples are independent
between paths and may overlap across different paths. SplitMix64-v1 state
continues from sampling into balanced LONG/SHORT assignment.

`src/backtesting/random_entry_baselines.py` integrates the sampled
candidates with the unified Decimal lifecycle. It applies the approved
0.5%-equity stop-distance risk budget, 2x notional cap, Isolated/One-Way
ledger, 2R from actual average fills, partial fills, explicit historical
funding, Mark Price liquidation, adverse fees/spread/fixed impact, and
synthetic terminal close. Candidates skipped due to an open-position/exit
candle overlap are explicitly recorded. Market orders are capped by the
frozen instrument `max_market_order_qty`.

The baseline CLI now produces a v2 summary report and a deterministic gzip
JSON file containing full path-level details. GitHub Actions timeout is
120 minutes and commits both artifacts after the run. Python tests passed on
implementation commit `ebb523adf16fac9d680222b6a1ffb23b13755e94`; the
full 1,000 × 1,000 reference-data run is pending and no performance conclusion
has been produced. Stage 9.3 remains open; H1 remains blocked.


The lifecycle now terminates an unfilled flat entry at the configured order
expiry/cancellation boundary rather than scanning the remainder of the
historical series. This prevents a later candidate from following future
market snapshots consumed by an already inactive order. Validated funding
series are windowed by binary search without re-copying/revalidating all
2,190 events for every simulated trade. Random Entry path metrics include
partial-entry trades and maximum drawdown duration.


### Stage 9.3 Random Entry full-run result — INCOMPLETE

The first frozen-reference run was executed by GitHub Actions and committed
in `research-results/baselines/stage-9.3-control-baselines.v2.json`.
It used dataset
`BYBIT_BTCUSDT_LINEAR_730D_2024-12-06_2026-12-06_V1`, archive SHA-256
`8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf`,
70,079 eligible candidate timestamps, 1,000 unique sampled timestamps per
path, 1,000 paths, and master seed 20261206.

Result: `RANDOM_ENTRY.status=INCOMPLETE`, 0/1,000 paths completed and
1,000/1,000 paths failed. Each path completed a varying number of trades
before encountering an ambiguous funding/exit event. The recurring failures
are:
- funding settlement and intrabar protective exit share a candle;
- fill and funding settlement share an exact timestamp.

The lifecycle intentionally fails closed rather than inventing event order.
The path-level artifact is
`research-results/baselines/stage-9.3-random-entry-paths.v1.json.gz`,
SHA-256
`e3f20cdee00c8bfc773f686bb89529010ed378496f7db20b6ad32411b95dd4d1`.
The report's aggregate Random Entry distributions are null because no path
completed. Partial per-path PnL is diagnostic only and must not be interpreted
as Random Entry expectancy or performance.

At the time of this first run, the funding-boundary ordering convention
had not yet been approved. The following section records the subsequent
approval and implementation. Events strictly inside a 15m candle remain
fail-closed unless finer chronology is supplied. The failed run remains
historical diagnostic evidence only; it is not a performance result.


### Stage 9.3 — exact Mark Price boundary order regression

Review found that the first supplied candle's boundary funding event was
being appended after its Mark Price open observation, unlike the approved
boundary contract. The lifecycle event loop now posts funding at the first
supplied open before recording that candle's Mark Price open. For subsequent
candles, the preceding candle still posts its Mark Price close and then
funding; the next iteration records the Mark Price open and then any fills.

Regression tests assert both first-window and normal boundary order:
`prior Mark Price close < funding < next Mark Price open < entry fill`,
and confirm that the funding settlement Mark Price equals the next candle's
Mark Price open from the frozen source.

Implementation commit: `ec4a6ad8a8659cb4419add5a645041b18aa5f9b2`.
Latest test commit: `128e080b9e398165e41e741bf72a6fa8cb402832`.
GitHub Actions: Python tests **624 passed**; Python unit tests **624 passed**;
Pages build/deploy **success**. No local pytest run is claimed.

The full 1,000-path × 1,000-candidate frozen-dataset Random Entry rerun on
the implementation commit remains in progress; no aggregate performance
conclusion is available yet.


### Stage 9.3 — user-approved funding boundary convention

The user approved the proposed deterministic convention on 2026-12-06.
For every explicit frozen funding event whose timestamp aligns to a 15m
boundary T, the lifecycle order is:

1. Finish the preceding candle's modeled intrabar events and append its
   Mark Price close observation.
2. Apply the funding settlement to the remaining pre-boundary position,
   using the event's exact Mark Price settlement value.
3. Append the next candle's Mark Price open observation.
4. Process next-candle entry fills and any liquidation checks/settlements at T.

A new position filled after funding at T is excluded from that funding
cashflow. If a per-trade lifecycle slice begins at T, the caller must supply
the actual preceding signal candle Mark Price close. The lifecycle records
that close first, then funding, then the first supplied Mark Price open and
any fill. Missing preceding-close data fails closed. Duplicate processing
of a boundary event on the following loop iteration is prevented by event ID.
Funding timestamps strictly inside a 15m candle remain fail-closed.

This is an explicit research-model assumption. It does not claim that Bybit's
private matching or funding engine has been historically verified to follow
this exact event sequence. The funding Mark Price comes from the frozen
Mark Price 15m Open at the exact event timestamp; no nearest-candle
substitution is permitted.

Implementation: `src/backtesting/lifecycle_simulation.py` and the ledger's
same-timestamp funding-before-fill/liquidation-settlement invariant.
For a lifecycle slice that starts at a funding boundary, the caller must
provide the actual preceding signal candle Mark Price close; otherwise the
simulation fails closed. Random Entry passes
`paired[signal_index].mark_price.close` from the frozen paired dataset.
Regression coverage includes prior-close < funding < next-open < entry fill,
first-open funding with explicit prior close, missing-prior-close rejection,
funding after a same-candle protective exit or liquidation, and exact
settlement Mark Price propagation.

Lifecycle implementation commit:
`b67289356585f7ebf0f1ccebc11ed0d0675ddd6d`.
Random Entry caller integration commit:
`9a97ecf5b6bbeb34f605efa6c7de75f8be515734`.
Latest verified test commit:
`c609a5f316b28667f43673e357210cfd01139ac6`; Python tests and Python unit
tests both passed (**625 tests each**). Pages build was cancelled by workflow
concurrency; no frontend files changed. Local pytest was not run.

The rerun completed in GitHub Actions run `47628485151` against simulation
code revision `9a97ecf5b6bbeb34f605efa6c7de75f8be515734`. The calculation
step and artifact upload succeeded; the final workflow step failed because
the script attempted to commit the 158,628,607-byte gzip path archive through
the GitHub Contents API, which returned HTTP 504. The compact v2 JSON report
was committed successfully before that failure.

### Stage 9.3 Random Entry full-run result — completed, reproducibility pending

Frozen reference: `BYBIT_BTCUSDT_LINEAR_730D_2024-12-06_2026-12-06_V1`,
archive SHA-256
`8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf`.
Simulation code revision:
`9a97ecf5b6bbeb34f605efa6c7de75f8be515734`.
Candidate universe: 70,079 aligned eligible timestamps; 1,000 independent
paths; 1,000 unique sampled timestamps per path; SplitMix64-v1 master seed
20261206.

All 1,000 paths completed; 0 paths failed. Across paths:
- Mean completed trades: 949.837 (median 950; range 905–970).
- Mean final equity: 695.0139901771 USDT (median 686.3715219420 USDT).
- Mean net return: −93.0498600982% (median −93.1362847806%).
- Mean maximum drawdown: 93.1181680621% (median 93.2029332459%).
- Mean net expectancy: −9.7970540845 USDT per completed trade.
- Mean fees: 6,688.4879858941 USDT per path.
- Mean spread cost: 1,216.0887261761 USDT per path.
- Mean fixed-impact cost: 1,216.0887261761 USDT per path.
- Mean funding cashflow: −1.5852259288 USDT per path.

Detailed path/event data is in the gzip JSON artifact
`stage-9.3-random-entry-paths.v1.json.gz`, 158,628,607 bytes, SHA-256
`ae9765f1e9b80e45c832c1e41f7badb709372008eedb541e2ebfa4b5ed6d37a3`.
The artifact is GitHub Actions artifact ID `15981329680`, run
`47628485151`, expires 2027-03-06 (90-day retention). Its gzip integrity
check passed and the compressed-file SHA-256 matches the report's
`path_details_artifact.sha256`. Decompressed JSON size is 1,499,342,147
bytes. The report also stores per-path summary metrics; the detailed
event-level archive is not committed to Git.

The aggregate result is strongly negative under the frozen assumptions.
This is the expected control role of Random Entry, not a result for H1.
It does not prove that every possible random strategy loses, nor does it
establish an H1 result. No parameters or acceptance thresholds were changed.
Stage 9.3 remains OPEN pending a deterministic repeat with the same
simulation-code revision and a final artifact/report integrity audit; H1 and
Stage 9.4 remain blocked.


## Stage 9.3 — incremental ledger performance correction (2026-12-06)

Run #39 (47638690904) was cancelled. Inspection of run #38 confirmed that its job ended at the configured 120-minute timeout while calculating the controls; this was a runtime limit, not a market-data or strategy result.

The bottleneck was repeated full-history ledger replay and repeated full snapshot-invariant scans inside the lifecycle candle loop. The correction introduces LedgerReplaySession, which applies each new event once, retains the current Decimal state and latest snapshot, and checks only newly created snapshots on refresh. The lifecycle creates its final immutable LedgerResult once at completion. The original batch replay_ledger() remains unchanged and is used as an independent oracle in exact result-comparison tests. Duplicate IDs, timestamp monotonicity, funding-first boundary order, liquidation-IOC ordering and settlement rules remain enforced.

Implementation commits: 10bbc5b5427efc38242f8e9bb703acd9c942d659 (initial integration) and ab62f760147268165ca4a290ee67f2c435fd83be (corrected event-field mapping after the first CI run exposed a syntax error).

Corrected implementation verification: Python unit tests 630 passed in 5.50s; Python tests 630 passed in 4.86s. Run #40 failed immediately on the initial commit's syntax error; it did not produce a control result. The corrected commit passed both test workflows. No local pytest run was possible because this environment could not resolve github.com for a local clone.

The workflow now fingerprints the complete backtesting/research source directories rather than a short list that omitted ledger.py and other financial-model dependencies. The deterministic output guard compares the frozen archive, configuration and compressed path-output SHA-256 values; the exact current code revision remains recorded in the report. The next 1,000-path repeat is required before Stage 9.3 can close. No speedup percentage is claimed until its end-to-end runtime is measured.


### Stage 9.3 — run #41 checksum mismatch diagnosis

Run #41 (`47651586261`) completed all 1,000 Random Entry paths in
approximately 11m37s with zero path failures. Frozen archive SHA-256 and
Random Entry configuration SHA-256 matched the initial reference. The
workflow failed only because the raw compressed path archive hash changed.

The original run #37 artifact (`15981329680`) was downloaded. A streaming
canonicalization pass over all 1,000 path objects removed only the repeated
`code_revision` field and retained every other key/value, including selected
timestamps, candidate decisions, trades, event/fill details and financial
metrics. The resulting semantic SHA-256 is
`ee0f5d83455183238fbc803b6cf33e5bdf57522ab8ee50550a3436f1ab08bc73`.

The code writes `code_revision` into each path record, so the intentional
Ledger refactor necessarily changes the raw gzip bytes even if all economic
outputs are identical. This explains the observed mismatch but does not
establish equivalence for run #41 because its artifact was not uploaded.
The repeat workflow now compares the semantic checksum, while preserving
and reporting the raw compressed SHA-256 for artifact integrity. Next full
run must pass this gate, upload its artifact, and undergo independent
gzip and content verification. Stage 9.3 remains OPEN; Stage 9.4 remains
blocked.


## Stage 9.3 — formal closure (2026-12-06)

Stage 9.3 is **CLOSED** after GitHub Actions run #42
(`47653799523`) completed successfully. The run calculated all three
controls on frozen dataset
`BYBIT_BTCUSDT_LINEAR_730D_2024-12-06_2026-12-06_V1`, with 1,000/1,000
Random Entry paths completed and zero failures.

The original run #37 and repeat run #42 detailed artifacts were downloaded.
Both ZIP and gzip integrity checks passed. The run #42 raw path gzip is
158,624,403 bytes with SHA-256
`902d6ccb4b5781769ff91517884c82e27d92d5c3f705a2ab6970b508c9e92edd`.
The GitHub Actions artifact is ID `15990147388`, expires 2027-03-06.
Its raw hash matches the report metadata.

The initial raw-hash mismatch in run #41 was a provenance-only difference:
every path contains `code_revision`, and the intentional Ledger refactor
changed that revision. We did not weaken the comparison by dropping any
financial or event data. Instead, a versioned semantic checksum excludes
only this provenance field and retains every other ordered path field.
Independent streaming recomputation over all 1,000 old and new path objects
produced the same SHA-256:
`ee0f5d83455183238fbc803b6cf33e5bdf57522ab8ee50550a3436f1ab08bc73`.
A recursive comparison of the two summary reports found exactly six
differences: report-level code revision, Random Entry code revision, raw
gzip SHA, raw gzip size, and the two newly added semantic-checksum metadata
fields. NO_TRADE, Buy & Hold, all Random Entry aggregates, and all path-level
trading decisions, fills, events and financial metrics are identical.

Run #42 simulation code revision:
`d4c04a4e7ea58d7da7890245f764c91908683ef3`. Frozen archive SHA-256:
`8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf`.
Random Entry config SHA-256:
`6cac3839766a886aa8a191de3ea2f4afea983fc34aa20e48b7e5798be87afdd7`.
Semantic path SHA-256:
`ee0f5d83455183238fbc803b6cf33e5bdf57522ab8ee50550a3436f1ab08bc73`.

Results remain descriptive controls, not evidence of H1 profitability.
Random Entry mean net return was −93.0498600982%, mean maximum drawdown
93.1181680621%, and mean net expectancy −9.7970540845 USDT per completed
trade. Buy & Hold is unleveraged spot-like exposure and is not directly
comparable to leveraged perpetual controls. Existing limitations concerning
historical funding interval, historical Risk Limit tiers, account-specific
fees, and unmeasured spread/impact remain unchanged.

The first test run on calculation revision d4c04a4 failed one regression
because the test fixture used a shallow copy and shared its nested metrics.
The fixture was isolated in test-only commit
`b0194c384275f454cef001ea8709f3a862492a5e`; no simulation code changed.
On that commit, Python tests passed 632/632, Python unit tests passed 632/632,
and Pages build/deployment succeeded (runs 47653874932, 47653874964 and
47653874421). The full baseline calculation step took approximately 13m43s.

The experiment plan was frozen by explicit user approval on 2026-12-06 in
`stage-9-research-protocol.md` v0.2.0: Train
`[2024-12-06T00:00:00Z, 2025-12-06T00:00:00Z)` (365 days), Validation
`[2025-12-06T00:00:00Z, 2026-06-06T00:00:00Z)` (182 days), and Test
`[2026-06-06T00:00:00Z, 2026-12-06T00:00:00Z)` (183 days); six consecutive
monthly expanding-history validation folds; seven-calendar-day Moving Block
Bootstrap, 10,000 replications, seed `20261206`, percentile 95% interval.
Train is causal indicator history only; H1 has no fitted parameters. The final
Test remains unopened until H1 implementation and validation decisions are
frozen. Stage 9.4 is now unblocked for implementation and must enforce signal
at candle N close and earliest execution at candle N+1 open, with no-lookahead
regression tests. No performance conclusion is yet available.


## Historical checkpoint: Stage 9.4 H1 lifecycle integration (superseded by the Validation result below)

Implemented `src/backtesting/h1_strategy.py` with the approved H1 EMA20/EMA50 definitions:

- Decimal-only EMA with the approved SMA seed and recursive alpha.
- Strict BTCUSDT 15m/1h series validation, including aligned continuous timestamps.
- 15m LONG/SHORT pullback-recapture conditions from the approved H1 specification.
- Hourly context is selected by completed 1h close timestamp; a still-open 1h candle is excluded.
- Explicit `NO_TRADE` outcomes for incomplete warm-up/context, an already-open position, and no qualifying setup.
- Decision timestamp is the 15m candle close; the source 15m candle-open timestamp is retained for the next-candle lifecycle contract.

Regression coverage is in `tests/test_h1_strategy.py`: EMA seed/reference vector, LONG/SHORT signals, hourly-close boundary, open-position veto, future-candle mutation, and malformed/gapped data. GitHub Actions on commit `fff5ed804755bf3b8e3d4e730b35dd4fe0458e8e`: Python tests **640 passed**; Python unit tests **success**. The first run exposed two incorrect test expectations about the latest closed hourly candle and the no-lookahead fixture; those test defects were corrected and the final run passed.

Implemented after the initial signal checkpoint:
 
 - `src/backtesting/risk_sizing.py` centralizes adverse-entry tick rounding, 0.5%-equity stop-distance quantity, 2x leverage cap, quantity/notional filters, and current Risk Limit tier validation. `random_entry_baselines.py` now calls the same function, removing duplicate sizing formulas while preserving the frozen Stage 9.3 assumptions.
 - `src/backtesting/h1_backtest.py` evaluates H1 only inside the frozen Validation interval, retains Train solely as indicator context, sizes the proposed order, and calls `run_unified_lifecycle_simulation(...)` with the frozen execution/funding assumptions. It refuses any range outside Validation, so this runner cannot open the untouched final Test.
 - The runner records decisions/rejections, fills, fees, spread, impact, funding, ledger net PnL, drawdown, and daily trade-closure attribution. The daily closure attribution is explicitly descriptive and is **not** the approved bootstrap input.
 - `tests/test_risk_sizing.py` covers LONG/SHORT hand-calculated vectors, adverse tick rounding, leverage cap, risk-tier leverage veto, invalid stop tick and missing tiers. `tests/test_h1_backtest.py` covers end-to-end synthetic lifecycle, close-N/open-N+1 timing, ledger equity reconciliation, and rejection of final-Test dates.
 
 GitHub Actions on commit `29d841c75051de6413ab224ff124b632caf9d5f9`: Python tests **647 passed**; Python unit tests **647 passed**. A subsequent change only clarified the daily attribution field name and its non-bootstrap status; CI for the latest commit is pending.
 
 **Historical checkpoint only — superseded:** full corrected Validation v2 and six walk-forward folds are now complete; H1 v1 is rejected on Validation. The final Test remains closed. Current Risk Limit and historical funding-interval limitations remain unchanged.



## Historical Stage 9.4–9.6 — H1 Validation v1 result (superseded)

The initial H1 v1 run evaluated Validation [2025-12-06T00:00:00Z, 2026-06-06T00:00:00Z) and six pre-registered monthly walk-forward folds, but it included the Funding event at the exclusive end boundary. Its metrics below are preserved for audit only and are not decision-grade. Full machine-readable report: research-results/validation/stage-9.4-h1-validation-v1.json; catalogue disposition: research-results/hypotheses/H1-v1.json.

- Calculation source revision: 9a213d13d8705fd5a36453d8be85e111bcb0bf48.
- H1 config SHA-256: 3437282a4f7e56fd896726202bdf8f6b0197864ebad63a3556d19fd95bd05c34.
- Frozen archive SHA-256: 8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf.
- 559 completed trades; final equity 2,686.9821 USDT from 10,000 USDT; net return −73.1302%; net expectancy −13.0823 USDT/trade.
- Net profit factor 0.4205; maximum drawdown 74.0628%.
- Fees 5,294.9592 USDT; spread 962.7199 USDT; impact 962.7199 USDT; funding cashflow −2.1606 USDT; zero liquidations.
- All six monthly folds had negative net expectancy; 0/6 positive against the frozen 5/6 requirement.
- Full Validation was repeated byte-for-byte; Stage 9.4 workflow run #5 (47662822961) succeeded and retained artifact ID 15993308108 until 2027-03-06.
- Python tests and Python unit tests each passed 650 tests on commit 2c590d94a6a5c56b7ca4e1ec7472343ce928e529; Pages deployment succeeded on the report commit.

**Superseded disposition: do not classify H1 v1 from these metrics.** Corrected half-open Validation v2 is decision-grade and H1 v1 is rejected on its negative expectancy and 0/6 positive folds. The final Test [2026-06-06, 2026-12-06) remains unopened. No H1 tuning, cost-stress sweep, or final-Test bootstrap was performed.

### Stage 9.3 shared risk-sizing refactor verification — historical result

The shared `risk_sizing.py` module replaced duplicated sizing logic in Random
Entry and H1. Full Stage 9.3 workflow run #52 (`47662251792`) completed all
controls and passed the deterministic semantic checksum gate: archive SHA,
config SHA and semantic path SHA matched the frozen reference; 1,000/1,000
paths completed, zero failures. This verifies the shared risk-sizing refactor
at that run's code revision.

It does **not** verify the later dynamic-stop lifecycle changes. The currently
committed baseline report records calculation `code_revision`
`be4ec11fb1770a6cd2fc2d30d5ac573635faaafb`, created at 16:10 UTC. The dynamic
protective-stop and stop-distance sizing changes were committed later
(`8ec1bf53956e21c23a58045520815d99a5f2b6b1` at 16:22 UTC and
`aa8bae7b415c6f35a7eb46b222a46998ab6ba501` at 16:23 UTC). The existing
1,000/1,000 result and semantic hash therefore cannot be cited as a
post-dynamic-stop regression.

Post-change Stage 9.3 reruns are still pending: run `47673337441` is in
progress; redundant run `47674664972` was cancelled by the workflow concurrency group. The post-change gate passes
only after a report generated from a code revision after those changes
completes with the approved semantic path SHA
`ee0f5d83455183238fbc803b6cf33e5bdf57522ab8ee50550a3436f1ab08bc73`.



## Stage 9.4 — Validation v1 superseded by exclusive Funding boundary audit (2026-12-06)

A post-run audit of H1 Validation v1 found that the runner passed the full frozen Funding event series into each subrange. The unified lifecycle includes events through the final candle close timestamp, so the v1 Validation calculation charged Funding event 1780704000000 (2026-06-06T00:00:00Z), exactly the exclusive Validation/Test boundary. The last synthetic terminal trade records this event ID. This is Test-boundary information and invalidates v1 as a decision-grade Validation result.

The v1 report is retained but superseded. The catalogue now records the final REJECTED_ON_VALIDATION disposition from corrected v2; v1 metrics are not used for that decision.

Correction in src/backtesting/h1_backtest.py: construct the validated Funding series only from events with timestamp_ms strictly less than evaluation_end_ms. Funding at evaluation_start remains eligible and is processed before a fill at that boundary. Funding at a monthly fold end or Validation end is excluded from that half-open fold/window. The execution-policy identifier was versioned; tests/test_h1_backtest.py now asserts that an event exactly at evaluation_end_ms is not passed to the lifecycle.

Corrected report: research-results/validation/stage-9.4-h1-validation-v2.json. The complete Validation and six folds were repeated byte-for-byte successfully; corrected metrics and rejection decision are recorded in the later v2 audit section. Final Test remains unopened. Stage 9.3 Random Entry semantic rerun is still pending.



## Stage 9.4–9.6 — corrected half-open H1 Validation v2 (2026-12-06)

The corrected report research-results/validation/stage-9.4-h1-validation-v2.json is the canonical Validation result. The v1 report is retained but superseded because it included the Funding event at the exclusive Validation/Test boundary.

- Calculation source revision: ec4bfa81a04f5b2649444793ddb70946650977f5.
- H1 config SHA-256: ea6031a0116b4c355eeb7684f4723ade562e3986432c8e3c377e081db83d861a.
- Frozen archive SHA-256: 8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf.
- 559 completed trades; final equity 2,686.9229 USDT; net return −73.1308%; net expectancy −13.0824 USDT/trade.
- Net profit factor 0.4205; maximum drawdown 74.0628%.
- Fees 5,294.9592 USDT; spread 962.7199 USDT; impact 962.7199 USDT; funding cashflow −2.2199 USDT; zero liquidations.
- Walk-forward expectancy negative in all six folds: −28.1388, −14.8754, −24.4947, −16.8221, −27.9205, −14.4396 USDT/trade. Positive folds 0/6; required 5/6.
- Workflow run #8 (47663720585) repeated full Validation and all six folds byte-for-byte; artifact ID 15994080297 expires 2027-03-06.
- Python CI after the boundary regression passed on the updated H1 code; see the latest main workflow runs.

**Final disposition: H1 v1 REJECTED ON VALIDATION.** The final Test remains unopened. No parameter tuning, cost-stress sweep or final-Test bootstrap was performed. The Stage 9.3 shared risk-sizing extraction has passed its full semantic rerun (run #52); the exact calculation dependencies are unchanged since that revision. A redundant run #60 remains queued.

## Stage 9.1 / 9.4 — H2 v1 implementation complete, historical evaluation not run (2026-12-06)

H2 v1 is registered and user-approved. Implementation is limited to the frozen specification and synthetic deterministic verification:

- `src/backtesting/h2_strategy.py` computes the 32-prior-candle Donchian high/low and 20-prior-candle mean base volume using `Decimal`; the decision candle is excluded from both windows. LONG/SHORT thresholds are strict Donchian close breakouts, volume ratio >= 1.50, and close-location >= 0.75 / <= 0.25 respectively. Invalid/warm-up/zero-range/zero-prior-volume/open-position cases fail closed as NO_TRADE.
- `src/backtesting/h2_backtest.py` is a Validation-only runner. It inherits the shared Decimal risk sizing, isolated/one-way assumptions, Bybit Mark Price risk checks, Last Price execution, explicit Funding events and unified lifecycle. It rejects ranges outside the frozen Validation interval and filters Funding events at the exclusive evaluation end.
- `tests/test_h2_strategy.py` and `tests/test_h2_backtest.py` cover LONG/SHORT, exact thresholds, strict breakout, volume veto, warm-up, invalid data/gaps, prior-only features, future-candle invariance, next-open entry, lifecycle/ledger reconciliation, deterministic repeat and refusal to access final Test.
- H2 implementation source revision: `fbe15d3569d0864ad339a6d0a6daaf6f1aca50a2`; synthetic test verification revision: `d630823e650f31d08e9df821c97f0ac3d3ab0755`.  The registered configuration SHA-256 remains `687035a88eeb08e443276ea79aa41bba544229787a604257a9f9d70ccaa2d38b`; dataset archive SHA-256 remains `8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf`.
- Latest GitHub Actions run `47668922508` (Python tests) and `47668922524` (Python unit tests) both passed **662 tests** on commit `d630823e650f31d08e9df821c97f0ac3d3ab0755`. No local pytest run is claimed.

**Disposition:** `IMPLEMENTED_NOT_EVALUATED`. No historical H2 dataset run, Validation, walk-forward, cost stress, or final Test has been executed. This implementation evidence is synthetic and establishes neither historical data performance nor profitability. Final Test remains unopened; no optimization, paper, testnet, or live execution is authorized.



## Stage 9.4 — engine consolidation verification update (2026-12-06)

- EMA/ATR signal extraction is separated into `src/backtesting/ema_atr_strategy.py` and emits Decimal `StrategyDecision` values. Stop distance flows through the shared contract to the unified lifecycle; the lifecycle anchors the tick-rounded Stop Loss to actual average entry fill and reanchors it after partial-fill VWAP changes.
- Deterministic signal parity test compares extracted EMA/ATR decisions with legacy trade entries on a fixture containing two crossovers, one while a legacy position is open; it verifies the legacy flat-only suppression gate.
- A separate controlled synthetic one-trade event/ledger parity test compares entry/exit timestamps and prices, quantity, realized PnL, fees, funding and final balance between the legacy engine and Decimal lifecycle. It reuses the legacy-sized quantity and sets fees/funding to zero; it does not compare sizing, costs under stress, Last/Mark divergence or historical portfolio behavior.
- H1 Validation plus six walk-forward folds were rerun after dynamic-stop lifecycle implementation (run `47673109858`); the report was byte-for-byte reproducible and all financial metrics/trade records remained unchanged. H1 remains rejected: 559 trades, expectancy −13.0824 USDT/trade, PF 0.4205, max DD 74.06%, 0/6 positive folds. Final Test remains unopened.
- The committed Stage 9.3 Random Entry report has code revision `be4ec11fb1770a6cd2fc2d30d5ac573635faaafb`, which predates the dynamic-stop lifecycle changes. It is not post-change regression evidence. Post-change Stage 9.3 runs remain pending: `47673337441` is in progress and `47674664972` was cancelled as redundant; do not mark the semantic gate passed until a report from a post-change code revision completes with the approved semantic SHA.
- Parity-test verification commit `4d3df887835226c3026d7d511951d6c14e423a4a`: Python tests and Python unit tests each passed 694 tests (runs `47674034299`, `47674034325`).
- Legacy `engine.py` remains float-based and is retained only as a parity-test reference. The single-dataset CLI and six-dataset CLI now fail closed; the six-dataset Actions workflow is explicitly disabled. Its bundle still lacks paired Mark OHLC and complete Funding/instrument/risk metadata. No Last→Mark substitution, synthetic Mark candles, or historical metadata assumptions are allowed.

**Status:** strategy signal extraction and lifecycle support are implemented and regression-tested; full engine consolidation remains open pending a compatible paired-data contract and explicit migration of remaining legacy callers. H2 remains implemented but not historically evaluated; no H2 Validation or final-Test access occurred.


### Legacy bundle adapter retirement and controlled parity (2026-12-06)

The disabled six-dataset CLI has been reduced to a fail-closed stub. The old Last-only CSV parser and the Funding adapter that sampled a one-minute Mark Price candle as a settlement proxy were removed, along with the HTTP client and legacy-engine imports. The six-dataset Actions workflow remains explicitly disabled. The single-dataset CLI is also a fail-closed stub.

A controlled synthetic one-trade test compares the legacy float engine with the Decimal lifecycle on the same Last OHLC and EMA/ATR decision. A separate synthetic Mark OHLC series is supplied to the lifecycle and happens to equal Last only in this test fixture; it is not historical Mark data. The test covers zero-fee and 0.00055 taker-fee cases, with zero spread, impact and Funding, complete fills and no liquidation. It verifies event timestamps/prices, quantity, realized PnL, fee/funding reconciliation and final balance. Decimal risk sizing matches legacy quantity on the zero-fee vector only. This is not full execution-model parity and does not establish parity under production spread/impact, partial fills, Mark/Last divergence, liquidation, Funding or historical portfolio paths.

CI on commit 221222fbd8ebef82c6688b71d3b9bd31f971e173: Python tests 693 passed (run 47675054118); Python unit tests 693 passed (run 47675054174). Local pytest was not run because the environment could not resolve GitHub for a clone. H2 Validation and final-Test access remain untouched.

At the time this earlier note was written, the post-dynamic-stop Stage 9.3 Random Entry semantic regression was still pending. This is superseded by the completed run 47673337441 recorded in the later verification section below.


### Superseding verification — fee parity and Stage 9.3 semantic repeat (2026-12-06)

The controlled one-trade legacy/lifecycle test now runs two accounting vectors: zero taker fee and 0.00055 taker fee per side. Both use zero spread, zero impact, zero Funding, full fills and no liquidation. The test reconciles entry/exit event timestamps and prices, quantity, gross PnL, fees and final balance. The independent Decimal risk-sizing helper matches legacy quantity on the zero-fee vector; the nonzero-fee vector holds the same legacy quantity fixed to isolate fee posting. This remains a synthetic narrow-scope comparison.

CI on commit d62cc29c5e3afffe5a3a35b48ac5fb94b21df378 passed 694 tests in each Python workflow (runs 47675500773 and 47675500745).

The post-dynamic-stop Stage 9.3 Random Entry semantic regression is now **complete and passed**. Workflow run 47673337441 used code revision 87fbb119ca23513d80ceac9169cd46bc0b2a9b77. All 1,000/1,000 paths completed, zero failed, and semantic SHA-256 exactly matched the frozen approved value ee0f5d83455183238fbc803b6cf33e5bdf57522ab8ee50550a3436f1ab08bc73. The compact report is committed in research-results/baselines/stage-9.3-control-baselines.v2.json; detailed artifact ID 15998617112. This closes the lifecycle-dependency semantic regression gate, not a strategy performance gate.

H1 Validation and six walk-forward folds remain byte-for-byte reproducible after the dynamic-stop lifecycle change (run 47673109858), with the original rejected disposition and financial metrics unchanged. H2 historical Validation and final-Test access remain untouched.

Historical status at the time of this earlier note: full runtime consolidation was still in progress. This is superseded by the completed runtime-boundary audit and disposition in the section below. The legacy float engine's model limitations remain relevant to the parity scope.


### Functional runtime engine consolidation closed (2026-12-06)

The legacy float engine is no longer a runtime execution option:

- src/backtesting/__init__.py no longer exports BacktestConfig, BacktestResult or run_backtest.
- A static audit of all 52 Python modules under src/ and all four Python research tools found no runtime import of src.backtesting.engine. A pytest guard now enforces this boundary.
- The single-dataset and six-dataset CLI entry points fail closed; the six-dataset Actions workflow is disabled. The Last-only parser and one-minute Mark Price Funding proxy adapter were removed from bundle_cli.py.
- H1, H2 and Random Entry continue to use the canonical Decimal lifecycle. engine.py remains only as a direct-import compatibility reference for tests; physical deletion is separately gated.

Python tests and unit tests each passed 696 tests on commit 21077099bb3b8565e1f6f0d7d767ca8a05c9912a (runs 47676444257 and 47676444213). Stage 9.3 post-dynamic-stop semantic repeat passed 1,000/1,000 paths with the approved semantic SHA (run 47673337441). H1 Validation and six folds remain unchanged and rejected; H2 historical Validation and final-Test access remain untouched.

**Disposition:** functional runtime consolidation is complete within the approved Step 0 scope. No claim is made that the legacy float model is historically or financially equivalent to the Decimal lifecycle. Deleting engine.py requires separate explicit approval.


### AST legacy-engine import guard hardening (2026-12-06)

The runtime import-boundary regression check in `tests/test_bundle_cli.py`
now parses Python source with the standard-library AST instead of relying on
a regular expression. It scans Python modules under both `src/` and
`tools/`, excluding only the legacy reference module itself. It rejects
absolute imports, `from src.backtesting import engine`, and resolvable
package-relative imports of `src.backtesting.engine`. Focused detector
cases cover supported import spellings and non-violating imports.

This remains a static-import guard: it does not prove the absence of dynamic
`importlib`, `__import__`, or reflective loading. It also does not establish
financial parity or authorize physical deletion of `engine.py`. The updated guard and the accompanying Bitunix CLI syntax repair passed
697 Python tests and 697 unit tests on PR head
`cc630d6661b05ea2a19c677f2e138676938ce1db` (runs `47677486438` and
`47677486444`). The follow-up remains in draft PR #8; local pytest and the
Bitunix CLI network behavior were not run.


### Source syntax defect found by AST audit (2026-12-06)

The expanded AST scan exposed malformed literal escaped-newline sequences in
`src/market_data/bitunix_history_cli.py`, which made that CLI module invalid
Python syntax. The statement boundaries were restored as actual newlines;
the existing download, quality-split and reporting logic was not otherwise
changed. The guard now reports the offending source path when AST parsing
fails, rather than presenting a syntax error as an import-boundary violation.

The CLI's network behavior was not exercised as part of this source repair.
Both offline CI workflows passed on PR head `cc630d6661b05ea2a19c677f2e138676938ce1db`:
Python tests **697 passed** (run `47677486438`) and Python unit tests
**697 passed** (run `47677486444`). No local pytest run is claimed.


### Additional matched-scope legacy/lifecycle parity vector (2026-12-06)

Added a second controlled one-trade regression that compares the legacy float
engine and Decimal lifecycle with:
- 10 bps adverse execution adjustment on entry and protective exit. In the
  lifecycle fixture this is represented by 10 bps fixed spread; it is an
  arithmetic mapping of the legacy slippage parameter, not a calibrated
  market-spread estimate.
- 0.00055 taker fee per side.
- One positive Funding event exactly at a candle boundary while the position
  remains open. The test verifies the legacy positive funding charge against
  the lifecycle ledger's negative funding cashflow convention.
- Full fills, zero impact, synthetic Mark Price equal to Last Price, and no
  liquidation.

The test compares entry/exit timing and prices, quantity, gross PnL, fees,
funding and final balance within an explicit Decimal tolerance. It does not
establish partial-fill, impact, Mark/Last-divergence, liquidation or
historical-portfolio parity.

Both Python CI workflows passed on commit
`73a34d0e30624a6c1621b785250a12de11f064e6`: Python tests **698 passed**
(run `47678020855`) and Python unit tests **698 passed**
(run `47678020884`). Local pytest was not run.
