"""Read-only Bybit V5 market metadata and historical mark-price candles.

This module fetches exchange-published inputs only. It never places orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

BYBIT_BASE_URL = "https://api.bybit.com"
_INTERVAL_MINUTES = {
    "1": 1, "3": 3, "5": 5, "15": 15, "30": 30, "60": 60,
    "120": 120, "240": 240, "360": 360, "720": 720,
}


@dataclass(frozen=True, slots=True)
class MarkPriceBar:
    timestamp_ms: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


@dataclass(frozen=True, slots=True)
class InstrumentMetadata:
    symbol: str
    contract_type: str
    status: str
    base_coin: str
    quote_coin: str
    settle_coin: str
    min_price: Decimal
    max_price: Decimal
    tick_size: Decimal
    min_order_qty: Decimal
    max_order_qty: Decimal
    max_market_order_qty: Decimal
    qty_step: Decimal
    min_notional_value: Decimal
    min_leverage: Decimal
    max_leverage: Decimal
    leverage_step: Decimal
    funding_interval_minutes: int
    upper_funding_rate: Decimal
    lower_funding_rate: Decimal
    unified_margin_trade: bool
    exchange_time_ms: int


@dataclass(frozen=True, slots=True)
class RiskLimitTier:
    risk_id: int
    risk_limit_value: Decimal
    maintenance_margin_rate: Decimal
    initial_margin_rate: Decimal
    maintenance_margin_deduction: Decimal
    max_leverage: Decimal
    is_lowest_risk: bool


def _decimal(value: Any, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"invalid Bybit {field}: {value!r}") from exc
    if not result.is_finite():
        raise ValueError(f"non-finite Bybit {field}")
    return result


def _request_envelope(
    client: httpx.Client, path: str, params: dict[str, Any]
) -> dict[str, Any]:
    response = client.get(f"{BYBIT_BASE_URL}{path}", params=params)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("retCode") != 0:
        code = payload.get("retCode") if isinstance(payload, dict) else "invalid"
        message = payload.get("retMsg") if isinstance(payload, dict) else "invalid JSON"
        raise RuntimeError(f"Bybit {path} failed ({code}): {message}")
    if not isinstance(payload.get("result"), dict):
        raise ValueError(f"Bybit {path} response has no result object")
    return payload


def _request(client: httpx.Client, path: str, params: dict[str, Any]) -> dict[str, Any]:
    return _request_envelope(client, path, params)["result"]


def fetch_mark_price_klines(
    symbol: str,
    interval: str,
    start_timestamp_ms: int,
    end_timestamp_ms: int,
    *,
    client: httpx.Client | None = None,
    require_complete: bool = True,
) -> tuple[MarkPriceBar, ...]:
    """Fetch ascending Mark Price candles for an inclusive, aligned range.

    Bybit returns Mark Price Klines newest-first and caps a page at 1000 rows.
    Pagination therefore moves the request's end boundary backwards from the
    oldest candle in each full page; moving forward from the newest row would
    silently omit older candles.
    """
    if symbol != "BTCUSDT":
        raise ValueError("this research adapter currently permits BTCUSDT only")
    if interval not in _INTERVAL_MINUTES:
        raise ValueError("unsupported Bybit mark-price interval")
    interval_ms = _INTERVAL_MINUTES[interval] * 60_000
    if (
        start_timestamp_ms < 0
        or end_timestamp_ms < start_timestamp_ms
        or start_timestamp_ms % interval_ms
        or end_timestamp_ms % interval_ms
    ):
        raise ValueError("mark-price range must be non-negative, ordered, and candle-aligned")

    own_client = client is None
    session = client or httpx.Client(timeout=30.0)
    try:
        rows: dict[int, MarkPriceBar] = {}
        request_end = end_timestamp_ms
        requested_ends: set[int] = set()
        while True:
            if request_end in requested_ends:
                raise ValueError("Bybit mark-price pagination boundary repeated")
            requested_ends.add(request_end)
            result = _request(session, "/v5/market/mark-price-kline", {
                "category": "linear", "symbol": symbol, "interval": interval,
                "start": start_timestamp_ms, "end": request_end, "limit": 1000,
            })
            if result.get("symbol") not in (None, symbol):
                raise ValueError("Bybit mark-price response symbol mismatch")
            if result.get("category") not in (None, "linear"):
                raise ValueError("Bybit mark-price response category mismatch")
            page = result.get("list")
            if not isinstance(page, list):
                raise ValueError("Bybit mark-price response has no result.list")
            if not page:
                break

            page_timestamps: list[int] = []
            for item in page:
                if not isinstance(item, list) or len(item) != 5:
                    raise ValueError("malformed Bybit mark-price candle")
                try:
                    timestamp = int(item[0])
                except (TypeError, ValueError) as exc:
                    raise ValueError("invalid Bybit mark-price candle timestamp") from exc
                if timestamp < start_timestamp_ms or timestamp > request_end:
                    raise ValueError("Bybit returned a mark-price candle outside requested range")
                if timestamp % interval_ms:
                    raise ValueError(f"misaligned Bybit mark-price candle at {timestamp}")
                bar = MarkPriceBar(
                    timestamp,
                    *(_decimal(item[i], f"mark candle[{i}]") for i in range(1, 5)),
                )
                if min(bar.open, bar.high, bar.low, bar.close) <= 0:
                    raise ValueError("non-positive mark-price candle")
                if (
                    bar.high < max(bar.open, bar.close, bar.low)
                    or bar.low > min(bar.open, bar.close)
                ):
                    raise ValueError("invalid mark-price OHLC")
                previous = rows.get(timestamp)
                if previous is not None and previous != bar:
                    raise ValueError(f"conflicting duplicate mark candle at {timestamp}")
                rows[timestamp] = bar
                page_timestamps.append(timestamp)

            if len(page) < 1000:
                break
            oldest_timestamp = min(page_timestamps)
            next_end = oldest_timestamp - interval_ms
            if next_end < start_timestamp_ms:
                break
            if next_end >= request_end:
                raise ValueError("Bybit mark-price pagination did not move backwards")
            request_end = next_end

        ordered = tuple(rows[key] for key in sorted(rows))
        expected = tuple(range(start_timestamp_ms, end_timestamp_ms + 1, interval_ms))
        actual = tuple(bar.timestamp_ms for bar in ordered)
        if require_complete and actual != expected:
            missing_count = len(set(expected) - set(actual))
            raise ValueError(f"incomplete mark-price history: {missing_count} missing candles")
        return ordered
    finally:
        if own_client:
            session.close()


def fetch_instrument_metadata(
    symbol: str = "BTCUSDT", *, client: httpx.Client | None = None
) -> InstrumentMetadata:
    """Fetch and validate the current Bybit V5 linear instrument specification."""
    if symbol != "BTCUSDT":
        raise ValueError("this research adapter currently permits BTCUSDT only")
    own_client = client is None
    session = client or httpx.Client(timeout=30.0)
    try:
        payload = _request_envelope(session, "/v5/market/instruments-info", {
            "category": "linear", "symbol": symbol,
        })
        result = payload["result"]
        if result.get("category") != "linear":
            raise ValueError("Bybit instrument response category mismatch")
        items = result.get("list")
        if (
            not isinstance(items, list)
            or len(items) != 1
            or not isinstance(items[0], dict)
            or items[0].get("symbol") != symbol
        ):
            raise ValueError(f"Bybit did not return exactly one {symbol} instrument")
        item = items[0]
        if item.get("status") != "Trading" or item.get("contractType") != "LinearPerpetual":
            raise ValueError(f"{symbol} is not an active linear perpetual")
        if (item.get("baseCoin"), item.get("quoteCoin"), item.get("settleCoin")) != (
            "BTC", "USDT", "USDT"
        ):
            raise ValueError(f"{symbol} does not match the BTC/USDT linear settlement contract")

        price = item["priceFilter"]
        lot = item["lotSizeFilter"]
        leverage = item["leverageFilter"]
        metadata = InstrumentMetadata(
            symbol=symbol,
            contract_type=item["contractType"],
            status=item["status"],
            base_coin=item["baseCoin"],
            quote_coin=item["quoteCoin"],
            settle_coin=item["settleCoin"],
            min_price=_decimal(price["minPrice"], "minPrice"),
            max_price=_decimal(price["maxPrice"], "maxPrice"),
            tick_size=_decimal(price["tickSize"], "tickSize"),
            min_order_qty=_decimal(lot["minOrderQty"], "minOrderQty"),
            max_order_qty=_decimal(lot["maxOrderQty"], "maxOrderQty"),
            max_market_order_qty=_decimal(lot["maxMktOrderQty"], "maxMktOrderQty"),
            qty_step=_decimal(lot["qtyStep"], "qtyStep"),
            min_notional_value=_decimal(lot["minNotionalValue"], "minNotionalValue"),
            min_leverage=_decimal(leverage["minLeverage"], "minLeverage"),
            max_leverage=_decimal(leverage["maxLeverage"], "maxLeverage"),
            leverage_step=_decimal(leverage["leverageStep"], "leverageStep"),
            funding_interval_minutes=int(item["fundingInterval"]),
            upper_funding_rate=_decimal(item["upperFundingRate"], "upperFundingRate"),
            lower_funding_rate=_decimal(item["lowerFundingRate"], "lowerFundingRate"),
            unified_margin_trade=item["unifiedMarginTrade"],
            exchange_time_ms=int(payload["time"]),
        )
        positive_values = (
            metadata.min_price, metadata.max_price, metadata.tick_size,
            metadata.min_order_qty, metadata.max_order_qty,
            metadata.max_market_order_qty, metadata.qty_step,
            metadata.min_notional_value, metadata.min_leverage,
            metadata.max_leverage, metadata.leverage_step,
        )
        if any(value <= 0 for value in positive_values):
            raise ValueError("Bybit instrument filters and limits must be positive")
        if metadata.min_price > metadata.max_price:
            raise ValueError("Bybit instrument price bounds are inconsistent")
        if metadata.min_order_qty > metadata.max_order_qty:
            raise ValueError("Bybit instrument quantity bounds are inconsistent")
        if metadata.min_leverage > metadata.max_leverage:
            raise ValueError("Bybit instrument leverage bounds are inconsistent")
        if metadata.funding_interval_minutes <= 0:
            raise ValueError("invalid instrument funding interval")
        if not isinstance(metadata.unified_margin_trade, bool):
            raise ValueError("invalid unifiedMarginTrade flag")
        return metadata
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith("Bybit"):
            raise
        raise ValueError(f"malformed Bybit {symbol} instrument metadata: {exc}") from exc
    finally:
        if own_client:
            session.close()


def fetch_risk_limit_tiers(
    symbol: str = "BTCUSDT", *, client: httpx.Client | None = None
) -> tuple[RiskLimitTier, ...]:
    """Fetch Bybit V5 Risk Limit tiers; API IM/MM rates are already fractions."""
    if symbol != "BTCUSDT":
        raise ValueError("this research adapter currently permits BTCUSDT only")
    own_client = client is None
    session = client or httpx.Client(timeout=30.0)
    try:
        cursor = ""
        tiers: dict[int, RiskLimitTier] = {}
        seen_cursors: set[str] = set()
        while True:
            params: dict[str, Any] = {"category": "linear", "symbol": symbol}
            if cursor:
                params["cursor"] = cursor
            result = _request(session, "/v5/market/risk-limit", params)
            if result.get("category") != "linear":
                raise ValueError("Bybit risk-limit response category mismatch")
            items = result.get("list")
            if not isinstance(items, list):
                raise ValueError("Bybit risk-limit response has no result.list")
            for item in items:
                if not isinstance(item, dict) or item.get("symbol") != symbol:
                    raise ValueError("Bybit risk-limit response contains an invalid symbol row")
                is_lowest_risk = item.get("isLowestRisk") == 1
                raw_deduction = item.get("mmDeduction")
                if raw_deduction in (None, ""):
                    if not is_lowest_risk:
                        raise ValueError("Bybit mmDeduction is empty outside the lowest risk tier")
                    deduction = Decimal("0")
                else:
                    deduction = _decimal(raw_deduction, "mmDeduction")
                tier = RiskLimitTier(
                    risk_id=int(item["id"]),
                    risk_limit_value=_decimal(item["riskLimitValue"], "riskLimitValue"),
                    maintenance_margin_rate=_decimal(item["maintenanceMargin"], "maintenanceMargin"),
                    initial_margin_rate=_decimal(item["initialMargin"], "initialMargin"),
                    maintenance_margin_deduction=deduction,
                    max_leverage=_decimal(item["maxLeverage"], "maxLeverage"),
                    is_lowest_risk=is_lowest_risk,
                )
                if tier.risk_id in tiers and tiers[tier.risk_id] != tier:
                    raise ValueError(f"conflicting duplicate risk tier {tier.risk_id}")
                tiers[tier.risk_id] = tier
            next_cursor = result.get("nextPageCursor") or ""
            if not next_cursor:
                break
            if next_cursor in seen_cursors:
                raise ValueError("Bybit risk-limit pagination cursor repeated")
            seen_cursors.add(next_cursor)
            cursor = next_cursor
        ordered = tuple(sorted(tiers.values(), key=lambda tier: tier.risk_limit_value))
        if not ordered:
            raise ValueError(f"Bybit returned no risk-limit tiers for {symbol}")
        if any(
            tier.risk_id <= 0
            or tier.risk_limit_value <= 0
            or tier.maintenance_margin_rate <= 0
            or tier.initial_margin_rate <= 0
            or tier.max_leverage <= 0
            or tier.maintenance_margin_rate >= tier.initial_margin_rate
            for tier in ordered
        ):
            raise ValueError("invalid Bybit risk-limit tier values")
        if len({tier.risk_limit_value for tier in ordered}) != len(ordered):
            raise ValueError("duplicate Bybit risk-limit thresholds")
        if len({tier.risk_id for tier in ordered}) != len(ordered):
            raise ValueError("duplicate Bybit risk-limit identifiers")
        if sum(tier.is_lowest_risk for tier in ordered) != 1 or not ordered[0].is_lowest_risk:
            raise ValueError("Bybit risk-limit response must have exactly one lowest tier")
        for previous, current in zip(ordered, ordered[1:]):
            expected_deduction = (
                previous.risk_limit_value
                * (current.maintenance_margin_rate - previous.maintenance_margin_rate)
                + previous.maintenance_margin_deduction
            )
            if current.maintenance_margin_rate < previous.maintenance_margin_rate:
                raise ValueError("Bybit maintenance margin rates must not decrease across tiers")
            if current.maintenance_margin_deduction != expected_deduction:
                raise ValueError(
                    f"inconsistent Bybit mmDeduction for risk tier {current.risk_id}"
                )
        return ordered
    finally:
        if own_client:
            session.close()
