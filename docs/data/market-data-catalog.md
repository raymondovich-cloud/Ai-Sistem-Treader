# Market Data Catalog — Bybit USDT-M Linear

**Document version:** 1.0.0  
**Status:** Approved initial collection specification; live endpoint audit is partial  
**Scope:** BTCUSDT, ETHUSDT, SOLUSDT, XRPUSDT, BNBUSDT  
**Exchange:** Bybit V5, category `linear`  
**Settlement:** USDT  
**Baseline interval:** 1 minute for candle datasets  
**Timezone:** UTC

## 1. Purpose and collection principles

This document defines the canonical market and instrument data required by the Python trading core. It is a collection contract, not evidence that the collector or trading engine has been implemented.

The initial instrument universe is fixed to five USDT linear perpetual symbols:

- `BTCUSDT`
- `ETHUSDT`
- `SOLUSDT`
- `XRPUSDT`
- `BNBUSDT`

Do not silently substitute spot, inverse, USDC-settled, expiry, or similarly named contracts. Every record must identify `exchange=bybit`, `category=linear`, exact symbol, source endpoint/channel, event time, retrieval time, and schema version.

Raw exchange numeric values must be preserved as decimal strings at ingestion. Convert to `Decimal` only after validation; do not route financial values through binary float.

## 2. Required datasets

| ID | Dataset | Required fields / payload | Resolution or cadence | Purpose | Priority |
|---|---|---|---|---|---|
| MD-01 | Instrument specification | symbol, status, base/quote/settle coin, launch time, price tick, quantity step, min/max order quantity/value, contract size, leverage limits, funding interval, price/quantity filters | Snapshot at initial load and on every detected change; periodic re-check | Valid order sizing, rounding, contract identity, historical parameter changes | P0 |
| MD-02 | Last Price candles | start time, OHLC, volume, turnover, closed/final status where available | 1m canonical; derive higher intervals from validated 1m bars | Strategy inputs and traded-price path | P0 |
| MD-03 | Mark Price candles | start time, OHLC | 1m canonical | Margin valuation and liquidation trigger-price analysis | P0 |
| MD-04 | Index Price candles | start time, OHLC | 1m canonical | Index/mark basis and exchange reference-price context | P0 |
| MD-05 | Funding history | funding timestamp, funding rate, symbol | Every actual funding event | Funding cash flows and realized account equity | P0 |
| MD-06 | Risk-limit tiers | risk tier ID, position/notional limit, initial margin rate, maintenance margin rate, max leverage, maintenance-margin deduction | Snapshot at initial load and whenever changed | Tier-dependent initial/maintenance margin and liquidation model | P0 |
| MD-07 | Open Interest | timestamp, openInterest, singleOpenInterest, raw unit | 5m minimum where available; preserve source interval | Market-state research and validation | P1 |
| MD-08 | Premium Index candles | start time, OHLC | 1m where available | Perpetual premium/basis research and funding context | P1 |
| MD-09 | Public trade prints | execution ID, timestamp, price, size, taker side, sequence ID, block/RPI flags when supplied | Every available trade; archive by symbol and date | Trade-level replay, spread/volume analysis, execution simulation | P0 for high-fidelity execution; P1 for initial candle-only research |
| MD-10 | Order book stream | snapshot/delta type, bids, asks, update ID, sequence, exchange timestamp, matching-engine timestamp | WebSocket capture; preserve every message | Spread, depth, queue/liquidity and slippage model | P1 |
| MD-11 | Long/short account ratio | timestamp, buy ratio, sell ratio, period | Native periods supported by exchange | Optional positioning/sentiment research | P2 |
| MD-12 | Server time and feed health | server time, local receive time, connection state, reconnects, gaps, sequence resets | On synchronization and continuously during streams | Clock alignment, ingestion diagnostics and data-quality controls | P0 |
| MD-13 | Live ticker reference stream | exchange timestamp, symbol, Last Price, Mark Price, Index Price, funding rate/next funding time, open interest, best bid/ask when supplied, sequence | Linear ticker WebSocket; documented futures push frequency 100ms | Prospective high-frequency price-reference capture and cross-checking | P0 for prospective collection |
| MD-14 | Trading and liquidation fee schedule | maker/taker rates, applicable VIP tier, liquidation/forced-close fee parameters where published, effective date, source and assumption label | Snapshot on source changes; explicit versioned scenario configuration for account-specific rates | Net PnL, execution cost and forced-close accounting | P0 |

