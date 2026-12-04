# Crypto Futures Bot

Алгоритмический бот для анализа и тестирования стратегий торговли USDT-M perpetual futures на Bitunix.

## Текущий этап

Первая версия работает только в режиме анализа и генерации сигналов. Реальное размещение ордеров отключено.

## План разработки

1. Получение и нормализация рыночных данных.
2. Анализ BTC/USDT, ETH/USDT и SOL/USDT.
3. Генерация LONG/SHORT-сигналов.
4. Историческое тестирование с комиссиями и проскальзыванием.
5. Paper trading в реальном времени.
6. Подключение исполнения ордеров после отдельной проверки рисков.

## Безопасность

- Не добавляйте API-ключи, пароли или токены в Git.
- Используйте API-ключи без права вывода средств.
- На этапе разработки используйте только публичные рыночные данные.
- Режим реальной торговли должен оставаться выключенным по умолчанию.

## Market Data Engine

The initial Bitunix public REST integration is in place:

- Futures symbols: `BTCUSDT`, `ETHUSDT`, `SOLUSDT`.
- Intervals: `15m` and `1h`.
- Closed-candle history: up to 200 candles per request.
- Public endpoints: futures klines, tickers, and trading-pair specifications.
- Candle values are normalized to `Decimal`; timestamps remain Unix milliseconds (UTC).
- No API key is required. No private endpoints or order placement are implemented.

### Run locally

1. Install dependencies: `pip install -r requirements.txt`.
2. Copy `.env.example` to `.env` if you need to override defaults.
3. Run: `python main.py`.
4. Run unit tests: `pytest`.

The first collector fetches one market snapshot. It is not yet a continuous trading service.

## Historical market data downloader

Historical candles can be downloaded for a bounded UTC time range. The default
watchlist is BTCUSDT, ETHUSDT and SOLUSDT; the default intervals are 15m and 1h.

Example (the end boundary is exclusive and both timestamps must align to each
selected interval):

```bash
python -m src.market_data.history_cli \
  --start 2025-01-01T00:00:00Z \
  --end 2025-02-01T00:00:00Z
```

Choose symbols and intervals explicitly when needed:

```bash
python -m src.market_data.history_cli \
  --start 2025-01-01T00:00:00Z \
  --end 2025-02-01T00:00:00Z \
  --symbols BTCUSDT ETHUSDT SOLUSDT \
  --intervals 15m 1h
```

CSV files are written to `data/market_history/<SYMBOL>_<INTERVAL>.csv`. The primary CSV contains only explicitly source-verified candles. Structurally sound but not source-verified rows are retained in `*_unverified.csv`; malformed rows are retained in `*_quarantine.csv`.
Columns: `timestamp` (ISO-8601 UTC), `timestamp_ms`, `symbol`, `interval`,
`open`, `high`, `low`, `close`, `base_volume`, `quote_volume`, `ohlc_valid`.
The downloader reports duplicate rows, missing candle open times and OHLC
inconsistencies. The regular CSV contains only valid, interval-aligned candles
with non-negative volumes. Rejected rows are preserved in a sibling
`*_quarantine.csv` file. It does not silently fill gaps or synthesize candles.

### Bitunix history pagination constraints

The official futures Kline API documents:
- `GET /api/v1/futures/market/kline`, public access, 10 requests/second/IP.
- `limit` maximum 200; supported intervals include 15m and 1h.
- `endTime` is an exclusive boundary in Unix milliseconds; returned candles
  count backward from that boundary.
- There is no supported `startTime` parameter. The downloader therefore
  pages backward by setting the next `endTime` to the oldest candle open time
  received, then filters the requested inclusive-start/exclusive-end range.
- Only closed candles are returned; `time` is the candle open time.

The API documentation does not state a maximum lookback/history-retention
period. This implementation does not assume unlimited exchange history:
actual coverage must be verified from returned data and the missing-candle
report. A gap report is a data-quality warning, not proof that a candle never
traded or that the exchange has no older history.

