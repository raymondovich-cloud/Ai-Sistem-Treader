# Bybit Data Availability Audit — 2026-12-10

**Audit version:** 1.0.0  
**Scope:** BTCUSDT, ETHUSDT, SOLUSDT, XRPUSDT, BNBUSDT  
**Product target:** Bybit USDT-M Linear perpetuals (`category=linear`)  
**Result:** Preliminary documentation audit plus an implemented read-only auditor; live V5 responses not yet verified

## 1. Executive result

The official Bybit Futures Directory contains all five requested symbol names:

| Symbol | Found in Bybit Futures Directory | V5 `instruments-info` response checked live | `status=Trading` verified | P0 history completeness measured |
|---|---:|---:|---:|---:|
| BTCUSDT | Yes | No | Not verified | No |
| ETHUSDT | Yes | No | Not verified | No |
| SOLUSDT | Yes | No | Not verified | No |
| XRPUSDT | Yes | No | Not verified | No |
| BNBUSDT | Yes | No | Not verified | No |

Directory presence is evidence that Bybit publishes a futures-market entry for each name. It is **not** sufficient to certify the current V5 instrument status, exact linear contract filters, or historical data coverage.

## 2. Endpoint capability review

The official Bybit V5 documentation describes the following public market-data endpoints for linear contracts:

| Dataset | Documented for `linear` | Symbol-by-symbol live call | Historical completeness |
|---|---:|---:|---|
| Instrument specification | Yes | Not performed | Current metadata only; historical snapshots need our own archive |
| Last Price Kline | Yes | Not performed | Up to 1,000 rows per request; actual earliest timestamp/gaps unknown |
| Mark Price Kline | Yes | Not performed | Up to 1,000 rows per request; actual earliest timestamp/gaps unknown |
| Index Price Kline | Yes | Not performed | Up to 1,000 rows per request; actual earliest timestamp/gaps unknown |
| Premium Index Kline | Yes | Not performed | Per-symbol history not measured |
| Funding history | Yes | Not performed | Up to 200 records per request; actual earliest timestamp not measured |
| Open Interest | Yes | Not performed | Up to 200 records per request; documentation bounds history by symbol launch time |
| Risk-limit tiers | Yes | Not performed | Current tier data; historical snapshots must be archived by us |
| Recent public trades | Yes | Not performed | REST endpoint is recent-only; separate downloadable archive needs per-symbol verification |
| Order book snapshot | Yes | Not performed | Current snapshot only; not a historical archive |
| Order book WebSocket | Yes | Not performed | Must be captured prospectively; no retrospective history established |
| Linear ticker WebSocket | Yes | Not performed | Includes Last/Mark/Index price fields; documented 100ms futures cadence; prospective capture only, no historical backfill established |
| Public trades WebSocket | Yes | Not performed | Trade-by-trade prospective capture; no historical backfill established by WebSocket |
| Trading fee schedule | Official fee schedule exists | Not fetched or tier-verified | Published standard rates may differ from account-specific VIP/region rates; exact scenario remains to be configured |
| Long/short ratio | Yes | Not performed | Optional; per-symbol range and completeness not measured |

## 3. What is actually verified

- The official Bybit Futures Directory lists BTCUSDT and BNBUSDT.
- The same directory lists ETHUSDT, SOLUSDT and XRPUSDT.
- The official V5 API reference documents the required market-data endpoint families and their `linear` category support.
- The official documentation specifies relevant pagination and retention constraints for candles, funding, open interest, risk limits, recent trades and order books.

