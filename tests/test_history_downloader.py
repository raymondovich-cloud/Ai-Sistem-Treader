from decimal import Decimal

import httpx
import pytest

from src.exchange.bitunix_public_client import Candle
from src.market_data.history_downloader import (
    download_history,
    find_missing_candles,
)


def candle(timestamp: int) -> Candle:
    return Candle(
        symbol="BTCUSDT",
        interval="15m",
        open_time_ms=timestamp,
        open=Decimal("10"),
        high=Decimal("12"),
        low=Decimal("9"),
        close=Decimal("11"),
        base_volume=Decimal("1"),
        quote_volume=Decimal("11"),
    )


class FakeClient:
    def __init__(self, pages):
        self.pages = list(pages)
        self.calls = []

    async def get_klines(self, symbol, interval, limit=200, end_time_ms=None,
                         price_type="LAST_PRICE"):
        self.calls.append((symbol, interval, limit, end_time_ms))
        page = self.pages.pop(0)
        if isinstance(page, Exception):
            raise page
        return page


@pytest.mark.asyncio
async def test_download_paginates_using_exclusive_oldest_open_time():
    fake = FakeClient([
        [candle(2_700_000), candle(1_800_000)],
        [candle(1_800_000), candle(900_000), candle(0)],
    ])

    result = await download_history(
        fake, "BTCUSDT", "15m", 0, 3_600_000,
        page_limit=3, request_interval_seconds=0,
    )

    assert [item.open_time_ms for item in result.candles] == [0, 900_000, 1_800_000, 2_700_000]
    assert fake.calls == [
        ("BTCUSDT", "15m", 3, 3_600_000),
        ("BTCUSDT", "15m", 3, 1_800_000),
    ]
    assert result.duplicate_count == 1
    assert result.missing_open_times_ms == []


@pytest.mark.asyncio
async def test_download_detects_missing_candle_open_times():
    fake = FakeClient([[candle(0), candle(1_800_000)]])
    result = await download_history(
        fake, "BTCUSDT", "15m", 0, 2_700_000,
        request_interval_seconds=0,
    )
    assert result.missing_open_times_ms == [900_000]


def test_find_missing_candles_in_requested_half_open_range():
    assert find_missing_candles([candle(0), candle(1_800_000)], "15m", 0, 2_700_000) == [900_000]


@pytest.mark.asyncio
async def test_download_retries_transient_http_error(monkeypatch):
    response = httpx.Response(503, request=httpx.Request("GET", "https://example.test"))
    fake = FakeClient([httpx.HTTPStatusError("unavailable", request=response.request, response=response),
                       [candle(0)]])
    async def no_sleep(_seconds):
        return None
    monkeypatch.setattr("src.market_data.history_downloader.asyncio.sleep", no_sleep)

    result = await download_history(
        fake, "BTCUSDT", "15m", 0, 900_000,
        request_interval_seconds=0, retries=1,
    )
    assert len(result.candles) == 1
    assert result.request_count == 2
    assert len(fake.calls) == 2


@pytest.mark.asyncio
async def test_download_does_not_retry_non_transient_http_error():
    response = httpx.Response(400, request=httpx.Request("GET", "https://example.test"))
    error = httpx.HTTPStatusError("bad request", request=response.request, response=response)
    fake = FakeClient([error])

    with pytest.raises(httpx.HTTPStatusError):
        await download_history(
            fake, "BTCUSDT", "15m", 0, 900_000,
            request_interval_seconds=0, retries=3,
        )


@pytest.mark.asyncio
async def test_download_enforces_exclusive_end_time_and_aligned_bounds():
    fake = FakeClient([[candle(0), candle(900_000)]])
    result = await download_history(
        fake, "BTCUSDT", "15m", 0, 900_000,
        request_interval_seconds=0,
    )
    assert [item.open_time_ms for item in result.candles] == [0]
    assert fake.calls[0][3] == 900_000

    with pytest.raises(ValueError, match="align"):
        await download_history(fake, "BTCUSDT", "15m", 1, 900_000)


@pytest.mark.asyncio
async def test_download_counts_invalid_ohlc_rows():
    malformed = Candle(
        symbol="BTCUSDT",
        interval="15m",
        open_time_ms=0,
        open=Decimal("10"),
        high=Decimal("12"),
        low=Decimal("10.5"),
        close=Decimal("11"),
        base_volume=Decimal("1"),
        quote_volume=Decimal("11"),
    )
    fake = FakeClient([[malformed]])
    result = await download_history(
        fake, "BTCUSDT", "15m", 0, 900_000,
        request_interval_seconds=0,
    )
    assert result.invalid_ohlc_count == 1
    assert len(result.candles) == 1


