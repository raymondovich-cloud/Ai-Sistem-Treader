# 2026-12-10 — Bybit data auditor implementation

## Delivered

A read-only Python utility was added under `tools/bybit_data_auditor.py`. It targets the five approved Bybit USDT-M Linear symbols and checks current instrument metadata, risk-limit tiers, Last/Mark/Index 1m candles, funding history, and server time over a bounded UTC lookback.

The tool validates OHLC relationships with Decimal parsing, window boundaries, one-minute gaps, duplicates, funding-rate decimal values, symbol/settlement identity, and pagination progress. It saves lossless raw response bodies under SHA-256 filenames and emits a JSON summary.

A standard-library unittest suite and GitHub Actions workflow were added. Pull requests run unit tests. A manually triggered workflow can run the public API audit and publish a time-limited artifact.

## Safety and scope

The tool is unauthenticated and read-only. It has no order, account, private-key, or execution code. It does not collect WebSocket streams, trade archives, historical depth, account-specific fee rates, or historical contract/risk-tier changes.

The default lookback is seven complete days of closed one-minute candles. Passing this bounded test is not evidence of full historical depth or general research readiness.

## Verification status

- Implementation and unit tests: committed to feature branch.
- GitHub Actions unit tests: passed, 10 tests executed under Python 3.12, including fail-fast behavior for a blocked server-time endpoint.
- Public API audit: executed for the seven-day window; all calls returned HTTP 403, so no market-data coverage was verified. The GitHub runner reported Azure region `westus3`; Bybit CloudFront explicitly returned a country-based block. Bybit's official guide documents 403 restrictions for US and Mainland China IPs.
- Live public API audit: not yet executed.
- Five-symbol historical coverage: not yet measured.
- P0 data-ready status: not assigned to any symbol.
