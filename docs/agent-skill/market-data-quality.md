# Skill: Market Data Quality

## Scope

Use for historical download, parsing, normalization, storage, audit, data sharing, and backtest input validation.

## Canonical data rules

- Preserve exchange, market category, symbol, price type, interval, and source endpoint.
- Store event/candle timestamps in UTC. Prefer epoch milliseconds at API boundaries and ISO-8601 UTC strings for human-readable CSV columns.
- Keep candle-open timestamp semantics explicit.
- Use deterministic ascending ordering in stored datasets.
- Use a documented range convention (for example `[start, end)`) consistently.
- Reject invalid OHLC, non-finite prices, negative volumes, misaligned timestamps, conflicting duplicates, and unsupported symbols/intervals.
- Count and report missing timestamps; do not interpolate.
- Quarantine invalid rows separately from verified rows.
- A structurally valid candle is not automatically source-verified.
- A successful HTTP response is not proof that a requested time range is complete.

## Multi-source policy

Bybit is the primary market source for this project. Binance and OKX reference data are diagnostic only. Never merge reference candles into the Bybit series, fill Bybit gaps with another exchange, or claim that close prices should be identical across venues.

Last Price and Mark Price are separate market series and must remain separate through download, storage, audit, and simulation.

## Reproducibility

A dataset used in an experiment should be identifiable by:
- Exchange and endpoint.
- Category, symbol, price type, interval.
- Requested start/end boundaries.
- Retrieval time and downloader/code version where available.
- Quality report, missing/duplicate counts, and file hash where feasible.

Backtest input validation should fail closed on unverified, incomplete, or incompatible series unless the user explicitly requests a diagnostic-only run that is clearly labeled.
