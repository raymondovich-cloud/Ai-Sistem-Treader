# Futures Core — Engineering Audit Findings

**Repository:** raymondovich-cloud/Ai-Sistem-Treader  
**Scope reviewed:** Bybit USDT-M linear BTCUSDT research/backtest core  
**Branch:** main  
**Status:** Research simulator only; not execution-ready

## Confirmed implementation state

- The backtest consumes OHLC candles whose timestamps are candle open times.
- Those OHLC values are last-traded-price candles. The normalized current ticker model carries both last and mark price, but historical mark-price candles are not currently part of the backtest input.
- The Bybit public client currently exposes public klines and ticker snapshots. No historical mark-price candle adapter or instrument margin-tier adapter is wired into the backtest.
- Position sizing caps gross notional using `equity * max_leverage`. This is a notional/leverage ceiling, not a complete initial-margin, maintenance-margin, or liquidation model.
- The engine does not model Bybit maintenance-margin tiers, maintenance-margin deductions, isolated wallet balance, extra margin, liquidation fees, or mark-price-triggered liquidation.
- The trade record contains one aggregate entry and exit fill. Partial fills, per-fill timestamps/prices/fees, maker/taker distinctions, rejects, and cancellations are not represented.
- The configured fee is one flat rate. It is not a verified account fee tier or an order-type-specific maker/taker model.
- At end of available data, an open position is synthetically closed at the final candle close with configured exit slippage and fee. This is a dataset-boundary convention, not an exchange liquidation or a guaranteed executable fill.
- Pending signals that have no following candle are not executed.

## Corrected finding: funding settlement within a candle

Bybit candle timestamps represent candle start times. Funding settlements can occur between candle starts. The previous backtest comparison only included funding events with timestamps less than or equal to the current candle's start, so it could omit a settlement that occurred during a candle in which the position remained open.

The engine now evaluates funding through the candle end. When a stop/target exit occurs inside that same candle and OHLC cannot determine whether settlement preceded the exit, it conservatively includes adverse funding payments and suppresses uncertain favorable credits. Settlements in earlier candles remain fully accounted. A position carried through the candle, including the explicit end-of-data close at candle close, receives the full applicable cashflow.

Historical mark price used by funding remains the documented one-minute candle-open proxy, not a tick-exact settlement snapshot.

## Decision-grade blockers

Do not describe the current simulator as liquidation-aware, margin-accurate, partial-fill-aware, or exchange-execution-accurate.

Before implementing those claims, add and validate:
1. Historical mark-price candles aligned to the same decision/fill timeline as last-price candles.
2. Current Bybit instrument metadata and maintenance-margin risk-limit tiers for BTCUSDT, with effective dates/versioning where applicable.
3. An isolated-margin accounting contract that explicitly defines initial margin, maintenance margin, margin balance, liquidation fees, and the exchange liquidation-price formula.
4. Conservative liquidation checks driven by mark price, not last-price OHLC.
5. A fill-event ledger supporting partial fills, per-fill fee rates, order state transitions, and quantity reconciliation.
6. Explicit end-of-data reporting that distinguishes synthetic liquidation of the dataset from normal strategy exits.

Do not hardcode a maintenance-margin rate or liquidation formula from an unverified example. If required historical inputs or instrument parameters are unavailable, fail closed or mark the backtest incomplete.

## Accounting invariants

For the current single-fill simulator:
- Each closed trade must satisfy `net_pnl = gross_pnl - fees - funding`.
- Final realized equity must satisfy `final_equity = initial_equity + sum(trade.net_pnl)`.
- Open-position unrealized equity marks are estimates based on last-price candle extremes and must not be presented as exchange mark-price equity.

Regression tests now cover the realized ledger identity and funding settlements within candle intervals.

## Safety status

No private order execution was added. No live orders were sent. The application setting `enable_live_trading` remains `false` by default and `trading_mode` remains `signals`.
