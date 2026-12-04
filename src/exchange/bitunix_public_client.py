"""Unauthenticated REST client for Bitunix USDT-margined futures market data.

This module deliberately contains no private endpoints or order execution.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx


@dataclass(frozen=True, slots=True)
class Candle:
    symbol: str
    interval: str
    open_time_ms: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    base_volume: Decimal
    quote_volume: Decimal

    @property
    def ohlc_valid(self) -> bool:
        """Whether high/low contain both open and close prices."""
        return (
            self.high >= max(self.open, self.close)
            and self.low <= min(self.open, self.close)
            and self.high >= self.low
        )


@dataclass(frozen=True, slots=True)
class Ticker:
    symbol: str
    last_price: Decimal
    mark_price: Decimal
    quote_volume_24h: Decimal
    base_volume_24h: Decimal


class BitunixAPIError(RuntimeError):
    """Raised when Bitunix returns an unsuccessful API response."""


def _decimal(value: Any, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"Invalid numeric value for {field}: {value!r}") from exc
    if not result.is_finite():
        raise ValueError(f"Non-finite numeric value for {field}: {value!r}")
    return result


def parse_klines(payload: dict[str, Any], symbol: str, interval: str) -> list[Candle]:
    """Validate and normalize Bitunix kline response into ascending UTC timestamps."""
    if payload.get("code") != 0:
        raise BitunixAPIError(
            f"Bitunix API error {payload.get('code')}: {payload.get('msg', 'unknown error')}"
        )

    rows = payload.get("data")
    if not isinstance(rows, list):
        raise ValueError("Bitunix kline response field 'data' must be a list")

    candles_by_time: dict[int, Candle] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Each kline row must be an object")
        try:
            open_time_ms = int(row["time"])
            if open_time_ms < 0:
                raise ValueError("Candle timestamp cannot be negative")
            candle = Candle(
                symbol=symbol,
                interval=interval,
                open_time_ms=open_time_ms,
                open=_decimal(row["open"], "open"),
                high=_decimal(row["high"], "high"),
                low=_decimal(row["low"], "low"),
                close=_decimal(row["close"], "close"),
                base_volume=_decimal(row["baseVol"], "baseVol"),
                quote_volume=_decimal(row["quoteVol"], "quoteVol"),
            )
        except KeyError as exc:
            raise ValueError(f"Missing kline field: {exc.args[0]}") from exc

        if candle.base_volume < 0 or candle.quote_volume < 0:
            raise ValueError("Kline volumes cannot be negative")
        candles_by_time[open_time_ms] = candle

    return [candles_by_time[key] for key in sorted(candles_by_time)]


class BitunixPublicClient:
    """Small async client for public futures market-data endpoints."""

    def __init__(
        self,
        base_url: str = "https://fapi.bitunix.com",
        timeout_seconds: float = 10.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._client = client or httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(timeout_seconds),
            limits=httpx.Limits(max_connections=5, max_keepalive_connections=2),
        )
        self._owns_client = client is None

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> "BitunixPublicClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        response = await self._client.get(path, params=params)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Bitunix response must be a JSON object")
        return payload

    async def get_klines_raw(
        self,
        symbol: str,
        interval: str,
        limit: int = 200,
        end_time_ms: int | None = None,
        price_type: str = "LAST_PRICE",
    ) -> dict[str, Any]:
        """Return the decoded Kline API payload without normalizing its rows.

        This diagnostic surface preserves the exact field names and string
        values received from the HTTP JSON response for data-quality audits.
        """
        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        if interval not in {"1m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d", "3d", "1w", "1M"}:
            raise ValueError(f"Unsupported Bitunix kline interval: {interval}")
        if price_type not in {"LAST_PRICE", "MARK_PRICE"}:
            raise ValueError("price_type must be LAST_PRICE or MARK_PRICE")

        params: dict[str, Any] = {
            "symbol": symbol.upper(),
            "interval": interval,
            "limit": limit,
            "type": price_type,
        }
        if end_time_ms is not None:
            params["endTime"] = end_time_ms

        return await self._get("/api/v1/futures/market/kline", params)

    async def get_klines(
        self,
        symbol: str,
        interval: str,
        limit: int = 200,
        end_time_ms: int | None = None,
        price_type: str = "LAST_PRICE",
    ) -> list[Candle]:
        """Fetch up to 200 closed candles; end_time_ms is an exclusive boundary."""
        payload = await self.get_klines_raw(
            symbol, interval, limit, end_time_ms, price_type
        )
        return parse_klines(payload, symbol.upper(), interval)

    async def get_tickers(self, symbols: list[str] | None = None) -> list[Ticker]:
        params = {"symbols": ",".join(s.upper() for s in symbols)} if symbols else None
        payload = await self._get("/api/v1/futures/market/tickers", params)
        if payload.get("code") != 0:
            raise BitunixAPIError(
                f"Bitunix API error {payload.get('code')}: {payload.get('msg', 'unknown error')}"
            )
        rows = payload.get("data")
        if not isinstance(rows, list):
            raise ValueError("Bitunix ticker response field 'data' must be a list")
        return [
            Ticker(
                symbol=str(row["symbol"]),
                last_price=_decimal(row["lastPrice"], "lastPrice"),
                mark_price=_decimal(row["markPrice"], "markPrice"),
                quote_volume_24h=_decimal(row["quoteVol"], "quoteVol"),
                base_volume_24h=_decimal(row["baseVol"], "baseVol"),
            )
            for row in rows
        ]

    async def get_trading_pairs(self, symbols: list[str] | None = None) -> list[dict[str, Any]]:
        params = {"symbols": ",".join(s.upper() for s in symbols)} if symbols else None
        payload = await self._get("/api/v1/futures/market/trading_pairs", params)
        if payload.get("code") != 0:
            raise BitunixAPIError(
                f"Bitunix API error {payload.get('code')}: {payload.get('msg', 'unknown error')}"
            )
        rows = payload.get("data")
        if not isinstance(rows, list):
            raise ValueError("Bitunix trading-pairs response field 'data' must be a list")
        return rows