Sources:
- [Bybit Futures Directory](https://www.bybit.com/sitemap/futures/ru-RU.html)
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

## 4. What is not verified

The current environment did not permit a direct request to `api.bybit.com`. Therefore no live API response was received. The following remain unverified for **each** of the five symbols:

1. `instruments-info` returns the exact symbol in `category=linear` with `status=Trading`.
2. Exact tick size, quantity step, minimum/maximum quantity, notional limits, leverage and funding interval.
3. Risk-limit tier rows and margin rates.
4. Actual earliest/latest timestamps and row counts for Last, Mark and Index candles.
5. Actual gaps, duplicates, malformed records and timestamp alignment.
6. Actual available funding and open-interest history.
7. Premium-index history coverage.
8. Downloadable public trade archive availability and coverage.
9. Whether historical order-book data exists for the required period. REST documentation only establishes a current snapshot; prospective WebSocket capture is possible.
10. Historical instrument/risk-tier parameter changes.

This audit must not be interpreted as a successful live data-ingestion test.

## 5. Sufficiency assessment

**Preliminary conclusion:**

- The five-symbol universe is plausible for a Bybit linear-market data project, and the official directory lists all five symbols.
- The documented V5 endpoint families cover the principal P0 datasets required for an initial candle-and-event research foundation.
- Actual data sufficiency is **not yet established**. It requires live calls, per-symbol coverage measurement and integrity checks.
- Historical OHLC candles alone are insufficient to reconstruct exact intrabar event ordering, exact liquidation trigger time, trade-by-trade fills or historical queue position.
- Historical metadata/risk-tier snapshots and historical order-book depth are likely the main archival gaps unless separate historical sources are obtained.

## 6. Auditor implementation status

A read-only Python auditor is implemented in [Bybit Data Availability Auditor](bybit-data-auditor.md). It checks instrument metadata, risk-limit tiers, Last/Mark/Index 1m candles, funding history and server time for a bounded UTC lookback. It validates OHLC, exact decimal parsing, duplicate timestamps, missing minute buckets and both window boundaries; raw API response payloads are retained by SHA-256.

The auditor's unit tests are configured in GitHub Actions. Its live public API run has **not** yet been executed. Therefore the per-symbol live status and history table above remains unverified until a manual workflow run produces an artifact.

## 7. First automated API run — 2026-12-10 18:09 UTC

The auditor was executed by GitHub Actions for seven complete UTC days of closed 1m candles. The GitHub-hosted runner reported Azure region `westus3`. Bybit returned HTTP 403 for the server-time endpoint and every requested data endpoint for all five symbols. The response body explicitly stated: `The Amazon CloudFront distribution is configured to block access from your country`.

No market-data payloads were received. Therefore no instrument status, history coverage, gaps, duplicates, or funding completeness can be established. All five symbols remain **NOT VERIFIED / NOT P0 DATA-READY**. This is a network/geographic access blocker, not evidence that the datasets do not exist.

Bybit's official integration guide states that requests from IP addresses located in the United States or Mainland China are restricted and return HTTP 403. The runner's reported `westus3` region is consistent with the restriction; the observed CloudFront response independently confirms a country-based block. See [Bybit Integration Guidance](https://bybit-exchange.github.io/docs/v5/guide).

The workflow uploaded the audit report artifact. The non-zero API-audit job result is intentional: a blocked request must never be treated as a successful data check.

## 8. Required next verification run

For every symbol, run public, unauthenticated V5 requests and save the raw responses plus request parameters and retrieval timestamps:

1. `GET /v5/market/instruments-info?category=linear&symbol={symbol}`
2. `GET /v5/market/risk-limit?category=linear&symbol={symbol}`
3. `GET /v5/market/kline?category=linear&symbol={symbol}&interval=1&limit=1000`, then paginate backward.
4. `GET /v5/market/mark-price-kline?category=linear&symbol={symbol}&interval=1&limit=1000`, then paginate backward.
5. `GET /v5/market/index-price-kline?category=linear&symbol={symbol}&interval=1&limit=1000`, then paginate backward.
6. `GET /v5/market/funding/history?category=linear&symbol={symbol}&limit=200`, then page through the desired period.
7. `GET /v5/market/open-interest?category=linear&symbol={symbol}&intervalTime=5min&limit=200`, then paginate within the documented history range.
8. Check premium-index candles and historical trade archives separately.
9. Retrieve and version the published fee schedule; keep account-specific fee assumptions explicit and configurable.
10. Open unauthenticated public WebSocket subscriptions for linear tickers, public trades and order-book capture only after defining storage, reconnect, sequence-reset and gap-detection behavior.

The verification run must record per-symbol API return code/message, earliest/latest timestamps, row counts, gap counts, duplicate counts, pagination completion, and the raw response hash. No private API credentials are required for these public market-data checks.

Do not mark any symbol P0 data-ready until the auditor has been run against the public API and all P0 acceptance criteria in [the market data catalog](market-data-catalog.md) pass.