### Priority definitions

- **P0:** required to build or validate the core USDT linear accounting, margin, funding, and price-path model.
- **P1:** required for stronger execution simulation or additional research; may be staged after P0.
- **P2:** optional research feature; must not block the core data foundation.

## 3. Data acquisition sources

Use the Bybit V5 public API with `category=linear` for the five symbols:

| Dataset | V5 endpoint / channel | Historical characteristics and limitations |
|---|---|---|
| Instrument specification | `GET /v5/market/instruments-info` | Returns current instrument metadata. Snapshot it ourselves over time; do not assume the endpoint provides historical parameter versions. |
| Last Price candles | `GET /v5/market/kline` | Maximum 1,000 records per request; response is reverse chronological. Paginate and sort/validate locally. |
| Mark Price candles | `GET /v5/market/mark-price-kline` | Historical candle endpoint; maximum 1,000 records per request. OHLC does not reveal the exact intrabar path. |
| Index Price candles | `GET /v5/market/index-price-kline` | Historical candle endpoint; maximum 1,000 records per request. |
| Premium Index candles | `GET /v5/market/premium-index-price-kline` | Historical candle endpoint for linear contracts; confirm actual response per symbol during runtime audit. |
| Funding history | `GET /v5/market/funding/history` | Historical event records, up to 200 per request. Funding interval is instrument-specific and must be read from instrument metadata. |
| Open Interest | `GET /v5/market/open-interest` | Native intervals: 5m, 15m, 30m, 1h, 4h, 1d; up to 200 records per request. Queryable history is bounded by the symbol launch time. |
| Risk-limit tiers | `GET /v5/market/risk-limit` | Current tier parameters, paginated. Persist timestamped snapshots; do not treat today's tiers as historical truth. |
| Public trades | `GET /v5/market/recent-trade`, public WebSocket topic `publicTrade.{symbol}`, plus Bybit historical trade archives | REST endpoint is recent-trade data, not a complete historical trade archive. WebSocket capture is prospective. Archive availability and coverage must be tested separately for each symbol. |
| Fee schedule | Official Bybit fee schedule plus an explicit versioned model configuration | Published standard rates may differ from the account's VIP/region-specific rates. Do not silently assume a user-specific rate; label the configured fee scenario and effective period. |
| Order book | `GET /v5/market/orderbook` for current snapshot; public WebSocket orderbook stream for snapshot/delta capture | REST is a current snapshot, not historical depth. Historical order book must be captured prospectively by our collector. |
| Long/short ratio | `GET /v5/market/account-ratio` | Optional research dataset; native interval/period and retention must be checked against the endpoint specification. |
| Server time | `GET /v5/market/time` | Use for clock offset monitoring, not as a substitute for exchange event timestamps. |
| Live ticker reference stream | Public WebSocket topic `tickers.{symbol}` on the linear stream | Futures ticker updates are documented at 100ms. Snapshot/delta messages omit unchanged fields; persist the merged state and original messages. This is prospective capture, not historical backfill. |