The downloader waits 120 ms between pages (about 8.3 requests/second), retries
transient HTTP/network failures with exponential backoff, and does not retry
ordinary client errors. Network/API availability is not guaranteed.

The first live API smoke test returned some candles whose `high`/`low` values
did not contain both `open` and `close` (observed in several 15m/1h samples).
These rows are preserved with `ohlc_valid=false` instead of silently altering
exchange data. Do not feed such rows into indicator or backtest calculations
until the data anomaly is understood; this is an observed data-quality issue,
not an assumption that all Bitunix candles are malformed.

Run tests with `pytest -q`. Historical downloads are separate from the
startup market snapshot. No authenticated endpoints or order execution are
used.


## Bitunix candle-quality audit

### What the anomaly means

For a valid trade-price candle, the following invariant must hold:

- `high >= max(open, close)`
- `low <= min(open, close)`
- `high >= low`

The earlier smoke sample contained rows violating this invariant. The REST parser maps the documented `open`, `high`, `low`, and `close` fields directly to Decimal values; it does not reorder or calculate them. This rules out a deliberate OHLC transformation in the parser, but it does **not** prove whether the cause is an exchange-side historical-data defect, a transient response defect, or a defect in the earlier sampling/collection process. The old sample alone cannot establish the root cause.

The official Bitunix change log dated 2026-10-27 documents a fix for skipped candles in historical Kline queries and confirms that `startTime` is unsupported. It does not state that OHLC price-field corruption was fixed. Do not interpret that change as proof that the OHLC anomaly is resolved.

### REST, WebSocket and independent reference

- **REST Kline** is the historical source for this backtester. It supports `LAST_PRICE` and `MARK_PRICE`; these are different price series and must never be mixed in one dataset. The default backtest input remains `LAST_PRICE`.
- **WebSocket Kline** is a live stream that sends an initial snapshot and updates about every 500 ms. It is useful for checking live candle evolution, but it is not a historical archive and its in-progress candle must not be treated as closed. A proper independent live check should compare the final closed REST candle to the final WS candle by symbol, price type, interval and open timestamp.
- **Binance USDⓈ-M Futures REST Kline** can be used as an independent market sanity reference for BTCUSDT, ETHUSDT and SOLUSDT. It is a different venue with a different order book. Prices and OHLC are expected to differ; Binance data must never be used to fill, replace or silently correct Bitunix candles.

The `src.market_data.data_quality` module provides deterministic invariant, alignment, gap and timestamp-based cross-source comparison helpers. The comparison deliberately reports differences rather than merging data.

### Clean backtest dataset policy

The history CLI writes only explicitly source-verified rows to the regular CSV. Structurally sound Bitunix rows remain `unverified` by default and are preserved in a sibling `*_unverified.csv` file. OHLC-invalid, misaligned or negative-volume rows are preserved in `*_quarantine.csv`. Both unverified and invalid rows are excluded from backtest input. No prices are interpolated, no candles are synthesized, and no other exchange's prices are substituted. Missing timestamps remain missing and are reported.

A dataset is eligible for a first backtest only when:
1. its source and price type are explicit (`Bitunix / LAST_PRICE`);
2. timestamps are unique, interval-aligned and UTC;
3. the requested range has no unexplained gaps;
4. every included candle passes OHLC and volume checks;
5. the raw/quarantine files are retained for auditability.

The historical anomaly is **not yet root-caused**. Until repeated REST samples and a same-period independent reference establish the scope, treat Bitunix rows that fail OHLC validation as untrusted and keep them out of strategy calculations.


### Independent historical audit: Bitunix vs Binance USD-M

The audit CLI fetches the same UTC range from five series:
- Bitunix `LAST_PRICE` Klines;
- Bitunix `MARK_PRICE` Klines;
- Binance USD-M Futures trade-price Klines.

