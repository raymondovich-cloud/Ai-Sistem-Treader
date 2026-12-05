"""Public Bybit V5 linear-contract Kline history downloader.

This is the primary historical source for the bot. Independent exchanges are
used only for diagnostics and are never merged into Bybit candles.
"""
from __future__ import annotations

import asyncio
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from src.market_data.models import Candle
from src.market_data.timeframes import interval_milliseconds

BYBIT_BASE_URL = "https://api.bybit.com"
BYBIT_INTERVALS = {
    "1m": "1", "5m": "5", "15m": "15", "30m": "30",
    "1h": "60", "2h": "120", "4h": "240", "6h": "360",
    "12h": "720", "1d": "D", "1w": "W",
}


def parse_bybit_klines(rows: Any, symbol: str, interval: str) -> list[Candle]:
    """Parse Bybit V5 result.list rows (startTime, OHLC, volume, turnover)."""
    if not isinstance(rows, list):
        raise ValueError("Bybit kline result.list must be a list")
    parsed: dict[int, Candle] = {}
    for row in rows:
        if not isinstance(row, list) or len(row) < 7:
            raise ValueError("Bybit kline row must contain at least 7 fields")
        try:
            timestamp = int(row[0])
            values = [Decimal(str(value)) for value in row[1:7]]
        except (ValueError, TypeError, InvalidOperation) as exc:
            raise ValueError(f"Invalid Bybit kline row: {row!r}") from exc
        if timestamp < 0 or not all(value.is_finite() for value in values):
            raise ValueError("Bybit kline contains invalid timestamp or non-finite values")
        open_price, high, low, close, base_volume, quote_volume = values
        if base_volume < 0 or quote_volume < 0:
            raise ValueError("Bybit kline contains negative volume")
        parsed[timestamp] = Candle(
            symbol=symbol.upper(), interval=interval, open_time_ms=timestamp,
            open=open_price, high=high, low=low, close=close,
            base_volume=base_volume, quote_volume=quote_volume,
        )
    return [parsed[key] for key in sorted(parsed)]


async def download_bybit_history(
    symbol: str,
    interval: str,
    start_time_ms: int,
    end_time_ms: int,
    *,
    client: httpx.AsyncClient | None = None,
    base_url: str = BYBIT_BASE_URL,
    page_limit: int = 1000,
    request_interval_seconds: float = 0.12,
    retries: int = 3,
) -> list[Candle]:
    """Download linear USDT-contract candles in [start, end), paging backward.

    Bybit returns each page newest-first. The end parameter is set to one
    millisecond before the oldest candle on the preceding page to avoid
    requesting that candle twice; local filtering enforces the half-open range.
    """
    if interval not in BYBIT_INTERVALS:
        raise ValueError(f"Unsupported Bybit interval: {interval}")
    step = interval_milliseconds(interval)
    if start_time_ms < 0 or end_time_ms <= start_time_ms:
        raise ValueError("Require 0 <= start_time_ms < end_time_ms")
    if start_time_ms % step or end_time_ms % step:
        raise ValueError(f"Start and end must align to {interval} boundaries")
    if not 1 <= page_limit <= 1000:
        raise ValueError("page_limit must be between 1 and 1000")
    if request_interval_seconds < 0 or retries < 0:
        raise ValueError("Pacing and retries must be non-negative")
    normalized_base_url = base_url.rstrip("/")
    if not normalized_base_url.startswith(("https://", "http://")):
        raise ValueError("Bybit base URL must use http:// or https://")

    owns_client = client is None
    http = client or httpx.AsyncClient(
        base_url=normalized_base_url, timeout=httpx.Timeout(15.0)
    )
    try:
        cursor_end = end_time_ms - 1
        collected: dict[int, Candle] = {}
        previous_oldest: int | None = None
        while cursor_end >= start_time_ms:
            params = {
                "category": "linear",
                "symbol": symbol.upper(),
                "interval": BYBIT_INTERVALS[interval],
                "start": start_time_ms,
                "end": cursor_end,
                "limit": page_limit,
            }
            for attempt in range(retries + 1):
                try:
                    response = await http.get("/v5/market/kline", params=params)
                    response.raise_for_status()
                    payload = response.json()
                    if not isinstance(payload, dict):
                        raise ValueError("Bybit response must be a JSON object")
                    if payload.get("retCode") != 0:
                        raise RuntimeError(
                            f"Bybit API error {payload.get('retCode')}: "
                            f"{payload.get('retMsg', 'unknown error')}"
                        )
                    result = payload.get("result")
                    if not isinstance(result, dict):
                        raise ValueError("Bybit response result must be an object")
                    page = parse_bybit_klines(result.get("list"), symbol, interval)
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
                raise RuntimeError("Bybit pagination did not move to older candles")
            if oldest <= start_time_ms:
                break
            previous_oldest = oldest
            cursor_end = oldest - 1
            if cursor_end >= start_time_ms:
                await asyncio.sleep(request_interval_seconds)

        return [collected[key] for key in sorted(collected)]
    finally:
        if owns_client:
            await http.aclose()
