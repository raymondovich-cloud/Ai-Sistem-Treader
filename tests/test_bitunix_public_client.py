from decimal import Decimal

import pytest

from src.exchange.bitunix_public_client import (
    BitunixAPIError,
    parse_klines,
)


def test_parse_klines_sorts_and_normalizes_values():
    payload = {
        "code": 0,
        "msg": "Success",
        "data": [
            {
                "time": 900000,
                "open": "12",
                "high": "14",
                "low": "11",
                "close": "13",
                "baseVol": "2.5",
                "quoteVol": "31.5",
            },
            {
                "time": 0,
                "open": "10",
                "high": "12",
                "low": "9",
                "close": "11",
                "baseVol": "1",
                "quoteVol": "10.5",
            },
        ],
    }

    candles = parse_klines(payload, "BTCUSDT", "15m")

    assert [item.open_time_ms for item in candles] == [0, 900000]
    assert candles[0].open == Decimal("10")
    assert candles[1].quote_volume == Decimal("31.5")


def test_parse_klines_rejects_api_error():
    with pytest.raises(BitunixAPIError):
        parse_klines({"code": 10001, "msg": "bad request", "data": []}, "BTCUSDT", "15m")


def test_parse_klines_flags_inconsistent_ohlc_without_discarding_row():
    payload = {
        "code": 0,
        "data": [{
            "time": 1,
            "open": "10",
            "high": "9",
            "low": "8",
            "close": "9",
            "baseVol": "1",
            "quoteVol": "9",
        }],
    }

    candles = parse_klines(payload, "BTCUSDT", "15m")
    assert len(candles) == 1
    assert candles[0].ohlc_valid is False


def test_parse_klines_rejects_negative_volume():
    payload = {
        "code": 0,
        "data": [{
            "time": 1,
            "open": "10",
            "high": "11",
            "low": "9",
            "close": "10",
            "baseVol": "-1",
            "quoteVol": "10",
        }],
    }

    with pytest.raises(ValueError, match="volumes cannot be negative"):
        parse_klines(payload, "BTCUSDT", "15m")


def test_parse_klines_flags_low_above_open_or_close():
    payload = {
        "code": 0,
        "data": [{
            "time": 1,
            "open": "10",
            "high": "12",
            "low": "10.5",
            "close": "11",
            "baseVol": "1",
            "quoteVol": "11",
        }],
    }

    candles = parse_klines(payload, "BTCUSDT", "15m")
    assert candles[0].ohlc_valid is False
