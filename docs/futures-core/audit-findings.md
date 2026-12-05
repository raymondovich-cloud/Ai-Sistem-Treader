# Futures Core — Engineering Audit Findings

**Repository:** raymondovich-cloud/Ai-Sistem-Treader  
**Scope reviewed:** Bybit USDT-M linear BTCUSDT research/backtest core  
**Branch:** main  
**Status:** Research simulator. Stage 3 margin, Stage 4 liquidation-price, Stage 5 trigger-detection, Stage 6 partial-fill, and Stage 7 ledger primitives are implemented and tested within their declared scopes; they are not yet integrated as one end-to-end backtest position/account lifecycle.

## Confirmed implementation state

### Market data

- The existing general-purpose Bybit historical Kline downloader handles traded-price (Last Price) candles.
- `src/backtesting/bybit_market_data.py` now contains read-only adapters for:
  - Historical Mark Price Klines via `/v5/market/mark-price-kline`.
  - BTCUSDT instrument metadata via `/v5/market/instruments-info`.
  - BTCUSDT Risk Limit tiers via `/v5/market/risk-limit`.
- `tests/test_bybit_market_data.py` contains mocked tests for basic Mark Price parsing/order, incomplete history rejection, range/symbol validation, instrument filter parsing, risk-tier sorting, percentage normalization, empty tiers, and API error handling.
- These adapters are not yet evidence that Mark Price and metadata are consumed by the backtest engine. The backtest still uses the existing Last Price OHLC input path.
- The current Mark Price adapter returns OHLC only; it does not provide volume, trade events, or tick-level intrabar order.
- Instrument and tier adapters return normalized values but do not yet establish a versioned historical metadata store or effective-time snapshots.

### Backtest and accounting

- The backtest consumes OHLC candles whose timestamps are candle-open times. Its established input path is Last Price OHLC.
- Position sizing caps gross notional using `equity * max_leverage`. This is a notional/leverage ceiling, not a complete initial-margin, maintenance-margin, or liquidation model.
- The engine does not yet integrate Bybit maintenance-margin tiers, `mmDeduction`, isolated wallet balance, extra margin, liquidation fees, or Mark Price-triggered liquidation.
- The trade record contains aggregate entry and exit fills. Partial fills, per-fill timestamps/prices/fees, maker/taker distinctions, rejects, and cancellations are not represented.
- The configured fee is a flat assumption, not a verified account fee tier or an order-type-specific maker/taker model.
- At end of available data, an open position is synthetically closed at the final candle close with configured exit slippage and fee. This is a dataset-boundary convention, not exchange liquidation or a guaranteed executable fill.
- Pending signals that have no following candle are not executed.

### Funding

Funding settlement handling was updated to evaluate events through the candle end. When stop/target exit timing is ambiguous inside the same OHLC candle, adverse funding payments are included conservatively and uncertain favorable credits are suppressed.
Historical funding price remains a one-minute candle-open proxy, not a tick-exact settlement snapshot. Funding rates/history must be verified before decision-grade performance analysis.

## Ordered implementation gates and remaining blockers

The project must progress in this order; an adapter being present does not close an integration gate.

1. **Historical Mark Price:** acquisition and structural quality gate is closed for the supplied 90-day 15m/1h sample. A verified 5m persisted sample is not yet established. Backtester integration remains outstanding.
2. **BTCUSDT instrument metadata:** current V5 snapshot and parser regression tests are present. Metadata must be refreshed and versioned for each reproducible experiment.
3. **Initial and Maintenance Margin:** implemented and tested for the supplied 35-tier BTCUSDT snapshot and declared Isolated + One-Way assumptions. The mode-specific Bybit formula and fee treatment are documented.
4. **Liquidation Price:** implemented and tested for the declared model, including self-consistent tier inference. This is a theoretical estimate, not liquidation execution.
5. **Intrabar liquidation:** standalone Mark Price high/low trigger detector implemented and tested; not integrated into the baseline backtester and does not model liquidation fills.
6. **Partial fills:** standalone Last Price OHLCV execution simulator implemented and tested; Mark Price is paired separately. It is not integrated into the baseline backtester.
7. **Ledger:** standalone event-based Decimal ledger implemented and tested. It consumes Stage 6 fills through an adapter, recalculates IM/MM through Stage 3, and reconciles balance/equity/fees/funding. It is not integrated into the baseline backtester and does not generate liquidation execution.
8. **Comprehensive analytical-core tests:** not complete. Remaining work includes integration of the existing primitives into a single position/account lifecycle, real paired 5m data validation if 5m is selected, event-order and liquidation/stop arbitration tests, and regression tests over verified historical intervals.

Do not describe the baseline `engine.py` as liquidation-aware, margin-accurate, partial-fill-aware, or exchange-execution-accurate; the separate risk, fill, and ledger primitives are not yet integrated into it.

## Accounting invariants

For the current single-fill simulator:
- Each closed trade must satisfy `net_pnl = gross_pnl - fees - funding`.
- Final realized equity must satisfy `final_equity = initial_equity + sum(trade.net_pnl)`.
- Open-position unrealized equity marks are estimates based on Last Price candle data and must not be presented as exchange Mark Price equity.

The event ledger additionally enforces `balance = initial_balance + realized_pnl - fees_paid + funding_cashflow + external_cashflows` and `equity = balance + unrealized_pnl` after every event. Isolated initial margin is tracked as reserved capital and is not posted as a cash expense.

## Safety status

- No private order execution is implemented in the reviewed Python exchange adapters.
- Public Bybit adapters are read-only.
- `enable_live_trading` remains `false` by default and `trading_mode` remains `signals`.
- No live order placement is authorized by this document.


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

The protective-exit replay now tracks processed funding event IDs so a settlement at a candle boundary is not posted again by the following candle. This change is covered by the real-history scenario. GitHub Actions on commit `828861e8e72576124047303e9ce6105114637b53` passed both workflows on 2026-12-05: Python unit tests **515 passed** (run `47556611878`) and full Python tests **515 passed** (run `47556612051`). Tests ran in CI; no local pytest run is claimed. PR #1 remains open and unmerged, so Stage 8.5 is implementation/test-green but its main-branch integration gate is pending. The legacy float-based `engine.py` is not replaced and no live order execution is added.
