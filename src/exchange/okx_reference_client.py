"""Public OKX V5 USDT-margined perpetual-swap Kline reference client.

Diagnostic only: OKX candles are never merged into Bitunix history.
"""
from __future__ import annotations

import asyncio
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from src.exchange.bitunix_public_client import Candle
from src.market_data.history_downloader import interval_milliseconds

OKX_BASE_URL = "https://www.okx.com"
OKX_INSTRUMENTS = {
    "BTCUSDT": "BTC-USDT-SWAP",
    "ETHUSDT": "ETH-USDT-SWAP",
    "SOLUSDT": "SOL-USDT-SWAP",
}
OKX_INTERVALS = {"15m": "15m", "1h": "1H"}


def parse_okx_klines(rows: Any, symbol: str, interval: str) -> list[Candle]:
    """Parse [ts,o,h,l,c,vol,volCcy,volCcyQuote,confirm] rows."""
    if not isinstance(rows, list):
        raise ValueError("OKX kline data must be a list")
    parsed: dict[int, Candle] = {}
    for row in rows:
        if not isinstance(row, list) or len(row) < 9:
            raise ValueError("OKX kline row must contain at least 9 fields")
        try:
            timestamp = int(row[0])
            values = [Decimal(str(value)) for value in row[1:8]]
        except (ValueError, TypeError, InvalidOperation) as exc:
            raise ValueError(f"Invalid OKX kline row: {row!r}") from exc
        if timestamp < 0 or not all(value.is_finite() for value in values):
            raise ValueError("OKX kline contains invalid timestamp or non-finite values")
        open_price, high, low, close, _contract_volume, base_volume, quote_volume = values
        if base_volume < 0 or quote_volume < 0:
            raise ValueError("OKX kline contains negative volume")
        if str(row[8]) != "1":
            continue
        parsed[timestamp] = Candle(
            symbol=symbol.upper(), interval=interval, open_time_ms=timestamp,
            open=open_price, high=high, low=low, close=close,
            base_volume=base_volume, quote_volume=quote_volume,
        )
    return [parsed[key] for key in sorted(parsed)]


async def download_okx_history(
    symbol: str,
    interval: str,
    start_time_ms: int,
    end_time_ms: int,
    *,
    client: httpx.AsyncClient | None = None,
    base_url: str = OKX_BASE_URL,
    page_limit: int = 100,
    request_interval_seconds: float = 0.12,
    retries: int = 3,
) -> list[Candle]:
    """Download confirmed SWAP trade-price candles in [start, end), paging backward."""
    if interval not in OKX_INTERVALS:
        raise ValueError(f"Unsupported OKX interval: {interval}")
    step = interval_milliseconds(interval)
    if start_time_ms < 0 or end_time_ms <= start_time_ms:
        raise ValueError("Require 0 <= start_time_ms < end_time_ms")
    if start_time_ms % step or end_time_ms % step:
        raise ValueError(f"Start and end must align to {interval} boundaries")
    if not 1 <= page_limit <= 100:
        raise ValueError("page_limit must be between 1 and 100")
    if request_interval_seconds < 0 or retries < 0:
        raise ValueError("Pacing and retries must be non-negative")
    try:
        instrument = OKX_INSTRUMENTS[symbol.upper()]
    except KeyError as exc:
        raise ValueError(f"Unsupported OKX USDT perpetual symbol: {symbol}") from exc

    owns_client = client is None
    http = client or httpx.AsyncClient(
        base_url=base_url.rstrip("/"), timeout=httpx.Timeout(15.0)
    )
    try:
        cursor = end_time_ms
        collected: dict[int, Candle] = {}
        previous_oldest: int | None = None
        while cursor > start_time_ms:
            params = {
                "instId": instrument, "bar": OKX_INTERVALS[interval],
                "after": str(cursor), "limit": str(page_limit),
            }
            for attempt in range(retries + 1):
                try:
                    response = await http.get("/api/v5/market/history-candles", params=params)
                    response.raise_for_status()
                    payload = response.json()
                    if not isinstance(payload, dict):
                        raise ValueError("OKX response must be a JSON object")
                    if payload.get("code") != "0":
                        raise RuntimeError(
                            f"OKX API error {payload.get('code')}: {payload.get('msg', 'unknown error')}"
                        )
                    page = parse_okx_klines(payload.get("data"), symbol, interval)
                    break
                except httpx.HTTPStatusError as exc:
                    retryable = exc.response.status_code in {408, 429, 500, 502, 503, 504}
                    if not retryable or attempt >= retries:
                        raise
                except (httpx.TimeoutException, httpx.NetworkError):
                    if attempt >= retries:
                        raise
                await asyncio.sleep(0.5 * (2 ** attempt))
            if not page:
                break
            for candle in page:
                if start_time_ms <= candle.open_time_ms < end_time_ms:
                    collected[candle.open_time_ms] = candle
            oldest = min(c.open_time_ms for c in page)
            if previous_oldest is not None and oldest >= previous_oldest:
                raise RuntimeError("OKX pagination did not move to older candles")
            if oldest <= start_time_ms:
                break
            previous_oldest = oldest
            cursor = oldest
            if cursor > start_time_ms:
                await asyncio.sleep(request_interval_seconds)
        return [collected[key] for key in sorted(collected)]
    finally:
        if owns_client:
            await http.aclose()
