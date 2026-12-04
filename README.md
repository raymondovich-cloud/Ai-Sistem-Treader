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
