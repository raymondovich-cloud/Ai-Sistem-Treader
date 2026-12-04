"""Public Bybit V5 REST client for USDT linear perpetual market data.

Only public market-data endpoints are implemented. No credentials, private
account endpoints, or order execution are present.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from src.exchange.bybit_reference_client import BYBIT_INTERVALS, parse_bybit_klines
from src.market_data.models import Candle, Ticker

BYBIT_BASE_URL = "https://api.bybit.com"


def _decimal(value: Any, field: str) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"Invalid Bybit numeric value for {field}: {value!r}") from exc
    if not parsed.is_finite():
        raise ValueError(f"Non-finite Bybit numeric value for {field}: {value!r}")
    return parsed


class BybitAPIError(RuntimeError):
    """Raised when Bybit returns a non-zero V5 retCode."""


class BybitPublicClient:
    """Async public-data client for Bybit USDT linear perpetual contracts."""

    def __init__(
        self,
        base_url: str = BYBIT_BASE_URL,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._owns_client = client is None
        self._http = client or httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(15.0),
            headers={"User-Agent": "Ai-Sistem-Treader/1.0"},
        )

    async def __aenter__(self) -> "BybitPublicClient":
        return self

    async def __aexit__(self, exc_type, exc, traceback) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self._http.aclose()

    async def _get_result(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        response = await self._http.get(path, params=params)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Bybit response must be a JSON object")
        if payload.get("retCode") != 0:
            raise BybitAPIError(
                f"Bybit API error {payload.get('retCode')}: "
                f"{payload.get('retMsg', 'unknown error')}"
            )
        result = payload.get("result")
        if not isinstance(result, dict):
            raise ValueError("Bybit response result must be an object")
        return result

    async def get_klines(
        self,
        symbol: str,
        interval: str,
        limit: int = 200,
    ) -> list[Candle]:
        if interval not in BYBIT_INTERVALS:
            raise ValueError(f"Unsupported Bybit interval: {interval}")
        if not 1 <= limit <= 1000:
            raise ValueError("Bybit kline limit must be between 1 and 1000")
        result = await self._get_result(
            "/v5/market/kline",
            {
                "category": "linear",
                "symbol": symbol.upper(),
                "interval": BYBIT_INTERVALS[interval],
                "limit": limit,
            },
        )
        return parse_bybit_klines(result.get("list"), symbol, interval)

    async def get_tickers(self, symbols: list[str]) -> list[Ticker]:
        tickers: list[Ticker] = []
        for symbol in symbols:
            result = await self._get_result(
                "/v5/market/tickers",
                {"category": "linear", "symbol": symbol.upper()},
            )
            rows = result.get("list")
            if not isinstance(rows, list):
                raise ValueError("Bybit ticker result.list must be a list")
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError("Bybit ticker row must be an object")
                tickers.append(Ticker(
                    symbol=str(row.get("symbol", symbol)).upper(),
                    last_price=_decimal(row["lastPrice"], "lastPrice"),
                    mark_price=_decimal(row["markPrice"], "markPrice"),
                    quote_volume_24h=_decimal(row["turnover24h"], "turnover24h"),
                    base_volume_24h=_decimal(row["volume24h"], "volume24h"),
                ))
        return tickers