Run a bounded sample (for example, 24 hours; choose end points aligned to both
15m and 1h when requesting both):

```bash
python -m src.market_data.audit_cli \
  --start 2026-12-01T00:00:00Z \
  --end 2026-12-02T00:00:00Z
```

The JSON report is written to `data/quality_audit/report.json` (ignored by Git).
It reports OHLC violations, gaps, timestamp coverage and absolute close-price
differences for matching open timestamps. Different venues and price types
are not expected to have identical prices. Binance is a reference only; it
must not be used to fill or replace Bitunix rows.

### Live WebSocket Kline probe

Capture a public WebSocket sample. The probe reconnects after transport drops\n(with exponential backoff, up to 10 reconnects by default) and appends to the\nexisting JSONL file rather than truncating earlier records:

```bash
python -m src.market_data.bitunix_ws_probe \
  --symbol BTCUSDT --interval 15m --price-type LAST_PRICE \
  --seconds 120
```

For `1h`, use `--interval 1h`; for mark-price Klines use
`--price-type MARK_PRICE`. Output is JSON Lines under
`data/quality_audit/ws_probe.jsonl` by default. The probe records local
receive time, the exchange event `ts`, OHLC and volume fields, and OHLC
validity.

**Timestamp limitation:** the official WebSocket Kline page documents `ts`
as a timestamp but does not define it as the candle's open time. The payload
does not include a separate candle-open-time field. The probe therefore does
not invent an open timestamp or claim an exact WS-to-REST candle join. It
checks the stream's OHLC invariants and preserves raw timing evidence. Exact
historical timestamp parity needs clarification from Bitunix or a verified
boundary-capture experiment.

### Interpretation rules

- Bitunix `LAST_PRICE` is the candidate execution-price history for strategy
  backtests; `MARK_PRICE` is a separate series useful for mark/ liquidation
  analysis. Never combine them into one OHLC series.
- Binance comparison is a cross-venue sanity check, not an equality test.
- WebSocket data is live and includes in-progress candle updates. Do not use
  intermediate updates as closed historical candles.
- A clean CSV means structural validation passed, not that every market event
  was captured or that Bitunix history is proven complete.
- No result in the audit can establish the root cause of the earlier OHLC
  anomalies without repeated observations and a verified same-series sample.


### Run the audit in GitHub Actions (no local Python required)

Open the repository's **Actions** tab, select **Market data quality audit**,
choose **Run workflow**, and provide an inclusive UTC start and exclusive UTC
end. Keep both timestamps aligned to the requested intervals. The default
symbols and intervals cover BTCUSDT/ETHUSDT/SOLUSDT and 15m/1h. Enable
`capture_ws` to collect a 120-second BTCUSDT 15m LAST_PRICE WebSocket sample.
The workflow uploads the JSON report and optional JSONL stream capture as a
14-day artifact. This workflow is manual; it does not place orders and uses
only public endpoints.


### Conservative recovery of malformed historical candles

When a downloaded candle fails the OHLC invariant, the downloader now checks
that timestamp again using an isolated request (limit=1, exclusive endTime equal
to candle_open_time + interval). It performs three requests for the same
symbol, interval and price type.

A malformed batch candle is accepted into the clean history only when all
three isolated responses:
- return the exact requested candle timestamp;
- contain valid OHLC and non-negative volumes; and
- have identical OHLC and volume values.

If the responses disagree, the target candle is missing, or the isolated
responses are themselves malformed, the original row remains in quarantine.
The audit JSON preserves the original malformed values, every isolated sample,
errors, and the recovery status (recovered, persistent_invalid,
inconsistent_responses, or unresolved). When the client supports raw capture,
each isolated response also includes the original decoded API row under
`raw_responses` (including the exact `open`, `high`, `low`, `close`,
`baseVol` and `quoteVol` strings returned by the endpoint). The parser then
normalizes those same fields to `Decimal`; it does not reorder OHLC values.
This allows the next audit to distinguish an exchange response that already
contains malformed values from a discrepancy introduced during parsing.
This is a conservative retry/recovery mechanism, not proof that the exchange
has permanently corrected its historical database. No values are interpolated
or taken from Binance/WebSocket data.


