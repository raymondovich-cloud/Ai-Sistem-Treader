from decimal import Decimal

import httpx

from src.market_data.models import Candle
from src.market_data.audit_cli import error_diagnostics, summarize


def test_audit_summary_includes_offending_ohlc_values_and_reason():
    invalid = Candle(
        symbol="BTCUSDT", interval="15m", open_time_ms=0,
        open=Decimal("100"), high=Decimal("99"), low=Decimal("98"),
        close=Decimal("101"), base_volume=Decimal("1"), quote_volume=Decimal("100"),
    )
    result = summarize([invalid], "15m", 0, 900_000)
    assert result["invalid_ohlc"] == 1
    assert result["invalid_ohlc_details"] == [{
        "open_time_ms": 0,
        "open": "100",
        "high": "99",
        "low": "98",
        "close": "101",
        "violations": ["high_below_open_or_close"],
    }]


def test_http_error_diagnostics_capture_bounded_body_and_safe_headers():
    request = httpx.Request("GET", "https://api.bybit.com/v5/market/kline")
    response = httpx.Response(
        403, request=request, text="restricted region",
        headers={"cf-ray": "abc123", "server": "cloudflare", "set-cookie": "secret"},
    )
    error = httpx.HTTPStatusError("403 Forbidden", request=request, response=response)
    result = error_diagnostics(error)
    assert result["http_status"] == 403
    assert result["response_body"] == "restricted region"
    assert result["response_headers"] == {"server": "cloudflare", "cf-ray": "abc123"}
    assert "set-cookie" not in result["response_headers"]
