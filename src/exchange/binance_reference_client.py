"""Public Binance USD-M Futures Kline reference client.

This client is diagnostic only. Binance candles are never merged into Bitunix
history because the venues have different order books and price formation.
"""
from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Any

import httpx

from src.exchange.bitunix_public_client import Candle
from src.market_data.history_downloader import interval_milliseconds


def parse_binance_klines(rows: Any, symbol: str, interval: str) -> list[Candle]:
    if not isinstance(rows, list):
        raise ValueError("Binance kline response must be a list")
    parsed: dict[int, Candle] = {}
    for row in rows:
        if not isinstance(row, list) or len(row) < 8:
            raise ValueError("Binance kline row must contain at least 8 fields")
        timestamp = int(row[0])
        candle = Candle(
            symbol=symbol.upper(),
            interval=interval,
            open_time_ms=timestamp,
            open=Decimal(str(row[1])),
            high=Decimal(str(row[2])),
            low=Decimal(str(row[3])),
            close=Decimal(str(row[4])),
            base_volume=Decimal(str(row[5])),
            quote_volume=Decimal(str(row[7])),
        )
        values = (candle.open, candle.high, candle.low, candle.close,
                  candle.base_volume, candle.quote_volume)
        if not all(value.is_finite() for value in values):
            raise ValueError("Binance kline contains a non-finite numeric field")
        if candle.base_volume < 0 or candle.quote_volume < 0:
            raise ValueError("Binance kline contains negative volume")
        parsed[timestamp] = candle
    return [parsed[key] for key in sorted(parsed)]


async def download_binance_history(
    symbol: str,
    interval: str,
    start_time_ms: int,
    end_time_ms: int,
    *,
    client: httpx.AsyncClient | None = None,
    request_interval_seconds: float = 0.25,
) -> list[Candle]:
    """Download [start, end) by Binance startTime pagination, max 1500/page."""
    step = interval_milliseconds(interval)
    if start_time_ms < 0 or end_time_ms <= start_time_ms:
        raise ValueError("Require 0 <= start_time_ms < end_time_ms")
    if start_time_ms % step or end_time_ms % step:
        raise ValueError(f"Start and end must align to {interval} boundaries")
    if request_interval_seconds < 0:
        raise ValueError("request_interval_seconds must be non-negative")

    owns_client = client is None
    http = client or httpx.AsyncClient(
        base_url="https://fapi.binance.com",
        timeout=httpx.Timeout(15.0),
    )
    try:
        cursor = start_time_ms
        collected: dict[int, Candle] = {}
        while cursor < end_time_ms:
            response = await http.get(
                "/fapi/v1/klines",
                params={
                    "symbol": symbol.upper(),
                    "interval": interval,
                    "startTime": cursor,
                    "endTime": end_time_ms - 1,
                    "limit": 1500,
                },
            )
            response.raise_for_status()
            page = parse_binance_klines(response.json(), symbol, interval)
            if not page:
                break
            for candle in page:
                if start_time_ms <= candle.open_time_ms < end_time_ms:
                    collected[candle.open_time_ms] = candle
            newest = max(c.open_time_ms for c in page)
            if newest < cursor:
                raise RuntimeError("Binance pagination moved backwards")
            next_cursor = newest + step
            if next_cursor <= cursor:
                raise RuntimeError("Binance pagination made no progress")
            cursor = next_cursor
            if len(page) < 1500:
                break
            if cursor < end_time_ms:
                await asyncio.sleep(request_interval_seconds)
        return [collected[key] for key in sorted(collected)]
    finally:
        if owns_client:
            await http.aclose()
