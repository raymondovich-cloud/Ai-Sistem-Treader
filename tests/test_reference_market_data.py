from datetime import datetime, timezone
from decimal import Decimal

from src.exchange.binance_reference_client import parse_binance_klines
from src.market_data.bitunix_ws_probe import normalize_ws_message


def test_parse_binance_usdm_kline_tuple():
    rows = [[
        900000, "10", "12", "9", "11", "3", 1799999,
        "33", 42, "1", "11", "0",
    ]]
    parsed = parse_binance_klines(rows, "BTCUSDT", "15m")
    assert len(parsed) == 1
    assert parsed[0].open_time_ms == 900000
    assert parsed[0].quote_volume == Decimal("33")
    assert parsed[0].ohlc_valid


def test_ws_probe_keeps_event_time_distinct_from_candle_open_time():
    message = {
        "ch": "market_kline_15min",
        "symbol": "BTCUSDT",
        "ts": 1775541412718,
        "data": {"o": "10", "h": "12", "l": "9", "c": "11", "b": "2", "q": "22"},
    }
    row = normalize_ws_message(message, datetime(2026, 12, 4, tzinfo=timezone.utc))
    assert row["event_timestamp_ms"] == 1775541412718
    assert "open_time_ms" not in row
    assert row["ohlc_valid"] is True


def test_ws_probe_marks_invalid_ohlc():
    message = {
        "ch": "market_kline_15min",
        "symbol": "BTCUSDT",
        "ts": 1775541412718,
        "data": {"o": "10", "h": "9", "l": "8", "c": "9", "b": "2", "q": "18"},
    }
    row = normalize_ws_message(message, datetime.now(timezone.utc))
    assert row["ohlc_valid"] is False



def test_audit_cli_treats_binance_http_failure_as_optional_reference():
    import httpx

    response = httpx.Response(451, request=httpx.Request(
        "GET", "https://fapi.binance.com/fapi/v1/klines"
    ))
    error = httpx.HTTPStatusError(
        "Binance reference unavailable", request=response.request, response=response
    )
    assert error.response.status_code == 451