### Independent historical source: OKX V5 USDT perpetual swaps

OKX is an independent public reference using the V5 historical-candles endpoint:
- Endpoint: `GET https://www.okx.com/api/v5/market/history-candles`.
- Instrument IDs: `BTC-USDT-SWAP`, `ETH-USDT-SWAP`, `SOL-USDT-SWAP`.
- Bar mapping: `15m -> 15m`, `1h -> 1H`.
- Pages are newest-first; `after` requests older candles. The client advances the cursor to the oldest timestamp returned and caps page size at 100.
- Rows contain `[ts, o, h, l, c, vol, volCcy, volCcyQuote, confirm]`. For SWAP instruments, `vol` is contract quantity; `volCcy` and `volCcyQuote` are mapped to base- and quote-currency volume. Only confirmed candles (`confirm=1`) are retained.

OKX candles are diagnostic only. They are not merged into Bitunix history and are never used to fill gaps or repair OHLC values. Inspect source availability, coverage, missing timestamps and OHLC validity in the audit report.

Official documentation: https://www.okx.com/docs-v5/en/#rest-api-market-data-get-candlesticks-history

### Independent historical source: Bybit V5 linear futures

Bybit is now the primary independent reference source for the audit. It uses
public V5 market data and the linear USDT-contract category:
- Endpoint: `GET https://api.bybit.com/v5/market/kline`.
- `category=linear`, with the same USDT perpetual symbols where listed.
- Bybit interval mapping: `15m -> 15`, `1h -> 60`.
- Each row contains candle start time, OHLC, base-coin volume and quote turnover.
- The API returns rows newest-first; the downloader paginates backward using
  the oldest candle timestamp from the previous page and deduplicates by open time.
- Page limit is capped at the documented maximum of 1000; the requested range
  is filtered locally to the half-open interval `[start, end)`.

The audit now compares Bitunix LAST_PRICE against Bybit linear trade-price
candles and also retains Binance USD-M as a second reference when accessible.
Bybit and Bitunix are different venues: matching timestamps do not imply equal
prices, and differences are reported rather than corrected. Bybit data is never
substituted into Bitunix files or used to conceal gaps/invalid OHLC.

Bybit documentation: https://bybit-exchange.github.io/docs/v5/market/kline

The Bybit endpoint returns the last traded price for an unclosed candle.
This downloader is intended for historical closed-candle ranges; always end
the audit range before the currently forming candle. A successful HTTP response
is not itself proof of complete market history: inspect missing timestamps,
OHLC validity, coverage and the returned source status in the JSON report.



### Three-state candle quality gate

Every persisted candle has a `quality_status`:

- `invalid`: OHLC invariant failure, negative volume or misaligned open timestamp. Stored only in `*_quarantine.csv`.
- `unverified`: structural checks pass, but the candle has not passed explicit same-series source verification. Stored only in `*_unverified.csv`.
- `valid`: structural checks pass and the caller explicitly marks that candle timestamp as source-verified. Only these rows enter the primary backtest CSV.

A clean OHLC shape is not proof that the exchange supplied the correct historical candle. Therefore the downloader does not automatically promote Bitunix rows to `valid`. Cross-venue price proximity is not sufficient verification because venues have different order books and price formation. The current pipeline has no automated same-series verification rule that can safely promote ordinary candles; until that is implemented, the backtest-eligible CSV is expected to contain only its header. This is intentional fail-closed behavior, not a download failure.

The storage API accepts `verified_timestamps` only for a future verification stage with documented evidence. Never pass all downloaded timestamps merely to populate the primary CSV.
