import httpx
import pytest
from decimal import Decimal

from src.backtesting.bybit_market_data import (
    fetch_instrument_metadata, fetch_mark_price_klines, fetch_risk_limit_tiers,
)


def client_for(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_mark_price_klines_returns_sorted_decimal_ohlc():
    def handler(request):
        assert request.url.path == "/v5/market/mark-price-kline"
        return httpx.Response(200, json={"retCode": 0, "result": {"list": [
            ["900000", "101", "103", "100", "102"],
            ["0", "99", "102", "98", "101"],
        ]}})
    with client_for(handler) as client:
        bars = fetch_mark_price_klines("BTCUSDT", "15", 0, 900000, client=client)
    assert [bar.timestamp_ms for bar in bars] == [0, 900000]
    assert bars[0].open == Decimal("99")
    assert bars[1].close == Decimal("102")


def test_mark_price_history_fails_closed_on_missing_candle():
    def handler(request):
        return httpx.Response(200, json={"retCode": 0, "result": {"list": [
            ["0", "99", "102", "98", "101"],
        ]}})
    with client_for(handler) as client:
        with pytest.raises(ValueError, match="incomplete mark-price history"):
            fetch_mark_price_klines("BTCUSDT", "15", 0, 900000, client=client)


def test_mark_price_rejects_unaligned_range_and_invalid_symbol():
    with pytest.raises(ValueError, match="align"):
        fetch_mark_price_klines("BTCUSDT", "15", 1, 900001)
    with pytest.raises(ValueError, match="BTCUSDT only"):
        fetch_mark_price_klines("ETHUSDT", "15", 0, 0)


def test_instrument_metadata_parses_exchange_filters():
    def handler(request):
        assert request.url.path == "/v5/market/instruments-info"
        return httpx.Response(200, json={"retCode": 0, "result": {"list": [{
            "symbol": "BTCUSDT", "status": "Trading", "contractType": "LinearPerpetual",
            "priceFilter": {"tickSize": "0.1"},
            "lotSizeFilter": {"qtyStep": "0.001", "minOrderQty": "0.001", "minNotionalValue": "5"},
            "leverageFilter": {"maxLeverage": "100", "leverageStep": "0.01"},
            "fundingInterval": 480,
        }]}})
    with client_for(handler) as client:
        meta = fetch_instrument_metadata(client=client)
    assert meta.tick_size == Decimal("0.1")
    assert meta.qty_step == Decimal("0.001")
    assert meta.max_leverage == Decimal("100")
    assert meta.funding_interval_minutes == 480


def test_instrument_metadata_rejects_non_trading_contract():
    def handler(request):
        return httpx.Response(200, json={"retCode": 0, "result": {"list": [{
            "symbol": "BTCUSDT", "status": "Settling", "contractType": "LinearPerpetual",
        }]}})
    with client_for(handler) as client:
        with pytest.raises(ValueError, match="not an active"):
            fetch_instrument_metadata(client=client)


def test_risk_limit_tiers_are_sorted_and_keep_exchange_deductions():
    def handler(request):
        assert request.url.path == "/v5/market/risk-limit"
        return httpx.Response(200, json={"retCode": 0, "result": {
            "list": [
                {"id": 2, "symbol": "BTCUSDT", "riskLimitValue": "200000",
                 "maintenanceMargin": "1", "initialMargin": "2",
                 "mmDeduction": "100", "maxLeverage": "50"},
                {"id": 1, "symbol": "BTCUSDT", "riskLimitValue": "100000",
                 "maintenanceMargin": "0.5", "initialMargin": "1",
                 "mmDeduction": "0", "maxLeverage": "100"},
            ], "nextPageCursor": "",
        }})
    with client_for(handler) as client:
        tiers = fetch_risk_limit_tiers(client=client)
    assert [tier.risk_id for tier in tiers] == [1, 2]
    assert tiers[1].maintenance_margin_deduction == Decimal("100")
    # Bybit publishes IM/MM rates in percent units (e.g. 0.5 means 0.5%).
    assert tiers[0].maintenance_margin_rate == Decimal("0.005")
    assert tiers[0].initial_margin_rate == Decimal("0.01")


def test_risk_limit_rejects_empty_response():
    def handler(request):
        return httpx.Response(200, json={"retCode": 0, "result": {"list": [], "nextPageCursor": ""}})
    with client_for(handler) as client:
        with pytest.raises(ValueError, match="no risk-limit tiers"):
            fetch_risk_limit_tiers(client=client)


def test_bybit_api_error_is_not_treated_as_empty_market_data():
    def handler(request):
        return httpx.Response(200, json={"retCode": 10001, "retMsg": "invalid request"})
    with client_for(handler) as client:
        with pytest.raises(RuntimeError, match="10001"):
            fetch_risk_limit_tiers(client=client)


def test_mark_price_paginates_backwards_from_oldest_row():
    requested_ends = []

    def handler(request):
        requested_ends.append(int(request.url.params["end"]))
        if len(requested_ends) == 1:
            rows = [
                [str(timestamp), "100", "101", "99", "100"]
                for timestamp in range(60_000_000, 0, -60_000)
            ]
        else:
            rows = [["0", "100", "101", "99", "100"]]
        return httpx.Response(200, json={
            "retCode": 0,
            "result": {"category": "linear", "symbol": "BTCUSDT", "list": rows},
        })

    with client_for(handler) as client:
        bars = fetch_mark_price_klines("BTCUSDT", "1", 0, 60_000_000, client=client)

    assert requested_ends == [60_000_000, 0]
    assert len(bars) == 1001
    assert bars[0].timestamp_ms == 0
    assert bars[-1].timestamp_ms == 60_000_000


def test_mark_price_rejects_misaligned_candle_timestamp():
    def handler(request):
        return httpx.Response(200, json={"retCode": 0, "result": {
            "category": "linear", "symbol": "BTCUSDT",
            "list": [["1", "99", "102", "98", "101"]],
        }})

    with client_for(handler) as client:
        with pytest.raises(ValueError, match="misaligned"):
            fetch_mark_price_klines("BTCUSDT", "15", 0, 900_000, client=client)


def test_mark_price_rejects_response_symbol_mismatch():
    def handler(request):
        return httpx.Response(200, json={"retCode": 0, "result": {
            "category": "linear", "symbol": "ETHUSDT", "list": [],
        }})

    with client_for(handler) as client:
        with pytest.raises(ValueError, match="symbol mismatch"):
            fetch_mark_price_klines("BTCUSDT", "15", 0, 0, client=client)


def test_mark_price_rejects_malformed_timestamp():
    def handler(request):
        return httpx.Response(200, json={"retCode": 0, "result": {
            "category": "linear", "symbol": "BTCUSDT",
            "list": [["not-a-time", "99", "102", "98", "101"]],
        }})

    with client_for(handler) as client:
        with pytest.raises(ValueError, match="timestamp"):
            fetch_mark_price_klines("BTCUSDT", "15", 0, 0, client=client)