@pytest.mark.asyncio
async def test_download_passes_explicit_mark_price_type():
    class PriceTypeClient:
        def __init__(self):
            self.price_types = []

        async def get_klines(self, symbol, interval, limit=200, end_time_ms=None,
                             price_type="LAST_PRICE"):
            self.price_types.append(price_type)
            return [candle(0)]

    fake = PriceTypeClient()
    await download_history(
        fake, "BTCUSDT", "15m", 0, 900_000,
        request_interval_seconds=0, price_type="MARK_PRICE",
    )
    assert fake.price_types == ["MARK_PRICE"]


def malformed_candle(timestamp=0, high="12", low="10.5", close="11"):
    return Candle(
        symbol="BTCUSDT", interval="15m", open_time_ms=timestamp,
        open=Decimal("10"), high=Decimal(high), low=Decimal(low),
        close=Decimal(close), base_volume=Decimal("1"),
        quote_volume=Decimal("11"),
    )


class RecheckClient:
    def __init__(self, pages):
        self.pages = list(pages)
        self.calls = []

    async def get_klines(self, symbol, interval, limit=200, end_time_ms=None,
                         price_type="LAST_PRICE"):
        self.calls.append((symbol, interval, limit, end_time_ms, price_type))
        page = self.pages.pop(0)
        if isinstance(page, Exception):
            raise page
        return page


@pytest.mark.asyncio
async def test_recheck_recovers_only_three_identical_valid_isolated_responses(monkeypatch):
    from src.market_data.history_downloader import recheck_invalid_candles

    async def no_sleep(_seconds):
        return None
    monkeypatch.setattr("src.market_data.history_downloader.asyncio.sleep", no_sleep)

    original = malformed_candle()
    corrected = candle(0)
    fake = RecheckClient([[corrected], [corrected], [corrected]])

    result = await recheck_invalid_candles(
        fake, [original], price_type="LAST_PRICE", request_interval_seconds=0,
    )

    assert result.recovered_count == 1
    assert result.unresolved_count == 0
    assert result.candles == [corrected]
    assert len(fake.calls) == 3
    assert all(call[2] == 1 and call[3] == 900_000 for call in fake.calls)
    assert result.details[0]["status"] == "recovered"


@pytest.mark.asyncio
async def test_recheck_keeps_candle_quarantined_when_repeated_values_disagree(monkeypatch):
    from src.market_data.history_downloader import recheck_invalid_candles

    async def no_sleep(_seconds):
        return None
    monkeypatch.setattr("src.market_data.history_downloader.asyncio.sleep", no_sleep)

    original = malformed_candle()
    samples = [
        candle(0),
        Candle(
            symbol="BTCUSDT", interval="15m", open_time_ms=0,
            open=Decimal("10"), high=Decimal("13"), low=Decimal("9"),
            close=Decimal("11"), base_volume=Decimal("1"),
            quote_volume=Decimal("11"),
        ),
        candle(0),
    ]
    result = await recheck_invalid_candles(
        RecheckClient([[row] for row in samples]),
        [original], request_interval_seconds=0,
    )

    assert result.recovered_count == 0
    assert result.unresolved_count == 1
    assert result.candles == [original]
    assert result.details[0]["status"] == "inconsistent_responses"


@pytest.mark.asyncio
async def test_recheck_records_raw_exchange_row_before_normalization(monkeypatch):
    from src.market_data.history_downloader import recheck_invalid_candles

    async def no_sleep(_seconds):
        return None
    monkeypatch.setattr("src.market_data.history_downloader.asyncio.sleep", no_sleep)

    raw_row = {
        "time": "0", "open": "10", "high": "9", "low": "8",
        "close": "9", "baseVol": "1", "quoteVol": "9",
    }

    class RawResponseClient:
        def __init__(self):
            self.calls = 0

        async def get_klines_raw(self, **kwargs):
            self.calls += 1
            return {"code": 0, "msg": "Success", "data": [raw_row.copy()]}

    original = malformed_candle(high="9", low="8", close="9")
    result = await recheck_invalid_candles(
        RawResponseClient(), [original], request_interval_seconds=0,
    )

    assert result.details[0]["status"] == "persistent_invalid"
    assert len(result.details[0]["raw_responses"]) == 3
    assert result.details[0]["raw_responses"][0]["target_row"] == raw_row
    assert result.details[0]["raw_responses"][2]["target_row"] == raw_row


@pytest.mark.asyncio
async def test_recheck_does_not_recover_persistently_invalid_candle(monkeypatch):
    from src.market_data.history_downloader import recheck_invalid_candles

    async def no_sleep(_seconds):
        return None
    monkeypatch.setattr("src.market_data.history_downloader.asyncio.sleep", no_sleep)

    original = malformed_candle()
    result = await recheck_invalid_candles(
        RecheckClient([[original], [original], [original]]),
        [original], request_interval_seconds=0,
    )

    assert result.recovered_count == 0
    assert result.unresolved_count == 1
    assert result.candles == [original]
    assert result.details[0]["all_responses_valid"] is False
    assert result.details[0]["status"] == "persistent_invalid"
