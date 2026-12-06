"""Load and verify the frozen 730-day Bybit BTCUSDT research dataset."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path, PurePosixPath
from typing import Any

from src.backtesting.bybit_market_data import (
    InstrumentMetadata,
    MarkPriceBar,
    RiskLimitTier,
    _decimal,
)
from src.backtesting.ledger import FundingSettlementEvent
from src.backtesting.partial_fills import (
    ExecutionMarketBar,
    LastPriceExecutionBar,
)
from src.market_data.models import Candle
from tools.research_results.audit_market_bundle import audit_payloads

REFERENCE_ID = "BYBIT_BTCUSDT_LINEAR_730D_2024-12-06_2026-12-06_V1"
EXPECTED_ARCHIVE_SHA256 = "8f63d3a7baa5b82d7d3e714dd266737149b0ad9cbf6839d591ce12897a6d87cf"
EXPECTED_MANIFEST_SHA256 = "331b3af510248bfac44ef0cc9130ee5fb47cf21739999fed7155ff3b459e3c74"
INTERVAL_MS = 900_000
_REQUIRED_MEMBERS = {
    "BTCUSDT_last_price_15m.csv",
    "BTCUSDT_last_price_15m-manifest.json",
    "BTCUSDT_last_price_1h.csv",
    "BTCUSDT_last_price_1h-manifest.json",
    "BTCUSDT_mark_price_15m.csv",
    "BTCUSDT_mark_price_15m-manifest.json",
    "BTCUSDT_mark_price_1h.csv",
    "BTCUSDT_mark_price_1h-manifest.json",
    "BTCUSDT_funding_rate_funding.csv",
    "BTCUSDT_funding_rate_funding-manifest.json",
    "instrument-metadata.json",
    "risk-limit.json",
    "BTCUSDT_historical_bundle_manifest.json",
}


@dataclass(frozen=True, slots=True)
class FrozenResearchDataset:
    reference_id: str
    archive_sha256: str
    bundle_manifest_sha256: str
    start_time_ms: int
    end_time_ms_exclusive: int
    last_price_15m: tuple[Candle, ...]
    last_price_1h: tuple[Candle, ...]
    mark_price_15m: tuple[MarkPriceBar, ...]
    mark_price_1h: tuple[MarkPriceBar, ...]
    paired_15m: tuple[ExecutionMarketBar, ...]
    funding_events: tuple[FundingSettlementEvent, ...]
    instrument: InstrumentMetadata
    risk_tiers: tuple[RiskLimitTier, ...]
    instrument_snapshot_retrieved_at: str
    risk_limit_snapshot_retrieved_at: str
    candidate_universe_sha256: str


def _json_object(payload: bytes, name: str) -> dict[str, Any]:
    try:
        value = json.loads(payload.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{name}: invalid UTF-8 JSON") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{name}: JSON root must be an object")
    return value


def _csv_rows(payload: bytes, name: str) -> list[dict[str, str]]:
    try:
        text = payload.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text, newline=""))
        if reader.fieldnames is None or not reader.fieldnames:
            raise ValueError("CSV header is missing")
        rows = list(reader)
    except (UnicodeDecodeError, csv.Error, ValueError) as exc:
        raise ValueError(f"{name}: invalid CSV: {exc}") from exc
    if any(None in row for row in rows):
        raise ValueError(f"{name}: row has more columns than header")
    return rows


def _snapshot_rows(snapshot: dict[str, Any], name: str) -> tuple[list[dict[str, Any]], int, str]:
    if (
        snapshot.get("snapshot_type") != "current_at_retrieval"
        or snapshot.get("historical_values_for_requested_range") is not False
        or snapshot.get("requested_range_is_not_supported_by_endpoint") is not True
        or snapshot.get("exchange") != "Bybit"
        or snapshot.get("api_version") != "V5"
        or snapshot.get("category") != "linear"
        or snapshot.get("symbol") != "BTCUSDT"
    ):
        raise ValueError(f"{name}: snapshot provenance or scope is invalid")
    pages = snapshot.get("pages")
    if not isinstance(pages, list) or not pages:
        raise ValueError(f"{name}: raw API pages are missing")
    rows: list[dict[str, Any]] = []
    exchange_time_ms: int | None = None
    for index, page in enumerate(pages):
        if not isinstance(page, dict) or page.get("retCode") != 0:
            raise ValueError(f"{name}: page {index} is not a successful Bybit V5 response")
        result = page.get("result")
        if not isinstance(result, dict) or result.get("category") != "linear":
            raise ValueError(f"{name}: page {index} result category is invalid")
        page_rows = result.get("list")
        if not isinstance(page_rows, list):
            raise ValueError(f"{name}: page {index} result.list is missing")
        page_time = page.get("time")
        if isinstance(page_time, bool) or not isinstance(page_time, int) or page_time <= 0:
            raise ValueError(f"{name}: page {index} exchange time is invalid")
        if exchange_time_ms is None:
            exchange_time_ms = page_time
        elif page_time != exchange_time_ms:
            raise ValueError(f"{name}: pages have inconsistent exchange timestamps")
        rows.extend(row for row in page_rows if isinstance(row, dict))
    retrieved_at = snapshot.get("retrieved_at_utc")
    if not isinstance(retrieved_at, str) or not retrieved_at.endswith("Z"):
        raise ValueError(f"{name}: retrieved_at_utc must be explicit UTC")
    return rows, exchange_time_ms or 0, retrieved_at


def _parse_instrument(snapshot: dict[str, Any]) -> tuple[InstrumentMetadata, str]:
    rows, exchange_time_ms, retrieved_at = _snapshot_rows(snapshot, "instrument-metadata.json")
    if len(rows) != 1:
        raise ValueError("instrument snapshot must contain exactly one BTCUSDT row")
    item = rows[0]
    if (
        item.get("symbol") != "BTCUSDT"
        or item.get("contractType") != "LinearPerpetual"
        or item.get("status") != "Trading"
        or (item.get("baseCoin"), item.get("quoteCoin"), item.get("settleCoin"))
        != ("BTC", "USDT", "USDT")
    ):
        raise ValueError("instrument snapshot does not describe active BTCUSDT USDT linear perpetual")
    try:
        price = item["priceFilter"]
        lot = item["lotSizeFilter"]
        leverage = item["leverageFilter"]
        metadata = InstrumentMetadata(
            symbol="BTCUSDT",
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
            exchange_time_ms=exchange_time_ms,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"instrument snapshot is malformed: {exc}") from exc
    positive = (
        metadata.min_price, metadata.max_price, metadata.tick_size,
        metadata.min_order_qty, metadata.max_order_qty, metadata.max_market_order_qty,
        metadata.qty_step, metadata.min_notional_value, metadata.min_leverage,
        metadata.max_leverage, metadata.leverage_step,
    )
    if any(value <= 0 for value in positive):
        raise ValueError("instrument snapshot contains non-positive filters")
    if (
        metadata.min_price > metadata.max_price
        or metadata.min_order_qty > metadata.max_order_qty
        or metadata.min_leverage > metadata.max_leverage
        or metadata.funding_interval_minutes <= 0
        or not isinstance(metadata.unified_margin_trade, bool)
    ):
        raise ValueError("instrument snapshot contains inconsistent filters")
    return metadata, retrieved_at


def _parse_risk_tiers(snapshot: dict[str, Any]) -> tuple[tuple[RiskLimitTier, ...], str]:
    rows, _, retrieved_at = _snapshot_rows(snapshot, "risk-limit.json")
    tiers: list[RiskLimitTier] = []
    for row in rows:
        if row.get("symbol") != "BTCUSDT":
            raise ValueError("risk-limit snapshot contains another symbol")
        lowest = row.get("isLowestRisk") == 1
        raw_deduction = row.get("mmDeduction")
        if raw_deduction in (None, ""):
            if not lowest:
                raise ValueError("risk-limit mmDeduction is empty outside lowest tier")
            deduction = Decimal("0")
        else:
            deduction = _decimal(raw_deduction, "mmDeduction")
        try:
            tier = RiskLimitTier(
                risk_id=int(row["id"]),
                risk_limit_value=_decimal(row["riskLimitValue"], "riskLimitValue"),
                maintenance_margin_rate=_decimal(row["maintenanceMargin"], "maintenanceMargin"),
                initial_margin_rate=_decimal(row["initialMargin"], "initialMargin"),
                maintenance_margin_deduction=deduction,
                max_leverage=_decimal(row["maxLeverage"], "maxLeverage"),
                is_lowest_risk=lowest,
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"risk-limit row is malformed: {exc}") from exc
        tiers.append(tier)
    ordered = tuple(sorted(tiers, key=lambda tier: tier.risk_limit_value))
    if not ordered or len({tier.risk_id for tier in ordered}) != len(ordered):
        raise ValueError("risk-limit snapshot is empty or has duplicate tier IDs")
    if len({tier.risk_limit_value for tier in ordered}) != len(ordered):
        raise ValueError("risk-limit snapshot has duplicate thresholds")
    if sum(tier.is_lowest_risk for tier in ordered) != 1 or not ordered[0].is_lowest_risk:
        raise ValueError("risk-limit snapshot must have exactly one lowest tier")
    for tier in ordered:
        if (
            tier.risk_id <= 0 or tier.risk_limit_value <= 0
            or tier.maintenance_margin_rate <= 0
            or tier.initial_margin_rate <= 0
            or tier.max_leverage <= 0
            or tier.maintenance_margin_rate >= tier.initial_margin_rate
        ):
            raise ValueError("risk-limit snapshot contains invalid tier values")
    for previous, current in zip(ordered, ordered[1:]):
        if current.maintenance_margin_rate < previous.maintenance_margin_rate:
            raise ValueError("risk-limit MMR decreases across tiers")
        expected = (
            previous.risk_limit_value
            * (current.maintenance_margin_rate - previous.maintenance_margin_rate)
            + previous.maintenance_margin_deduction
        )
        if current.maintenance_margin_deduction != expected:
            raise ValueError(f"risk-limit mmDeduction recurrence fails at tier {current.risk_id}")
    return ordered, retrieved_at


def _parse_last_candles(rows: list[dict[str, str]], interval: str) -> tuple[Candle, ...]:
    candles: list[Candle] = []
    previous = -1
    for row in rows:
        try:
            timestamp = int(row["timestamp_ms"])
            if row["symbol"] != "BTCUSDT" or row["interval"] != interval or row["price_type"] != "LAST_PRICE":
                raise ValueError("Last Price CSV identity mismatch")
            if row.get("quality_status") != "valid" or row.get("ohlc_valid") != "true":
                raise ValueError("Last Price CSV row is not marked valid")
            candle = Candle(
                symbol="BTCUSDT",
                interval=interval,
                open_time_ms=timestamp,
                open=_decimal(row["open"], "Last Price open"),
                high=_decimal(row["high"], "Last Price high"),
                low=_decimal(row["low"], "Last Price low"),
                close=_decimal(row["close"], "Last Price close"),
                base_volume=_decimal(row["base_volume"], "Last Price base volume"),
                quote_volume=_decimal(row["quote_volume"], "Last Price quote volume"),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"invalid Last Price {interval} CSV row: {exc}") from exc
        if timestamp <= previous or not candle.ohlc_valid:
            raise ValueError(f"Last Price {interval} timestamps/order/OHLC are invalid")
        if min(candle.open, candle.high, candle.low, candle.close) <= 0 or min(candle.base_volume, candle.quote_volume) < 0:
            raise ValueError(f"Last Price {interval} has non-positive prices or negative volume")
        candles.append(candle)
        previous = timestamp
    return tuple(candles)


def _parse_mark_candles(rows: list[dict[str, str]], interval: str) -> tuple[MarkPriceBar, ...]:
    candles: list[MarkPriceBar] = []
    previous = -1
    for row in rows:
        try:
            timestamp = int(row["timestamp_ms"])
            if row["symbol"] != "BTCUSDT" or row["interval"] != interval or row["price_type"] != "MARK_PRICE":
                raise ValueError("Mark Price CSV identity mismatch")
            if row.get("quality_status") != "valid" or row.get("ohlc_valid") != "true":
                raise ValueError("Mark Price CSV row is not marked valid")
            candle = MarkPriceBar(
                timestamp,
                *(_decimal(row[key], f"Mark Price {key}") for key in ("open", "high", "low", "close")),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"invalid Mark Price {interval} CSV row: {exc}") from exc
        if timestamp <= previous or not (
            candle.high >= max(candle.open, candle.close, candle.low)
            and candle.low <= min(candle.open, candle.close)
            and min(candle.open, candle.high, candle.low, candle.close) > 0
        ):
            raise ValueError(f"Mark Price {interval} timestamps/order/OHLC are invalid")
        candles.append(candle)
        previous = timestamp
    return tuple(candles)


def _parse_funding(rows: list[dict[str, str]]) -> tuple[tuple[int, Decimal], ...]:
    events: list[tuple[int, Decimal]] = []
    previous = -1
    for row in rows:
        try:
            timestamp = int(row["timestamp_ms"])
            rate = _decimal(row["funding_rate"], "funding_rate")
            if row["symbol"] != "BTCUSDT" or row.get("rate_valid") != "true":
                raise ValueError("Funding row identity/quality mismatch")
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"invalid Funding CSV row: {exc}") from exc
        if timestamp <= previous:
            raise ValueError("Funding timestamps must be strictly ascending and unique")
        if timestamp % INTERVAL_MS:
            raise ValueError("Funding event does not align to a Mark Price 15m open")
        events.append((timestamp, rate))
        previous = timestamp
    return tuple(events)


def load_frozen_research_dataset(
    archive_path: str | Path,
    reference_path: str | Path = "research-results/reference-datasets/BTCUSDT_BYBIT_730D_2024-12-06_2026-12-06.v1.json",
) -> FrozenResearchDataset:
    """Load only the exact frozen archive after SHA and semantic audit pass."""
    archive_bytes = Path(archive_path).read_bytes()
    archive_sha = hashlib.sha256(archive_bytes).hexdigest()
    if archive_sha != EXPECTED_ARCHIVE_SHA256:
        raise ValueError("archive SHA-256 does not match the frozen Stage 9.2 reference")
    reference = json.loads(Path(reference_path).read_text(encoding="utf-8"))
    if (
        reference.get("reference_id") != REFERENCE_ID
        or reference.get("status") != "FROZEN"
        or reference.get("archive", {}).get("sha256") != EXPECTED_ARCHIVE_SHA256
        or reference.get("bundle_manifest", {}).get("sha256") != EXPECTED_MANIFEST_SHA256
    ):
        raise ValueError("reference record does not match the approved frozen dataset identity")

    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as bundle:
        infos = bundle.infolist()
        names = [info.filename for info in infos if not info.is_dir()]
        if len(names) != len(set(names)):
            raise ValueError("archive contains duplicate member names")
        for name in names:
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts or "\\" in name:
                raise ValueError("archive contains an unsafe member path")
        if set(names) != _REQUIRED_MEMBERS:
            raise ValueError("archive member inventory differs from the frozen bundle contract")
        payloads = {name: bundle.read(name) for name in names}

    if hashlib.sha256(payloads["BTCUSDT_historical_bundle_manifest.json"]).hexdigest() != EXPECTED_MANIFEST_SHA256:
        raise ValueError("bundle manifest SHA-256 does not match the frozen reference")
    audit = audit_payloads(payloads)
    if audit.get("data_quality_status") != "PASS" or audit.get("status") != "PASS_WITH_LIMITATIONS" or audit.get("errors"):
        raise ValueError("frozen archive failed the Stage 9.0 semantic audit")

    manifest = _json_object(payloads["BTCUSDT_historical_bundle_manifest.json"], "bundle manifest")
    range_data = manifest.get("range", {})
    if range_data.get("start") != "2024-12-06T00:00:00Z" or range_data.get("end") != "2026-12-06T00:00:00Z" or range_data.get("semantics") != "[start,end)":
        raise ValueError("bundle range does not match the frozen 730-day reference")
    start_ms = int(range_data["start_time_ms"])
    end_ms = int(range_data["end_time_ms_exclusive"])

    last_15 = _parse_last_candles(_csv_rows(payloads["BTCUSDT_last_price_15m.csv"], "Last Price 15m"), "15m")
    last_1h = _parse_last_candles(_csv_rows(payloads["BTCUSDT_last_price_1h.csv"], "Last Price 1h"), "1h")
    mark_15 = _parse_mark_candles(_csv_rows(payloads["BTCUSDT_mark_price_15m.csv"], "Mark Price 15m"), "15m")
    mark_1h = _parse_mark_candles(_csv_rows(payloads["BTCUSDT_mark_price_1h.csv"], "Mark Price 1h"), "1h")
    funding_rows = _parse_funding(_csv_rows(payloads["BTCUSDT_funding_rate_funding.csv"], "Funding"))
    if (
        len(last_15) != 70_080 or len(mark_15) != 70_080
        or len(last_1h) != 17_520 or len(mark_1h) != 17_520
        or len(funding_rows) != 2_190
        or last_15[0].open_time_ms != start_ms
        or last_15[-1].open_time_ms + INTERVAL_MS != end_ms
    ):
        raise ValueError("frozen dataset row counts or UTC boundaries do not match reference")
    if tuple(row.timestamp_ms for row in mark_15) != tuple(row.open_time_ms for row in last_15):
        raise ValueError("Last and Mark 15m timestamp grids do not match")

    paired = tuple(
        ExecutionMarketBar(
            LastPriceExecutionBar(
                last.open_time_ms, last.symbol, last.open, last.high, last.low,
                last.close, last.base_volume, last.quote_volume,
            ),
            mark,
        )
        for last, mark in zip(last_15, mark_15, strict=True)
    )
    mark_by_time = {row.timestamp_ms: row.open for row in mark_15}
    funding = tuple(
        FundingSettlementEvent(
            event_id=f"bybit-funding-{timestamp}",
            timestamp_ms=timestamp,
            funding_rate=rate,
            mark_price=mark_by_time[timestamp],
        )
        for timestamp, rate in funding_rows
        if timestamp in mark_by_time
    )
    if len(funding) != len(funding_rows):
        raise ValueError("Funding settlement timestamp has no exact Mark Price 15m Open")

    instrument_snapshot = _json_object(payloads["instrument-metadata.json"], "instrument metadata")
    risk_snapshot = _json_object(payloads["risk-limit.json"], "risk limit")
    instrument, instrument_retrieved_at = _parse_instrument(instrument_snapshot)
    risk_tiers, risk_retrieved_at = _parse_risk_tiers(risk_snapshot)

    candidate_hash = hashlib.sha256(
        b"".join(row.last_price.timestamp_ms.to_bytes(8, "big") for row in paired[:-1])
    ).hexdigest()
    return FrozenResearchDataset(
        reference_id=REFERENCE_ID,
        archive_sha256=archive_sha,
        bundle_manifest_sha256=EXPECTED_MANIFEST_SHA256,
        start_time_ms=start_ms,
        end_time_ms_exclusive=end_ms,
        last_price_15m=last_15,
        last_price_1h=last_1h,
        mark_price_15m=mark_15,
        mark_price_1h=mark_1h,
        paired_15m=paired,
        funding_events=funding,
        instrument=instrument,
        risk_tiers=risk_tiers,
        instrument_snapshot_retrieved_at=instrument_retrieved_at,
        risk_limit_snapshot_retrieved_at=risk_retrieved_at,
        candidate_universe_sha256=candidate_hash,
    )
