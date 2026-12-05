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


def test_instrument_metadata_parses_live_btcusdt_response_snapshot():
    def handler(request):
        assert request.url.path == "/v5/market/instruments-info"
        assert dict(request.url.params) == {"category": "linear", "symbol": "BTCUSDT"}
        return httpx.Response(200, json={
            "retCode": 0, "retMsg": "OK",
            "result": {"category": "linear", "list": [{
                "symbol": "BTCUSDT", "contractType": "LinearPerpetual",
                "status": "Trading", "baseCoin": "BTC", "quoteCoin": "USDT",
                "settleCoin": "USDT",
                "leverageFilter": {"minLeverage": "1", "maxLeverage": "150.00", "leverageStep": "0.01"},
                "priceFilter": {"minPrice": "0.10", "maxPrice": "1999999.80", "tickSize": "0.10"},
                "lotSizeFilter": {
                    "maxOrderQty": "1500.000", "minOrderQty": "0.001",
                    "qtyStep": "0.001", "maxMktOrderQty": "150.000",
                    "minNotionalValue": "5",
                },
                "unifiedMarginTrade": True, "fundingInterval": 480,
                "upperFundingRate": "0.00333", "lowerFundingRate": "-0.00333",
            }], "nextPageCursor": ""},
            "time": 1796479999453,
        })
    with client_for(handler) as client:
        meta = fetch_instrument_metadata(client=client)
    assert meta.contract_type == "LinearPerpetual"
    assert (meta.base_coin, meta.quote_coin, meta.settle_coin) == ("BTC", "USDT", "USDT")
    assert meta.min_price == Decimal("0.10")
    assert meta.max_price == Decimal("1999999.80")
    assert meta.tick_size == Decimal("0.10")
    assert meta.min_order_qty == Decimal("0.001")
    assert meta.max_order_qty == Decimal("1500.000")
    assert meta.max_market_order_qty == Decimal("150.000")
    assert meta.qty_step == Decimal("0.001")
    assert meta.min_notional_value == Decimal("5")
    assert meta.min_leverage == Decimal("1")
    assert meta.max_leverage == Decimal("150.00")
    assert meta.leverage_step == Decimal("0.01")
    assert meta.funding_interval_minutes == 480
    assert meta.upper_funding_rate == Decimal("0.00333")
    assert meta.lower_funding_rate == Decimal("-0.00333")
    assert meta.unified_margin_trade is True
    assert meta.exchange_time_ms == 1796479999453


def test_instrument_metadata_rejects_inconsistent_exchange_filters():
    def handler(request):
        return httpx.Response(200, json={"retCode": 0, "result": {
            "category": "linear", "list": [{
                "symbol": "BTCUSDT", "status": "Trading", "contractType": "LinearPerpetual",
                "baseCoin": "BTC", "quoteCoin": "USDT", "settleCoin": "USDT",
                "priceFilter": {"minPrice": "10", "maxPrice": "1", "tickSize": "0.1"},
                "lotSizeFilter": {"minOrderQty": "0.001", "maxOrderQty": "1",
                    "maxMktOrderQty": "1", "qtyStep": "0.001", "minNotionalValue": "5"},
                "leverageFilter": {"minLeverage": "1", "maxLeverage": "100", "leverageStep": "0.01"},
                "fundingInterval": 480, "upperFundingRate": "0.01",
                "lowerFundingRate": "-0.01", "unifiedMarginTrade": True,
            }], "nextPageCursor": "",
        }, "time": 1000})
    with client_for(handler) as client:
        with pytest.raises(ValueError, match="price bounds"):
            fetch_instrument_metadata(client=client)


def test_instrument_metadata_rejects_non_trading_contract():
    def handler(request):
        return httpx.Response(200, json={"retCode": 0, "result": {"category": "linear", "list": [{
            "symbol": "BTCUSDT", "status": "Settling", "contractType": "LinearPerpetual",
        }]}})
    with client_for(handler) as client:
        with pytest.raises(ValueError, match="not an active"):
            fetch_instrument_metadata(client=client)


