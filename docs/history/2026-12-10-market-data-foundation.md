# 2026-12-10 — Initial Bybit market-data specification

## Decision

The initial trading universe is fixed at five Bybit USDT linear perpetual symbols:

- BTCUSDT
- ETHUSDT
- SOLUSDT
- XRPUSDT
- BNBUSDT

The initial market-data collection contract is documented in [Market Data Catalog](../data/market-data-catalog.md).

## Scope established

The catalog identifies mandatory P0 inputs for the first reliable research/accounting foundation: instrument metadata, Last Price candles, Mark Price candles, Index Price candles, funding history, risk-limit tiers, and feed/server-time diagnostics. It also specifies Open Interest, Premium Index, public trades, order-book stream, and long/short ratio with staged priorities.

The baseline candle interval is 1 minute. Higher intervals may be derived from validated 1m candles. Raw values must be preserved losslessly and financial values must use Decimal in calculation paths.

## Availability audit outcome

The preliminary review found all five symbol names in Bybit's official Futures Directory and confirmed that the official V5 documentation describes the relevant market-data endpoint families for `linear` contracts.

A live request to Bybit's public API could not be completed in the available environment. Consequently, current `Trading` status, exact contract metadata, per-symbol historical coverage, data gaps, and archive availability remain unverified. The dated audit records these limits in [Bybit Data Availability Audit](../data/availability-audit-2026-12-10.md).

## Important limitation

OHLC candles do not reveal exact intrabar price sequence. The catalog therefore does not claim that 1m candles alone can support exact intrabar liquidation or fill reconstruction. Historical tick/order-book availability must be established separately.

## Verification status

- Documentation specification: prepared.
- Official listing-directory review: completed for all five symbols.
- Official V5 endpoint documentation review: completed.
- Live API response validation: not performed.
- Historical coverage/integrity measurement: not performed.
- Python implementation/tests: not applicable; no collector or test suite exists yet.

This milestone establishes a data specification and preliminary audit, not a functioning data pipeline or a claim that the datasets have been downloaded.
