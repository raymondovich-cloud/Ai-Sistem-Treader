# Skill: Bybit V5 Market Data

## Scope

Use for any Bybit public API adapter, historical data ingestion, Mark Price series, instrument metadata, risk-limit metadata, response parsing, or pagination.

## Source authority

- Use the official Bybit V5 documentation and official API responses.
- Verify endpoint paths, parameters, field names, units, pagination, limits, and response semantics at implementation time.
- Record the documentation/API version and verification date in the relevant technical document or audit note.
- Do not infer an API contract from old code, blog posts, SDK behavior, or memory.
- If official documentation cannot be checked, mark the field/behavior unverified and do not hardcode it as fact.

## Series identity

Keep these series distinct:
- Last Price Kline: traded-price OHLC; may be used for signal research and an explicitly modeled execution proxy.
- Mark Price Kline: mark-price OHLC; required for mark-based liquidation and margin-trigger checks.
- Ticker snapshot: current point-in-time values, not historical candles.

Never substitute Last Price for Mark Price or mix different exchanges into one normalized series. Keep source, category, symbol, interval, and price type explicit in names/metadata.

## Parsing and validation

- Parse numeric strings directly to `Decimal`.
- Validate the response envelope, `retCode`, `result`, row shape, timestamp, and all required fields.
- Reject non-finite or non-positive prices and invalid OHLC relationships.
- Validate volume semantics only for endpoints that actually provide volume; do not invent volume for Mark Price candles.
- Detect conflicting duplicates; exact duplicates may be deduplicated only under a documented policy.
- Sort normalized records ascending by candle-open timestamp.
- Validate interval alignment, range boundaries, candle closure, gaps, and pagination progress.
- Detect repeated cursors and non-advancing pagination.
- Keep request pacing bounded and handle rate-limit responses without unbounded retry loops.

## Instrument and Risk Limit metadata

For BTCUSDT linear:
- Treat tick size, quantity step, minimum quantity/notional, maximum leverage, funding interval, and risk tiers as time-sensitive exchange metadata.
- Preserve raw source values or a reproducible snapshot alongside normalized values where feasible.
- Parse the API's `maintenanceMargin` and `initialMargin` values as fractional rates exactly as returned; do not divide them by 100. For example, `0.005` represents 0.5%.
- The lowest tier may return an empty `mmDeduction`; normalize that one base-tier value to zero. Empty deductions on any higher tier are invalid.
- Validate tier ordering, unique identifiers/thresholds, positive thresholds, and the published `mmDeduction` recurrence.
- Do not assume metadata is immutable. Record retrieval time and refresh policy.
- Do not treat successful retrieval as proof that the data has been integrated into the backtest.

## Tests

Mock HTTP responses. Cover:
- Valid payload and exact query parameters.
- API error code and malformed JSON/response envelope.
- Missing or malformed fields.
- Decimal parsing and non-finite values.
- Empty and multi-page results.
- Duplicate/conflicting timestamps and repeated cursors.
- Range boundaries, exact interval alignment, gaps, and incomplete-history fail-closed behavior.
- Percentage normalization and tier ordering for risk-limit data.

No unit test should depend on live Bybit availability.


## Funding Rate history

For the public V5 `/v5/market/funding/history` endpoint:
- Request `category=linear`, uppercase `symbol`, both `startTime` and `endTime`, and `limit <= 200`.
- The endpoint rejects a request with only `startTime`; the response timestamp field is `fundingRateTimestamp`.
- Treat funding records as settlement events, not candles and not account-specific payment amounts.
- Do not assume response ordering. Normalize by timestamp and reject conflicting duplicate timestamps.
- When a time window returns the full 200-row limit, split the window and request both halves; do not assume that a capped response is complete.
- Preserve the rate as Decimal. Do not infer the actual account cash flow without position quantity, direction, settlement eligibility, and account state.
- Historical funding-interval changes cannot be reconstructed from current instrument metadata alone. Record the current interval as a diagnostic assumption and flag schedule gaps/irregularities rather than silently filling them.

Official endpoint contract checked 2026-12-05: https://bybit-exchange.github.io/docs/v5/market/history-fund-rate.