def test_risk_limit_parses_real_btcusdt_snapshot_without_percent_rescaling():
    raw_tiers = [
        ("1", "300000", "0.0033", "0.0066", "", "150.00"),
        ("2", "2000000", "0.005", "0.01", "510", "100.00"),
        ("3", "2600000", "0.0056", "0.0111", "1710", "90.00"),
        ("4", "3200000", "0.0063", "0.0125", "3530", "80.00"),
        ("5", "3800000", "0.0067", "0.0133", "4810", "75.00"),
        ("6", "4400000", "0.0071", "0.0143", "6330", "70.00"),
        ("7", "5000000", "0.0077", "0.0154", "8970", "65.00"),
        ("8", "5600000", "0.0091", "0.0182", "15970", "55.00"),
        ("9", "8500000", "0.01", "0.02", "21010", "50.00"),
        ("10", "10000000", "0.013", "0.0222", "46510", "45.00"),
        ("11", "14000000", "0.015", "0.025", "66510", "40.00"),
        ("12", "20000000", "0.016", "0.0286", "80510", "35.00"),
        ("13", "28000000", "0.02", "0.0333", "160510", "30.00"),
        ("14", "38000000", "0.025", "0.04", "300510", "25.00"),
        ("15", "50000000", "0.029", "0.05", "452510", "20.00"),
        ("16", "55000000", "0.03", "0.0526", "502510", "19.00"),
        ("17", "60000000", "0.035", "0.0556", "777510", "18.00"),
        ("18", "65000000", "0.036", "0.0588", "837510", "17.00"),
        ("19", "70000000", "0.038", "0.0625", "967510", "16.00"),
        ("20", "75000000", "0.04", "0.0667", "1107510", "15.00"),
        ("21", "80000000", "0.045", "0.0714", "1482510", "14.00"),
        ("22", "85000000", "0.05", "0.0769", "1882510", "13.00"),
        ("23", "90000000", "0.055", "0.0833", "2307510", "12.00"),
        ("24", "95000000", "0.06", "0.0909", "2757510", "11.00"),
        ("25", "100000000", "0.065", "0.1", "3232510", "10.00"),
        ("26", "105000000", "0.07", "0.1111", "3732510", "9.00"),
        ("27", "110000000", "0.085", "0.125", "5307510", "8.00"),
        ("28", "115000000", "0.095", "0.1429", "6407510", "7.00"),
        ("29", "120000000", "0.1", "0.1667", "6982510", "6.00"),
        ("30", "150000000", "0.12", "0.2", "9382510", "5.00"),
        ("31", "200000000", "0.14", "0.25", "12382510", "4.00"),
        ("32", "250000000", "0.18", "0.3333", "20382510", "3.00"),
        ("33", "400000000", "0.3", "0.5", "50382510", "2.00"),
        ("34", "800000000", "0.42", "0.6993", "98382510", "1.43"),
        ("35", "1200000000", "0.6", "1", "242382510", "1.00"),
    ]

    def handler(request):
        assert request.url.path == "/v5/market/risk-limit"
        assert dict(request.url.params) == {"category": "linear", "symbol": "BTCUSDT"}
        rows = [{
            "id": int(row[0]), "symbol": "BTCUSDT", "riskLimitValue": row[1],
            "maintenanceMargin": row[2], "initialMargin": row[3],
            "mmDeduction": row[4], "maxLeverage": row[5],
            "isLowestRisk": 1 if row[0] == "1" else 0,
        } for row in reversed(raw_tiers)]
        return httpx.Response(200, json={"retCode": 0, "result": {
            "category": "linear", "list": rows, "nextPageCursor": "",
        }, "time": 1796480749323})

    with client_for(handler) as client:
        tiers = fetch_risk_limit_tiers(client=client)

    assert len(tiers) == 35
    assert tiers[0].risk_id == 1
    assert tiers[0].is_lowest_risk is True
    assert tiers[0].maintenance_margin_rate == Decimal("0.0033")
    assert tiers[0].initial_margin_rate == Decimal("0.0066")
    assert tiers[0].maintenance_margin_deduction == Decimal("0")
    assert tiers[1].maintenance_margin_rate == Decimal("0.005")
    assert tiers[1].initial_margin_rate == Decimal("0.01")
    assert tiers[1].maintenance_margin_deduction == Decimal("510")
    assert tiers[-1].risk_limit_value == Decimal("1200000000")
    assert tiers[-1].maintenance_margin_rate == Decimal("0.6")
    assert tiers[-1].maintenance_margin_deduction == Decimal("242382510")
    for previous, current in zip(tiers, tiers[1:]):
        assert current.maintenance_margin_deduction == (
            previous.risk_limit_value
            * (current.maintenance_margin_rate - previous.maintenance_margin_rate)
            + previous.maintenance_margin_deduction
        )


def test_risk_limit_rejects_empty_deduction_outside_lowest_tier():
    def handler(request):
        return httpx.Response(200, json={"retCode": 0, "result": {
            "category": "linear", "list": [{
                "id": 1, "symbol": "BTCUSDT", "riskLimitValue": "300000",
                "maintenanceMargin": "0.0033", "initialMargin": "0.0066",
                "mmDeduction": "", "maxLeverage": "150", "isLowestRisk": 0,
            }], "nextPageCursor": "",
        }})
    with client_for(handler) as client:
        with pytest.raises(ValueError, match="empty outside the lowest"):
            fetch_risk_limit_tiers(client=client)

def test_risk_limit_rejects_empty_response():
    def handler(request):
        return httpx.Response(200, json={"retCode": 0, "result": {"category": "linear", "list": [], "nextPageCursor": ""}})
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