Official endpoint references:
- [Bybit V5 Market API overview](https://bybit-exchange.github.io/docs/api-explorer/v5/market/market)
- [Instrument Info](https://bybit-exchange.github.io/docs/v5/market/instrument)
- [Kline](https://bybit-exchange.github.io/docs/v5/market/kline)
- [Mark Price Kline](https://bybit-exchange.github.io/docs/v5/market/mark-kline)
- [Index Price Kline](https://bybit-exchange.github.io/docs/v5/market/index-kline)
- [Funding Rate History](https://bybit-exchange.github.io/docs/v5/market/history-fund-rate)
- [Open Interest](https://bybit-exchange.github.io/docs/v5/market/open-interest)
- [Risk Limit](https://bybit-exchange.github.io/docs/v5/market/risk-limit)
- [Recent Public Trades](https://bybit-exchange.github.io/docs/v5/market/recent-trade)
- [Order Book REST](https://bybit-exchange.github.io/docs/v5/market/orderbook)
- [Order Book WebSocket](https://bybit-exchange.github.io/docs/v5/websocket/public/orderbook)
- [Ticker WebSocket](https://bybit-exchange.github.io/docs/v5/websocket/public/ticker)
- [Public Trades WebSocket](https://bybit-exchange.github.io/docs/v5/websocket/public/trade)
- [Bybit Trading Fee Structure](https://www.bybit.com/en/help-center/article/Trading-Fee-Structure)

## 4. Data-quality contract

Every dataset must be stored with, at minimum:

- exchange, category, symbol, dataset ID and schema version;
- source endpoint or WebSocket topic;
- event timestamp in UTC and retrieval timestamp in UTC;
- raw response or lossless raw payload reference;
- ingestion batch/run ID;
- validation status and rejection reason, if rejected;
- dataset version or immutable snapshot identifier.

Validation must cover, as applicable:

1. Correct symbol and `linear` category.
2. Parseable timestamps and monotonic ordering after normalization.
3. Duplicate IDs or duplicate time buckets.
4. Missing intervals and unexplained gaps.
5. OHLC constraints: high >= max(open, close), low <= min(open, close), high >= low.
6. Non-negative volume/turnover and valid decimal strings.
7. Mark/index/last timestamps aligned within declared tolerance; never merge different price sources as if they were identical.
8. Instrument tick/step constraints and historical metadata effective dates.
9. Fee schedule provenance, maker/taker classification, effective period, and explicit account-tier assumptions.
10. Funding timestamps and rates are associated with the correct symbol and funding interval.
11. WebSocket sequence continuity, snapshot resets, reconnects and stale-feed detection.

Invalid, incomplete, or ambiguous records must be quarantined or rejected. No silent interpolation, forward-fill, synthetic trade creation, or default instrument parameters are permitted in source-of-truth datasets.

## 5. Important modeling limitations

- 1m OHLC candles do not disclose the sequence of prices inside a candle. If both a stop/target and a liquidation threshold are touched in one candle, candle data alone cannot prove which event occurred first.
- Mark Price 1m OHLC can identify that a threshold may have been crossed, but it cannot reconstruct exact trigger timing or exact liquidation execution.
- High-fidelity intrabar liquidation and order execution require finer-grained Mark Price observations and trade/order-book data. The linear ticker WebSocket publishes Mark Price, Index Price and Last Price updates at a documented 100ms futures cadence; this can only be archived prospectively by our collector. It is not a historical backfill source. If historical tick/depth data is unavailable, the backtest must explicitly downgrade its fidelity and use conservative, documented assumptions or reject the scenario.
- Current instrument and risk-tier metadata are not a substitute for historical snapshots. Historical contract rules must be captured from archives or treated as unknown.
- Public trade prints alone do not reveal queue position or guarantee a fill. Order-book history is required for a more realistic liquidity/queue model.
- Exchange liquidation event feeds, if collected, are auxiliary validation data; they do not replace our own position-specific margin and liquidation calculations.

## 6. Initial collection policy

1. Start with all five approved symbols and no automatic additions.
2. Collect P0 datasets first. Do not mark a symbol research-ready until all required P0 sources pass the per-symbol audit.
3. Use 1m as the canonical candle interval. Derive higher intervals from validated base bars where practical; retain native source intervals for datasets such as open interest.
4. Store raw source payloads separately from normalized datasets.
5. Preserve every metadata/risk-tier snapshot with an effective observation time.
6. Record missing coverage explicitly. Never claim a continuous history until gaps and earliest/latest timestamps have been measured.
7. Keep live trading disabled. This collection specification authorizes public market-data retrieval only; it does not authorize order placement.

## 7. Acceptance criteria for a symbol

A symbol is **P0 data-ready** only after a real API/archive audit confirms:

- instrument exists and has `status=Trading` in `category=linear`;
- valid instrument filters and risk-limit tiers are captured;
- Last, Mark and Index 1m candle history has measured earliest/latest timestamps, gaps and duplicates;
- funding history is retrieved and checked against the instrument's funding interval;
- source values and timestamps pass schema and integrity checks;
- missing historical metadata is explicitly identified;
- known limitations for tick-level replay and intrabar event ordering are documented.

A symbol is **high-fidelity execution-ready** only after suitable historical public trades and order-book depth have been acquired and validated. P0 data readiness does not imply high-fidelity execution readiness.

## 8. Current status

The initial specification is approved as the target collection contract. See [the dated availability audit](availability-audit-2026-12-10.md) for what has and has not been verified against Bybit.

No collector, database schema, dataset archive, or trading functionality is claimed to exist as a result of this document.
