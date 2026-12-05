from __future__ import annotations

import httpx
import pytest

from src.exchange.bitunix_history_client import download_bitunix_history, parse_bitunix_klines

STEP = 900_000


def row(ts):
    return {"time": ts, "open": "10", "high": "12", "low": "9",
            "close": "11", "baseVol": "2", "quoteVol": "22"}


class MockResponse:
    def __init__(self, payload, status=200):
        self.payload, self.status = payload, status
    def raise_for_status(self):
        if self.status >= 400:
            request = httpx.Request("GET", "https://fapi.bitunix.com/test")
            response = httpx.Response(self.status, request=request)
            raise httpx.HTTPStatusError("http error", request=request, response=response)
    def json(self):
        return self.payload


class MockClient:
    def __init__(self, handler):
        self.handler, self.calls = handler, []
    async def get(self, path, params):
        self.calls.append(dict(params))
        return self.handler(params, len(self.calls))


def ok(data):
    return {"code": 0, "msg": "Success", "data": data}


def test_parse_deduplicates_and_sorts():
    candles = parse_bitunix_klines([row(2 * STEP), row(STEP), row(STEP)], "BTCUSDT", "15m")
    assert [c.open_time_ms for c in candles] == [STEP, 2 * STEP]


@pytest.mark.asyncio
async def test_backward_pagination_and_exclusive_boundaries():
    start, end = 0, 4 * STEP
    def handler(params, call):
        assert params["endTime"] == (end if call == 1 else 2 * STEP)
        return MockResponse(ok([row(3 * STEP), row(2 * STEP)]) if call == 1
                            else ok([row(2 * STEP), row(STEP), row(0)]))
    client = MockClient(handler)
    candles = await download_bitunix_history("BTCUSDT", "15m", start, end,
        client=client, page_limit=2, request_interval_seconds=0)
    assert [c.open_time_ms for c in candles] == [0, STEP, 2 * STEP, 3 * STEP]
    assert len(client.calls) == 2


@pytest.mark.asyncio
async def test_filters_outside_half_open_range():
    client = MockClient(lambda p, n: MockResponse(ok([row(0), row(STEP), row(2*STEP)])))
    candles = await download_bitunix_history("ETHUSDT", "15m", STEP, 2*STEP,
        client=client, request_interval_seconds=0)
    assert [c.open_time_ms for c in candles] == [STEP]


@pytest.mark.asyncio
async def test_empty_page_stops():
    client = MockClient(lambda p, n: MockResponse(ok([])))
    assert await download_bitunix_history("SOLUSDT", "1h", 0, 3_600_000,
        client=client, request_interval_seconds=0) == []
    assert len(client.calls) == 1


@pytest.mark.asyncio
async def test_api_error_is_reported():
    client = MockClient(lambda p, n: MockResponse({"code": 10001, "msg": "bad params", "data": []}))
    with pytest.raises(RuntimeError, match="Bitunix API error"):
        await download_bitunix_history("BTCUSDT", "15m", 0, STEP,
            client=client, request_interval_seconds=0)


@pytest.mark.asyncio
async def test_retryable_http_error_then_success(monkeypatch):
    import src.exchange.bitunix_history_client as module
    sleeps = []
    async def fake_sleep(value):
        sleeps.append(value)
    monkeypatch.setattr(module.asyncio, "sleep", fake_sleep)
    client = MockClient(lambda p, n: MockResponse(None, 503) if n == 1 else MockResponse(ok([row(0)])))
    candles = await download_bitunix_history("BTCUSDT", "15m", 0, STEP,
        client=client, request_interval_seconds=0, retries=2)
    assert len(candles) == 1
    assert sleeps == [0.5]


def test_time_boundary_validation():
    import asyncio
    with pytest.raises(ValueError, match="align"):
        asyncio.run(download_bitunix_history("BTCUSDT", "15m", 1, STEP,
            client=MockClient(lambda p, n: MockResponse(ok([])))))


def test_gap_detection_reports_missing_open_times():
    from src.market_data.timeframes import find_missing_candles
    candles = parse_bitunix_klines([row(0), row(2 * STEP)], "SOLUSDT", "15m")
    assert find_missing_candles(candles, "15m", 0, 3 * STEP) == [STEP]
