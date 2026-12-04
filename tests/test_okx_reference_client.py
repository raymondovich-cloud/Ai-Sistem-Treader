from decimal import Decimal

import httpx
import pytest

from src.exchange.okx_reference_client import download_okx_history, parse_okx_klines


def row(ts, confirm="1"):
    return [str(ts), "10", "12", "9", "11", "25", "2.5", "27.5", confirm]


def response(rows, code="0", msg=""):
    request = httpx.Request("GET", "https://www.okx.com/api/v5/market/history-candles")
    return httpx.Response(200, request=request, json={"code": code, "msg": msg, "data": rows})


def test_parse_okx_rows_maps_swap_currency_volumes_and_sorts():
    parsed = parse_okx_klines([row(900000), row(0)], "btcusdt", "15m")
    assert [c.open_time_ms for c in parsed] == [0, 900000]
    assert parsed[0].open == Decimal("10")
    assert parsed[0].base_volume == Decimal("2.5")
    assert parsed[0].quote_volume == Decimal("27.5")


def test_parse_okx_skips_unconfirmed_candles():
    assert parse_okx_klines([row(0, "0")], "BTCUSDT", "15m") == []


def test_parse_okx_rejects_malformed_rows_and_negative_volume():
    with pytest.raises(ValueError, match="9 fields"):
        parse_okx_klines([[0, "1"]], "BTCUSDT", "15m")
    bad = ["0", "10", "12", "9", "11", "25", "-1", "10", "1"]
    with pytest.raises(ValueError, match="negative volume"):
        parse_okx_klines([bad], "BTCUSDT", "15m")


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
async def test_download_okx_paginates_backward_and_maps_swap_instrument(monkeypatch):
    async def no_sleep(_seconds):
        return None
    monkeypatch.setattr("src.exchange.okx_reference_client.asyncio.sleep", no_sleep)
    fake = FakeAsyncClient([
        response([row(2700000), row(1800000)]),
        response([row(900000), row(0)]),
    ])
    candles = await download_okx_history(
        "BTCUSDT", "15m", 0, 3600000, client=fake,
        page_limit=2, request_interval_seconds=0,
    )
    assert [c.open_time_ms for c in candles] == [0, 900000, 1800000, 2700000]
    assert fake.calls[0][0] == "/api/v5/market/history-candles"
    assert fake.calls[0][1] == {
        "instId": "BTC-USDT-SWAP", "bar": "15m", "after": "3600000", "limit": "2"
    }
    assert fake.calls[1][1]["after"] == "1800000"


@pytest.mark.asyncio
async def test_download_okx_rejects_api_errors():
    with pytest.raises(RuntimeError, match="51000"):
        await download_okx_history(
            "BTCUSDT", "15m", 0, 900000,
            client=FakeAsyncClient([response([], code="51000", msg="parameter error")]),
            request_interval_seconds=0,
        )


@pytest.mark.asyncio
async def test_download_okx_validates_symbols_and_boundaries():
    with pytest.raises(ValueError, match="Unsupported OKX"):
        await download_okx_history("XRPUSDT", "15m", 0, 900000, client=FakeAsyncClient([]))
    with pytest.raises(ValueError, match="align"):
        await download_okx_history("BTCUSDT", "15m", 1, 900000, client=FakeAsyncClient([]))
