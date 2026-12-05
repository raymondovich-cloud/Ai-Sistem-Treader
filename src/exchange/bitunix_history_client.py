"""Public Bitunix USDT-M futures K-line history downloader.

Bitunix documents endTime as an exclusive candle-open boundary and pages
backward by limit. It does not document a guaranteed maximum historical
retention window; callers must inspect gap reports rather than assume coverage.
"""
from __future__ import annotations

import asyncio
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from src.market_data.models import Candle
from src.market_data.timeframes import interval_milliseconds

BITUNIX_BASE_URL = "https://fapi.bitunix.com"
BITUNIX_INTERVALS = {"15m": "15m", "1h": "1h"}
MAX_PAGE_LIMIT = 200


def parse_bitunix_klines(rows: Any, symbol: str, interval: str) -> list[Candle]:
    if not isinstance(rows, list):
        raise ValueError("Bitunix response data must be a list")
    parsed: dict[int, Candle] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Bitunix kline row must be an object")
        try:
            timestamp = int(row["time"])
            values = [Decimal(str(row[key])) for key in
                      ("open", "high", "low", "close", "baseVol", "quoteVol")]
        except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
            raise ValueError(f"Invalid Bitunix kline row: {row!r}") from exc
        if timestamp < 0 or not all(value.is_finite() for value in values):
            raise ValueError("Bitunix kline contains invalid timestamp or non-finite values")
        open_price, high, low, close, base_volume, quote_volume = values
        if base_volume < 0 or quote_volume < 0:
            raise ValueError("Bitunix kline contains negative volume")
        parsed[timestamp] = Candle(
            symbol=symbol.upper(), interval=interval, open_time_ms=timestamp,
            open=open_price, high=high, low=low, close=close,
            base_volume=base_volume, quote_volume=quote_volume,
        )
    return [parsed[key] for key in sorted(parsed)]


async def download_bitunix_history(
    symbol: str, interval: str, start_time_ms: int, end_time_ms: int, *,
    client: httpx.AsyncClient | None = None,
    base_url: str = BITUNIX_BASE_URL, page_limit: int = MAX_PAGE_LIMIT,
    request_interval_seconds: float = 0.12, retries: int = 3,
) -> list[Candle]:
    """Download [start, end), walking backward with exclusive endTime."""
    if interval not in BITUNIX_INTERVALS:
        raise ValueError(f"Unsupported Bitunix interval: {interval}")
    step = interval_milliseconds(interval)
    if start_time_ms < 0 or end_time_ms <= start_time_ms:
        raise ValueError("Require 0 <= start_time_ms < end_time_ms")
    if start_time_ms % step or end_time_ms % step:
        raise ValueError(f"Start and end must align to {interval} boundaries")
    if not 1 <= page_limit <= MAX_PAGE_LIMIT:
        raise ValueError(f"page_limit must be between 1 and {MAX_PAGE_LIMIT}")
    if request_interval_seconds < 0 or retries < 0:
        raise ValueError("Pacing and retries must be non-negative")

    owns_client = client is None
    http = client or httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=15.0)
    try:
        cursor = end_time_ms
        collected: dict[int, Candle] = {}
        previous_oldest: int | None = None
        while cursor > start_time_ms:
            params = {"symbol": symbol.upper(), "interval": BITUNIX_INTERVALS[interval],
                      "endTime": cursor, "limit": page_limit, "type": "LAST_PRICE"}
            for attempt in range(retries + 1):
                try:
                    response = await http.get("/api/v1/futures/market/kline", params=params)
                    response.raise_for_status()
                    payload = response.json()
                    if not isinstance(payload, dict):
                        raise ValueError("Bitunix response must be a JSON object")
                    if payload.get("code") != 0:
                        raise RuntimeError(
                            f"Bitunix API error {payload.get('code')}: {payload.get('msg', 'unknown error')}"
                        )
                    page = parse_bitunix_klines(payload.get("data"), symbol, interval)
                    break
                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code not in {408, 429, 500, 502, 503, 504} or attempt >= retries:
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
                raise RuntimeError("Bitunix pagination did not move to older candles")
            if oldest <= start_time_ms:
                break
            previous_oldest = oldest
            # endTime is exclusive: the oldest returned candle is excluded
            # from the next page, avoiding a duplicate boundary candle.
            cursor = oldest
            if cursor > start_time_ms:
                await asyncio.sleep(request_interval_seconds)
        return [collected[key] for key in sorted(collected)]
    finally:
        if owns_client:
            await http.aclose()
