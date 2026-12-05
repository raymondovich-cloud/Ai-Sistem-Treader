from decimal import Decimal

import httpx
import pytest

from src.exchange.bybit_reference_client import (
    download_bybit_history,
    parse_bybit_klines,
)


def row(ts, open_price="10", high="12", low="9", close="11"):
    return [str(ts), open_price, high, low, close, "2.5", "27.5"]


def response(rows):
    request = httpx.Request("GET", "https://api.bybit.com/v5/market/kline")
    return httpx.Response(200, request=request, json={
        "retCode": 0, "retMsg": "OK",
        "result": {"category": "linear", "symbol": "BTCUSDT", "list": rows},
    })


def test_parse_bybit_rows_normalizes_and_sorts_by_open_time():
    parsed = parse_bybit_klines([row(900000), row(0)], "btcusdt", "15m")
    assert [c.open_time_ms for c in parsed] == [0, 900000]
    assert parsed[0].open == Decimal("10")
    assert parsed[0].base_volume == Decimal("2.5")
    assert parsed[0].quote_volume == Decimal("27.5")


def test_parse_bybit_rejects_malformed_rows_and_negative_volume():
    with pytest.raises(ValueError, match="7 fields"):
        parse_bybit_klines([[0, "1"]], "BTCUSDT", "15m")
    with pytest.raises(ValueError, match="negative volume"):
        parse_bybit_klines([[0, "10", "12", "9", "11", "-1", "10"]], "BTCUSDT", "15m")


class FakeAsyncClient:
    def __init__(self, pages):
        self.pages = list(pages)
        self.calls = []

    async def get(self, path, params):
        self.calls.append((path, dict(params)))
        item = self.pages.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.mark.asyncio
async def test_download_bybit_paginates_backward_without_duplicate_boundary(monkeypatch):
    async def no_sleep(_seconds):
        return None
    monkeypatch.setattr("src.exchange.bybit_reference_client.asyncio.sleep", no_sleep)
    fake = FakeAsyncClient([
        response([row(2700000), row(1800000)]),
        response([row(900000), row(0)]),
    ])
    candles = await download_bybit_history(
        "BTCUSDT", "15m", 0, 3600000, client=fake,
        page_limit=2, request_interval_seconds=0,
    )
    assert [c.open_time_ms for c in candles] == [0, 900000, 1800000, 2700000]
    assert fake.calls[0][1] == {
        "category": "linear", "symbol": "BTCUSDT", "interval": "15",
        "start": 0, "end": 3599999, "limit": 2,
    }
    assert fake.calls[1][1]["end"] == 1799999


@pytest.mark.asyncio
async def test_download_bybit_rejects_api_errors():
    bad = httpx.Response(200, request=httpx.Request("GET", "https://api.bybit.com"),
                         json={"retCode": 10001, "retMsg": "parameter error", "result": {}})
    with pytest.raises(RuntimeError, match="10001"):
        await download_bybit_history(
            "BTCUSDT", "15m", 0, 900000,
            client=FakeAsyncClient([bad]), request_interval_seconds=0,
        )


@pytest.mark.asyncio
async def test_download_bybit_validates_interval_boundaries():
    with pytest.raises(ValueError, match="align"):
        await download_bybit_history(
            "BTCUSDT", "15m", 1, 900000,
            client=FakeAsyncClient([]),
        )

@pytest.mark.asyncio
async def test_download_bybit_uses_hourly_interval_code_60():
    fake = FakeAsyncClient([response([row(3_600_000)])])
    candles = await download_bybit_history(
        "ETHUSDT", "1h", 3_600_000, 7_200_000,
        client=fake, request_interval_seconds=0,
    )
    assert [c.open_time_ms for c in candles] == [3_600_000]
    assert fake.calls[0][1] == {
        "category": "linear", "symbol": "ETHUSDT", "interval": "60",
        "start": 3_600_000, "end": 7_199_999, "limit": 1000,
    }
