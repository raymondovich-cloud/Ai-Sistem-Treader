import argparse
from decimal import Decimal

import httpx
import pytest

from src.backtesting.bybit_market_data import MarkPriceBar
from src.market_data.bybit_history_bundle import (
    FundingRateEvent,
    audit_funding_history,
    audit_paired_series,
    fetch_funding_history,
    fetch_last_price_klines,
    parse_utc_ms,
    audit_timeframe_consistency,
    write_history_bundle,
)
from src.market_data.models import Candle


def client_for(handler):
    return httpx.Client(
        base_url="https://api.bybit.com",
        transport=httpx.MockTransport(handler),
    )


def last_bar(timestamp, price="100"):
    value = Decimal(price)
    return Candle(
        symbol="BTCUSDT", interval="15m", open_time_ms=timestamp,
        open=value, high=value + 2, low=value - 1, close=value + 1,
        base_volume=Decimal("1.25"), quote_volume=Decimal("125.5"),
    )


def mark_bar(timestamp, price="100"):
    value = Decimal(price)
    return MarkPriceBar(
        timestamp, value, value + 2, value - 1, value + 1,
    )


def test_fetch_last_price_uses_bybit_v5_linear_and_validates_full_range():
    def handler(request):
        assert request.url.path == "/v5/market/kline"
        assert dict(request.url.params) == {
            "category": "linear", "symbol": "BTCUSDT", "interval": "15",
            "start": "0", "end": "1799999", "limit": "1000",
        }
        return httpx.Response(200, json={
            "retCode": 0, "result": {
                "category": "linear", "symbol": "BTCUSDT",
                "list": [
                    ["900000", "101", "103", "100", "102", "2.5", "253"],
                    ["0", "99", "102", "98", "101", "3", "300"],
                ],
            },
        })

    with client_for(handler) as client:
        rows = fetch_last_price_klines(client, "15m", 0, 1_800_000)
    assert [row.open_time_ms for row in rows] == [0, 900_000]
    assert rows[0].base_volume == Decimal("3")
    assert rows[1].quote_volume == Decimal("253")


def test_fetch_last_price_rejects_missing_or_invalid_candle():
    def missing(request):
        return httpx.Response(200, json={"retCode": 0, "result": {
            "symbol": "BTCUSDT", "category": "linear",
            "list": [["0", "99", "102", "98", "101", "1", "100"]],
        }})

    with client_for(missing) as client:
        with pytest.raises(ValueError, match="incomplete"):
            fetch_last_price_klines(client, "15m", 0, 1_800_000)

    def invalid(request):
        return httpx.Response(200, json={"retCode": 0, "result": {
            "symbol": "BTCUSDT", "category": "linear",
            "list": [["0", "99", "98", "100", "101", "1", "100"]],
        }})

    with client_for(invalid) as client:
        with pytest.raises(ValueError, match="OHLC"):
            fetch_last_price_klines(client, "15m", 0, 900_000)


def test_fetch_funding_history_recursively_splits_a_capped_200_row_window():
    interval = 8 * 60 * 60 * 1000
    events = [
        {"symbol": "BTCUSDT", "fundingRate": "0.0001",
         "fundingRateTimestamp": str(index * interval)}
        for index in range(201)
    ]
    requests = []

    def handler(request):
        assert request.url.path == "/v5/market/funding/history"
        params = request.url.params
        assert params["category"] == "linear"
        assert params["symbol"] == "BTCUSDT"
        assert params["limit"] == "200"
        start = int(params["startTime"])
        end = int(params["endTime"])
        requests.append((start, end))
        rows = [
            event for event in events
            if start <= int(event["fundingRateTimestamp"]) <= end
        ]
        rows = sorted(rows, key=lambda row: int(row["fundingRateTimestamp"]), reverse=True)
        return httpx.Response(200, json={"retCode": 0, "result": {
            "category": "linear", "list": rows[:200],
        }})

    with client_for(handler) as client:
        result = fetch_funding_history(client, 0, 201 * interval)

    assert len(requests) > 1
    assert len(result) == 201
    assert result[0].timestamp_ms == 0
    assert result[-1].timestamp_ms == 200 * interval
    assert result[0].funding_rate == Decimal("0.0001")


def test_fetch_funding_history_rejects_conflicting_api_response_rows():
    def handler(request):
        return httpx.Response(200, json={"retCode": 0, "result": {
            "category": "linear", "list": [
                {"symbol": "BTCUSDT", "fundingRate": "0.001", "fundingRateTimestamp": "100"},
                {"symbol": "BTCUSDT", "fundingRate": "0.002", "fundingRateTimestamp": "100"},
            ],
        }})

    with client_for(handler) as client:
        with pytest.raises(ValueError, match="conflicting duplicate"):
            fetch_funding_history(client, 0, 1_000)


