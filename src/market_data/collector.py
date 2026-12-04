"""Fetch the initial Bybit USDT-linear market-data snapshot."""

from __future__ import annotations

from src.config.settings import settings
from src.exchange.bybit_public_client import BybitPublicClient
from src.market_data.timeframes import interval_milliseconds
from src.market_data.watchlist import DEFAULT_CANDLE_LIMIT, TIMEFRAMES, WATCHLIST


async def collect_market_snapshot() -> None:
    async with BybitPublicClient(base_url=settings.bybit_base_url) as client:
        tickers = await client.get_tickers(list(WATCHLIST))
        ticker_by_symbol = {ticker.symbol: ticker for ticker in tickers}

        print("BYBIT USDT LINEAR FUTURES MARKET SNAPSHOT")
        for symbol in WATCHLIST:
            ticker = ticker_by_symbol.get(symbol)
            if ticker is None:
                print(f"{symbol}: ticker not returned by Bybit")
                continue
            print(
                f"{symbol} | last={ticker.last_price} | mark={ticker.mark_price} "
                f"| quote_volume_24h={ticker.quote_volume_24h}"
            )

            for timeframe in TIMEFRAMES:
                candles = await client.get_klines(
                    symbol=symbol,
                    interval=timeframe,
                    limit=DEFAULT_CANDLE_LIMIT,
                )
                now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
                step_ms = interval_milliseconds(timeframe)
                closed = [c for c in candles if c.open_time_ms + step_ms <= now_ms]
                latest_closed = closed[-1] if closed else None
                if latest_closed is None:
                    print(f"  {timeframe}: insufficient candles to identify latest closed bar")
                    continue
                print(
                    f"  {timeframe}: candles={len(candles)} "
                    f"last_closed={latest_closed.close} "
                    f"open_time_ms={latest_closed.open_time_ms} "
                    f"invalid_ohlc={sum(not candle.ohlc_valid for candle in candles)}"
                )
