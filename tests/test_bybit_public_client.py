import httpx
import pytest

from src.exchange.bybit_public_client import BybitAPIError, BybitPublicClient


def bybit_response(result):
    return httpx.Response(
        200,
        request=httpx.Request("GET", "https://api.bybit.com/v5/market/kline"),
        json={"retCode": 0, "retMsg": "OK", "result": result},
    )


class FakeHTTP:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def get(self, path, params=None):
        self.calls.append((path, dict(params or {})))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    async def aclose(self):
        return None


@pytest.mark.asyncio
async def test_public_client_fetches_linear_klines_and_parses_them():
    http = FakeHTTP([bybit_response({
        "category": "linear",
        "symbol": "BTCUSDT",
        "list": [
            ["900000", "10", "12", "9", "11", "2.5", "27.5"],
            ["0", "9", "11", "8", "10", "3", "29"],
        ],
    })])
    client = BybitPublicClient(client=http)

    candles = await client.get_klines("btcusdt", "15m", limit=100)

    assert [c.open_time_ms for c in candles] == [0, 900000]
    assert candles[0].base_volume == 3
    assert http.calls == [(
        "/v5/market/kline",
        {"category": "linear", "symbol": "BTCUSDT", "interval": "15", "limit": 100},
    )]


@pytest.mark.asyncio
async def test_public_client_fetches_ticker_fields():
    http = FakeHTTP([bybit_response({
        "category": "linear",
        "list": [{
            "symbol": "ETHUSDT",
            "lastPrice": "2500.1",
            "markPrice": "2500.2",
            "turnover24h": "123456",
            "volume24h": "49.2",
        }],
    })])
    client = BybitPublicClient(client=http)

    tickers = await client.get_tickers(["ETHUSDT"])

    assert len(tickers) == 1
    assert str(tickers[0].last_price) == "2500.1"
    assert str(tickers[0].mark_price) == "2500.2"
    assert str(tickers[0].quote_volume_24h) == "123456"
    assert str(tickers[0].base_volume_24h) == "49.2"


@pytest.mark.asyncio
async def test_public_client_rejects_nonzero_ret_code():
    response = httpx.Response(
        200,
        request=httpx.Request("GET", "https://api.bybit.com/v5/market/kline"),
        json={"retCode": 10001, "retMsg": "parameter error", "result": {}},
    )
    client = BybitPublicClient(client=FakeHTTP([response]))

    with pytest.raises(BybitAPIError, match="10001"):
        await client.get_klines("BTCUSDT", "15m")


@pytest.mark.asyncio
async def test_public_client_validates_interval_and_limit_before_request():
    http = FakeHTTP([])
    client = BybitPublicClient(client=http)

    with pytest.raises(ValueError, match="Unsupported"):
        await client.get_klines("BTCUSDT", "3m")
    with pytest.raises(ValueError, match="between 1 and 1000"):
        await client.get_klines("BTCUSDT", "15m", limit=1001)
    assert http.calls == []