def test_paired_series_audit_requires_identical_complete_timestamps():
    last = [last_bar(0), last_bar(900_000)]
    mark = [mark_bar(0), mark_bar(900_000)]
    report = audit_paired_series(last, mark, "15m", 0, 1_800_000)
    assert report.is_complete_and_valid
    broken = audit_paired_series(last, mark[:1], "15m", 0, 1_800_000)
    assert not broken.is_complete_and_valid
    assert broken.missing_mark_times_ms == (900_000,)
    assert broken.mismatched_timestamps_ms == (900_000,)


def test_timeframe_audit_detects_1h_ohlcv_not_matching_four_15m_bars():
    last_15m = tuple(last_bar(index * 900_000) for index in range(4))
    mark_15m = tuple(mark_bar(index * 900_000) for index in range(4))
    last_1h = (Candle(
        symbol="BTCUSDT", interval="1h", open_time_ms=0,
        open=Decimal("100"), high=Decimal("102"), low=Decimal("99"),
        close=Decimal("101"), base_volume=Decimal("5"), quote_volume=Decimal("501"),
    ),)
    mark_1h = (mark_bar(0),)
    report = audit_timeframe_consistency(last_15m, last_1h, mark_15m, mark_1h)
    assert not report.is_complete_and_valid
    assert report.mismatched_last_1h_ms == (0,)
    assert report.mismatched_mark_1h_ms == ()


def test_funding_quality_checks_missing_settlement_timestamps():
    step = 8 * 60 * 60 * 1000
    complete = audit_funding_history(
        [FundingRateEvent("BTCUSDT", step, Decimal("0.0001")),
         FundingRateEvent("BTCUSDT", 2 * step, Decimal("-0.0001"))],
        1, 3 * step, 480,
    )
    assert complete.is_complete_and_valid
    missing = audit_funding_history(
        [FundingRateEvent("BTCUSDT", step, Decimal("0.0001"))],
        1, 3 * step, 480,
    )
    assert not missing.is_complete_and_valid
    assert missing.missing_expected_events == 1


def test_bundle_persistence_writes_hash_manifest_and_separate_series(tmp_path):
    step = 15 * 60 * 1000
    last = {
        "15m": tuple(last_bar(index * step) for index in range(4)),
        "1h": (Candle(
            symbol="BTCUSDT", interval="1h", open_time_ms=0,
            open=Decimal("100"), high=Decimal("102"), low=Decimal("99"),
            close=Decimal("101"), base_volume=Decimal("5"), quote_volume=Decimal("502"),
        ),),
    }
    mark = {
        "15m": tuple(mark_bar(index * step) for index in range(4)),
        "1h": (mark_bar(0),),
    }
    funding = (FundingRateEvent("BTCUSDT", 0, Decimal("0.0001")),)
    manifest_path, manifest = write_history_bundle(
        last, mark, funding, tmp_path,
        start_time_ms=0, end_time_ms_exclusive=3_600_000,
        funding_interval_minutes=480,
    )
    assert manifest_path.exists()
    assert manifest["price_series"]["15m"]["last_price_rows"] == 4
    assert manifest["price_series"]["1h"]["mark_price_rows"] == 1
    assert manifest["funding"]["rows"] == 1
    assert manifest["timeframe_consistency"]["mismatched_last_1h_ms"] == ()
    assert set(manifest["sha256"]) == {
        "BTCUSDT_15m_last_price.csv", "BTCUSDT_15m_mark_price.csv",
        "BTCUSDT_1h_last_price.csv", "BTCUSDT_1h_mark_price.csv",
        "BTCUSDT_funding_rate.csv",
    }
    assert (tmp_path / "BTCUSDT_funding_rate.csv").exists()


def test_bundle_refuses_missing_funding_after_valid_paired_series(tmp_path):
    last = {
        "15m": tuple(last_bar(index * 900_000) for index in range(4)),
        "1h": (Candle(
            symbol="BTCUSDT", interval="1h", open_time_ms=0,
            open=Decimal("100"), high=Decimal("102"), low=Decimal("99"),
            close=Decimal("101"), base_volume=Decimal("5"), quote_volume=Decimal("502"),
        ),),
    }
    mark = {
        "15m": tuple(mark_bar(index * 900_000) for index in range(4)),
        "1h": (mark_bar(0),),
    }
    with pytest.raises(ValueError, match="funding history"):
        write_history_bundle(
            last, mark, (), tmp_path,
            start_time_ms=0, end_time_ms_exclusive=3_600_000,
            funding_interval_minutes=480,
        )



def test_parse_utc_ms_requires_timezone_and_millisecond_precision():
    assert parse_utc_ms("1970-01-01T00:00:01.234Z") == 1234
    assert parse_utc_ms("1970-01-01T03:00:01.234+03:00") == 1234
    with pytest.raises(argparse.ArgumentTypeError, match="timezone"):
        parse_utc_ms("2026-09-06T14:00:00")
    with pytest.raises(argparse.ArgumentTypeError, match="milliseconds"):
        parse_utc_ms("2026-09-06T14:00:00.000001Z")
