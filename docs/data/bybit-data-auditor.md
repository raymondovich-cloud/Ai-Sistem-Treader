# Bybit Data Availability Auditor

**Tool version:** 0.1.0  
**Status:** Implemented on feature branch; public API run not yet executed  
**Exchange:** Bybit V5 public API, `category=linear`  
**Fixed universe:** BTCUSDT, ETHUSDT, SOLUSDT, XRPUSDT, BNBUSDT

## Purpose

The auditor performs a bounded, read-only availability and integrity check. It is not a historical downloader, a permanent collector, or proof of full-history sufficiency.

## Scope of checks

For each selected symbol it requests:
- current instrument metadata and contract identity/filters;
- current risk-limit tiers;
- 1-minute Last Price, Mark Price and Index Price candles;
- funding history in the requested UTC window.

It also requests Bybit server time. Candle checks include decimal parsing, positive OHLC values, OHLC relationships, duplicate timestamps, missing minute buckets, and both requested-window boundaries. Funding rates are parsed as exact Decimal values. The report includes SHA-256 hashes and lossless raw response JSON files. HTTP 403 responses are reported with a bounded response-body excerpt; a connectivity block is distinguished from a completed audit that found data-quality failures.

## Running

No third-party packages or credentials are required. Python 3.12 is used in CI.

```bash
python tools/bybit_data_auditor.py --days 7 --output artifacts/bybit-data-audit.json
python -m unittest discover -s tests -v
```

The default lookback is seven complete UTC days of closed one-minute candles. The auditor intentionally does not include the currently forming candle. A seven-day successful result does not establish the oldest available history.

## Outputs

- JSON summary report at the selected `--output` path.
- Lossless raw API response payloads in the sibling `<output-stem>-raw/` directory, named by SHA-256.
- Per-symbol P0 status. Any missing field, API error, gap, duplicate, malformed candle, incomplete window, or empty funding response prevents a P0 pass.

Raw payloads are diagnostic evidence and must be retained with the report if the audit is used to support a research decision.

## Automation

The GitHub Actions workflow runs unit tests for pull requests touching the auditor. A manual `workflow_dispatch` run executes the public API audit and uploads its report and raw response payloads as a 30-day artifact. It uses no secrets.

## Explicit non-goals and limitations

- No private endpoints, API keys, account balances, orders, or trading execution.
- No WebSocket capture, historical public trade archive, historical order-book depth, or account-specific fee verification.
- Current instrument/risk-tier data does not reconstruct past parameter changes.
- REST 1m candles cannot establish exact intrabar event order or exact liquidation execution.
- A bounded lookback cannot establish full historical depth.
- The P0 flag means only that this tool's listed checks passed for the requested window; it is not a blanket claim of research readiness or exchange-model parity.
