"""Fetch the initial symbol/timeframe market-data snapshot."""

from __future__ import annotations

from src.config.settings import settings
from src.exchange.bitunix_public_client import BitunixPublicClient
from src.market_data.watchlist import DEFAULT_CANDLE_LIMIT, TIMEFRAMES, WATCHLIST


async def collect_market_snapshot() -> None:
    async with BitunixPublicClient(base_url=settings.bitunix_base_url) as client:
        tickers = await client.get_tickers(list(WATCHLIST))
        ticker_by_symbol = {ticker.symbol: ticker for ticker in tickers}

        print("BITUNIX FUTURES MARKET SNAPSHOT")
        for symbol in WATCHLIST:
            ticker = ticker_by_symbol.get(symbol)
            if ticker is None:
                print(f"{symbol}: ticker not returned by exchange")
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
                latest = candles[-1] if candles else None
                if latest is None:
                    print(f"  {timeframe}: no candles returned")
                    continue
                print(
                    f"  {timeframe}: candles={len(candles)} "
                    f"last_closed={latest.close} "
                    f"open_time_ms={latest.open_time_ms} "
                    f"invalid_ohlc={sum(not candle.ohlc_valid for candle in candles)}"
                )
