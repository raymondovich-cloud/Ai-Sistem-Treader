# Bybit Data Availability Auditor

Read-only diagnostic utility for public Bybit V5 USDT-M Linear market data.

## Safety

- Uses unauthenticated public market-data endpoints only.
- Contains no order placement, cancellation, account, or private-key functionality.
- Does not change `ENABLE_LIVE_TRADING`; live trading remains prohibited.
- Never repairs, interpolates, or silently fills missing market data.

## Current scope

Fixed symbol universe: `BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `XRPUSDT`, `BNBUSDT`.

For each symbol, the auditor checks:
- current linear instrument identity, status and core price/quantity filters;
- current risk-limit tiers;
- 1-minute Last, Mark and Index Price candles;
- funding history in the requested lookback window;
- OHLC validity, duplicates, missing one-minute buckets, and observed time coverage.

It also checks Bybit server time and records SHA-256 hashes of received response bodies.

## Run locally

Requires Python 3.12+ and no third-party dependencies:

```bash
python tools/bybit_data_auditor.py --days 7 --output bybit-data-audit.json
python -m unittest discover -s tests -v
```

The default window is the most recent 7 UTC days. This is a bounded availability/integrity probe, **not** a search for the oldest history available on Bybit. Increase `--days` deliberately after considering API request volume and runtime.

Exit codes:
- `0`: every selected symbol passed the auditor's P0 checks for the requested window.
- `1`: audit completed but one or more symbols did not pass P0 checks.
- `2`: Bybit API connectivity failure or fatal configuration/filesystem error.

## GitHub Actions

The pull-request workflow runs deterministic unit tests only. A maintainer can start the public API audit using **Actions → Bybit Data Auditor → Run workflow** and choose the lookback window. The JSON report and lossless raw API response payloads are uploaded as a 30-day artifact. No exchange credentials or repository secrets are required.

## Interpretation

A passing 7-day report does not prove:
- full historical depth or continuous coverage before the requested window;
- historical instrument/risk-tier changes;
- exact intrabar event order or liquidation execution;
- historical public-trade archive or order-book availability;
- account-specific trading or liquidation fee rates.

The tool deliberately reports only what the requested public API responses establish. A symbol is not declared generally research-ready from a short lookback alone.
