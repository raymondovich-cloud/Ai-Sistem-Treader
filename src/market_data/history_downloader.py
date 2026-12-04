"""Paginated historical candle downloader for Bitunix futures."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Protocol

import httpx

from src.exchange.bitunix_public_client import Candle, BitunixPublicClient, parse_klines

INTERVAL_MS = {
    "1m": 60_000,
    "5m": 300_000,
    "15m": 900_000,
    "30m": 1_800_000,
    "1h": 3_600_000,
    "2h": 7_200_000,
    "4h": 14_400_000,
    "6h": 21_600_000,
    "8h": 28_800_000,
    "12h": 43_200_000,
    "1d": 86_400_000,
    "3d": 259_200_000,
    "1w": 604_800_000,
}


class KlineClient(Protocol):
    async def get_klines(
        self, symbol: str, interval: str, limit: int = 200,
        end_time_ms: int | None = None, price_type: str = "LAST_PRICE",
    ) -> list[Candle]: ...


@dataclass(frozen=True, slots=True)
class HistoryResult:
    candles: list[Candle]
    missing_open_times_ms: list[int]
    duplicate_count: int
    invalid_ohlc_count: int
    request_count: int


def interval_milliseconds(interval: str) -> int:
    try:
        return INTERVAL_MS[interval]
    except KeyError as exc:
        raise ValueError(f"History downloader does not support interval: {interval}") from exc


def find_missing_candles(
    candles: list[Candle], interval: str, start_time_ms: int, end_time_ms: int
) -> list[int]:
    """Return missing candle open times in [start_time_ms, end_time_ms)."""
    step = interval_milliseconds(interval)
    present = {c.open_time_ms for c in candles}
    first = ((start_time_ms + step - 1) // step) * step
    missing: list[int] = []
    timestamp = first
    while timestamp < end_time_ms:
        if timestamp not in present:
            missing.append(timestamp)
        timestamp += step
    return missing


def _is_retryable_http_error(exc: httpx.HTTPStatusError) -> bool:
    return exc.response.status_code in {408, 429, 500, 502, 503, 504}


async def _request_page(
    client: KlineClient,
    symbol: str,
    interval: str,
    limit: int,
    end_time_ms: int,
    retries: int,
    backoff_seconds: float,
    price_type: str,
) -> tuple[list[Candle], int]:
    for attempt in range(retries + 1):
        try:
            page = await client.get_klines(
                symbol=symbol,
                interval=interval,
                limit=limit,
                end_time_ms=end_time_ms,
                price_type=price_type,
            )
            return page, attempt + 1
        except httpx.HTTPStatusError as exc:
            if not _is_retryable_http_error(exc) or attempt >= retries:
                raise
        except (httpx.TimeoutException, httpx.NetworkError):
            if attempt >= retries:
                raise
        await asyncio.sleep(backoff_seconds * (2 ** attempt))
    raise RuntimeError("Unreachable retry state")


async def download_history(
    client: KlineClient,
    symbol: str,
    interval: str,
    start_time_ms: int,
    end_time_ms: int,
    *,
    page_limit: int = 200,
    request_interval_seconds: float = 0.12,
    retries: int = 4,
    backoff_seconds: float = 0.5,
    price_type: str = "LAST_PRICE",
) -> HistoryResult:
    """Download closed candles in [start, end) using Bitunix's exclusive endTime.

    Bitunix documents endTime as an exclusive candle-open-time boundary. It
    documents a maximum page size of 200, but no startTime parameter. Each
    subsequent page therefore moves endTime to the oldest candle returned.
    """
    step = interval_milliseconds(interval)
    if start_time_ms < 0 or end_time_ms <= start_time_ms:
        raise ValueError("Require 0 <= start_time_ms < end_time_ms")
    if start_time_ms % step or end_time_ms % step:
        raise ValueError(f"Start and end must align to {interval} candle boundaries")
    if not 1 <= page_limit <= 200:
        raise ValueError("page_limit must be between 1 and 200")
    if request_interval_seconds < 0 or retries < 0 or backoff_seconds < 0:
        raise ValueError("Pacing, retries and backoff must be non-negative")

    boundary = end_time_ms
    candles_by_time: dict[int, Candle] = {}
    duplicate_count = 0
    request_count = 0

    while boundary > start_time_ms:
        if request_count:
            await asyncio.sleep(request_interval_seconds)

        page, attempts_used = await _request_page(
            client, symbol.upper(), interval, page_limit, boundary,
            retries, backoff_seconds, price_type,
        )
        request_count += attempts_used
        if not page:
            break

        page_times = [c.open_time_ms for c in page]
        oldest = min(page_times)
        if oldest >= boundary:
            raise RuntimeError("Bitunix returned candles outside the exclusive endTime boundary")

        for candle in page:
            if candle.open_time_ms >= end_time_ms or candle.open_time_ms < start_time_ms:
                continue
            if candle.open_time_ms in candles_by_time:
                duplicate_count += 1
            candles_by_time[candle.open_time_ms] = candle

        if oldest <= start_time_ms:
            break
        if oldest >= boundary:
            raise RuntimeError("Historical pagination made no progress")
        boundary = oldest

    candles = [candles_by_time[key] for key in sorted(candles_by_time)]
    missing = find_missing_candles(candles, interval, start_time_ms, end_time_ms)
    return HistoryResult(
        candles=candles,
        missing_open_times_ms=missing,
        duplicate_count=duplicate_count,
        invalid_ohlc_count=sum(not candle.ohlc_valid for candle in candles),
        request_count=request_count,
    )


async def download_bitunix_history(
    symbol: str,
    interval: str,
    start_time_ms: int,
    end_time_ms: int,
    *,
    base_url: str = "https://fapi.bitunix.com",
    price_type: str = "LAST_PRICE",
) -> HistoryResult:
    async with BitunixPublicClient(base_url=base_url) as client:
        return await download_history(
            client, symbol, interval, start_time_ms, end_time_ms, price_type=price_type
        )


@dataclass(frozen=True, slots=True)
class HistoryRecheckResult:
    """Evidence from isolated, repeated requests for malformed candles."""

    candles: list[Candle]
    recovered_count: int
    unresolved_count: int
    details: list[dict]


def _candle_values(candle: Candle) -> tuple:
    return (
        candle.open, candle.high, candle.low, candle.close,
        candle.base_volume, candle.quote_volume,
    )


async def recheck_invalid_candles(
    client: KlineClient,
    candles: list[Candle],
    *,
    price_type: str = "LAST_PRICE",
    repeats: int = 3,
    request_interval_seconds: float = 0.12,
    retries: int = 2,
    backoff_seconds: float = 0.5,
) -> HistoryRecheckResult:
    """Re-fetch each invalid OHLC candle in isolation before allowing recovery.

    A malformed batch result is replaced only when three isolated requests
    return the exact target timestamp with identical, valid OHLC and
    non-negative volumes. Any disagreement or failed request remains
    quarantined. No interpolation or cross-exchange substitution is performed.
    """
    if price_type not in {"LAST_PRICE", "MARK_PRICE"}:
        raise ValueError("price_type must be LAST_PRICE or MARK_PRICE")
    if repeats < 2:
        raise ValueError("At least two isolated rechecks are required")
    if request_interval_seconds < 0:
        raise ValueError("request_interval_seconds must be non-negative")

    ordered = sorted(candles, key=lambda item: item.open_time_ms)
    replacements: dict[int, Candle] = {}
    details: list[dict] = []
    previous_request = False

    for original in ordered:
        if original.ohlc_valid:
            continue
        step = interval_milliseconds(original.interval)
        samples: list[Candle] = []
        sample_errors: list[str] = []
        raw_responses: list[dict] = []

        for _ in range(repeats):
            if previous_request and request_interval_seconds:
                await asyncio.sleep(request_interval_seconds)
            previous_request = True
            try:
                raw_getter = getattr(client, "get_klines_raw", None)
                raw_payload = None
                if callable(raw_getter):
                    raw_payload = await raw_getter(
                        symbol=original.symbol,
                        interval=original.interval,
                        limit=1,
                        end_time_ms=original.open_time_ms + step,
                        price_type=price_type,
                    )
                    page = parse_klines(
                        raw_payload, original.symbol, original.interval
                    )
                else:
                    page, _ = await _request_page(
                        client=client,
                        symbol=original.symbol,
                        interval=original.interval,
                        limit=1,
                        end_time_ms=original.open_time_ms + step,
                        retries=retries,
                        backoff_seconds=backoff_seconds,
                        price_type=price_type,
                    )
                match = next(
                    (row for row in page if row.open_time_ms == original.open_time_ms),
                    None,
                )
                raw_rows = (
                    raw_payload.get("data", [])
                    if isinstance(raw_payload, dict) else []
                )
                raw_match = next(
                    (row for row in raw_rows
                     if isinstance(row, dict)
                     and str(row.get("time")) == str(original.open_time_ms)),
                    None,
                )
                raw_responses.append({
                    "code": raw_payload.get("code") if isinstance(raw_payload, dict) else None,
                    "msg": raw_payload.get("msg") if isinstance(raw_payload, dict) else None,
                    "target_row": raw_match,
                })
                if match is None:
                    sample_errors.append("target_timestamp_not_returned")
                else:
                    samples.append(match)
            except (httpx.HTTPError, ValueError, RuntimeError) as exc:
                sample_errors.append(f"{type(exc).__name__}: {exc}")

        sample_values = [_candle_values(row) for row in samples]
        all_identical = (
            len(samples) == repeats
            and len(set(sample_values)) == 1
        )
        all_valid = all(
            row.ohlc_valid and row.base_volume >= 0 and row.quote_volume >= 0
            for row in samples
        )
        recovered = all_identical and all_valid
        if recovered:
            replacements[original.open_time_ms] = samples[0]

        details.append({
            "open_time_ms": original.open_time_ms,
            "price_type": price_type,
            "repeats_requested": repeats,
            "responses_received": len(samples),
            "raw_responses": raw_responses,
            "samples": [
                {
                    "open": str(row.open), "high": str(row.high),
                    "low": str(row.low), "close": str(row.close),
                    "base_volume": str(row.base_volume),
                    "quote_volume": str(row.quote_volume),
                    "ohlc_valid": row.ohlc_valid,
                }
                for row in samples
            ],
            "errors": sample_errors,
            "identical_responses": all_identical,
            "all_responses_valid": all_valid,
            "status": (
                "recovered" if recovered else
                "persistent_invalid" if len(samples) == repeats and all_identical and not all_valid else
                "inconsistent_responses" if len(samples) >= 2 and not all_identical else
                "unresolved"
            ),
        })

    final_candles = [replacements.get(row.open_time_ms, row) for row in ordered]
    return HistoryRecheckResult(
        candles=final_candles,
        recovered_count=len(replacements),
        unresolved_count=len(details) - len(replacements),
        details=details,
    )


async def recheck_bitunix_history(
    symbol: str,
    interval: str,
    candles: list[Candle],
    *,
    base_url: str = "https://fapi.bitunix.com",
    price_type: str = "LAST_PRICE",
    repeats: int = 3,
) -> HistoryRecheckResult:
    """Run isolated historical checks using a fresh public Bitunix client."""
    async with BitunixPublicClient(base_url=base_url) as client:
        return await recheck_invalid_candles(
            client, candles, price_type=price_type, repeats=repeats
        )
