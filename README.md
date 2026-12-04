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

CSV files are written to `data/market_history/<SYMBOL>_<INTERVAL>.csv`. The primary CSV now contains only candles passing the OHLC invariant; rejected rows are retained separately as `*_quarantine.csv`.
Columns: `timestamp` (ISO-8601 UTC), `timestamp_ms`, `symbol`, `interval`,
`open`, `high`, `low`, `close`, `base_volume`, `quote_volume`, `ohlc_valid`.
The downloader reports duplicate rows, missing candle open times and OHLC
inconsistencies. It preserves exchange-returned candles but marks invalid
OHLC rows as `ohlc_valid=false`; strategy and backtest code must exclude or
explicitly handle those rows. It does not silently fill gaps or synthesize candles.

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

The history CLI writes valid OHLC rows to the regular CSV. Invalid OHLC rows are preserved in a sibling `*_quarantine.csv` file for investigation and are excluded from the clean backtest input. No prices are interpolated, no candles are synthesized, and no other exchange's prices are substituted. Missing timestamps remain missing and are reported.

A dataset is eligible for a first backtest only when:
1. its source and price type are explicit (`Bitunix / LAST_PRICE`);
2. timestamps are unique, interval-aligned and UTC;
3. the requested range has no unexplained gaps;
4. every included candle passes OHLC and volume checks;
5. the raw/quarantine files are retained for auditability.

The historical anomaly is **not yet root-caused**. Until repeated REST samples and a same-period independent reference establish the scope, treat Bitunix rows that fail OHLC validation as untrusted and keep them out of strategy calculations.
