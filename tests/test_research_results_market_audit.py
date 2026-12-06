from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from tools.research_results.audit_market_bundle import audit_payloads


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _utc(ms: int) -> str:
    value = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=ms)
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _csv_bytes(headers: list[str], rows: list[dict[str, str]]) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=headers, lineterminator="\r\n")
    writer.writeheader()
    writer.writerows(rows)
    return ("\ufeff" + stream.getvalue()).encode("utf-8")


def _make_payloads(*, gap: bool = False, aggregation_error: bool = False) -> dict[str, bytes]:
    start = 1_767_225_600_000  # 2026-01-01T00:00:00Z
    end = start + 86_400_000
    payloads: dict[str, bytes] = {}
    dataset_manifests: list[dict[str, Any]] = []

    for price_type in ("LAST_PRICE", "MARK_PRICE"):
        fifteen: list[dict[str, str]] = []
        for index in range(96):
            stamp = start + index * 900_000
            base = Decimal("100") + Decimal(index) + (Decimal("10") if price_type == "MARK_PRICE" else Decimal(0))
            row = {
                "timestamp": _utc(stamp),
                "timestamp_ms": str(stamp),
                "symbol": "BTCUSDT",
                "interval": "15m",
                "price_type": price_type,
                "open": str(base),
                "high": str(base + Decimal("3")),
                "low": str(base - Decimal("2")),
                "close": str(base + Decimal("1")),
                "ohlc_valid": "true",
                "quality_status": "valid",
            }
            if price_type == "LAST_PRICE":
                row["base_volume"] = "1.25"
                row["quote_volume"] = "125.00"
            fifteen.append(row)
        if gap and price_type == "LAST_PRICE":
            fifteen.pop(7)

        hourly: list[dict[str, str]] = []
        for hour in range(24):
            children = [row for row in fifteen if int(row["timestamp_ms"]) // 3_600_000 == (start // 3_600_000) + hour]
            if len(children) != 4:
                # The gap fixture deliberately retains a complete independent 1h series.
                full_children = [
                    {
                        "open": str(Decimal("100") + Decimal(hour * 4 + offset) + (Decimal("10") if price_type == "MARK_PRICE" else Decimal(0))),
                        "high": str(Decimal("100") + Decimal(hour * 4 + offset) + (Decimal("10") if price_type == "MARK_PRICE" else Decimal(0)) + Decimal("3")),
                        "low": str(Decimal("100") + Decimal(hour * 4 + offset) + (Decimal("10") if price_type == "MARK_PRICE" else Decimal(0)) - Decimal("2")),
                        "close": str(Decimal("100") + Decimal(hour * 4 + offset) + (Decimal("10") if price_type == "MARK_PRICE" else Decimal(0)) + Decimal("1")),
                        "base_volume": "1.25",
                        "quote_volume": "125.00",
                    }
                    for offset in range(4)
                ]
                children_for_hour = full_children
            else:
                children_for_hour = children
            stamp = start + hour * 3_600_000
            hrow = {
                "timestamp": _utc(stamp),
                "timestamp_ms": str(stamp),
                "symbol": "BTCUSDT",
                "interval": "1h",
                "price_type": price_type,
                "open": children_for_hour[0]["open"],
                "high": str(max(Decimal(row["high"]) for row in children_for_hour)),
                "low": str(min(Decimal(row["low"]) for row in children_for_hour)),
                "close": children_for_hour[-1]["close"],
                "ohlc_valid": "true",
                "quality_status": "valid",
                "aggregation_valid": "true",
            }
            if price_type == "LAST_PRICE":
                hrow["base_volume"] = str(sum((Decimal(row["base_volume"]) for row in children_for_hour), Decimal(0)))
                hrow["quote_volume"] = str(sum((Decimal(row["quote_volume"]) for row in children_for_hour), Decimal(0)))
            if aggregation_error and price_type == "LAST_PRICE" and hour == 0:
                hrow["close"] = str(Decimal(hrow["close"]) + Decimal("1"))
            hourly.append(hrow)

        for interval, rows in (("15m", fifteen), ("1h", hourly)):
            filename = f"BTCUSDT_{price_type.lower()}_{interval}.csv"
            headers = [
                "timestamp", "timestamp_ms", "symbol", "interval", "price_type",
                "open", "high", "low", "close",
            ]
            if price_type == "LAST_PRICE":
                headers += ["base_volume", "quote_volume"]
            if interval == "1h":
                headers.append("aggregation_valid")
            headers += ["ohlc_valid", "quality_status"]
            csv_payload = _csv_bytes(headers, rows)
            payloads[filename] = csv_payload
            expected_rows = 96 if interval == "15m" else 24
            missing = expected_rows - len(rows)
            manifest = {
                "schema_version": 1,
                "exchange": "Bybit",
                "api_version": "V5",
                "endpoint": "/v5/market/kline" if price_type == "LAST_PRICE" else "/v5/market/mark-price-kline",
                "category": "linear",
                "symbol": "BTCUSDT",
                "price_type": price_type,
                "interval": interval,
                "range_semantics": "[start, end)",
                "requested_start": _utc(start),
                "requested_end": _utc(end),
                "retrieved_at": _utc(end + 1_000),
                "row_count": len(rows),
                "quality": {
                    "expected": expected_rows,
                    "received": len(rows),
                    "missing": missing,
                    "duplicates": 0,
                    "invalid": 0,
                    "out_of_range": 0,
                    "complete": missing == 0,
                },
                "csv_sha256": _sha(csv_payload),
            }
            manifest_name = filename.replace(".csv", "-manifest.json")
            payloads[manifest_name] = json.dumps(manifest, separators=(",", ":")).encode()
            dataset_manifests.append({"price_type": price_type, "interval": interval, "manifest": manifest})

    funding_rows = [
        {
            "timestamp": _utc(start + index * 28_800_000),
            "timestamp_ms": str(start + index * 28_800_000),
            "symbol": "BTCUSDT",
            "funding_rate": "-0.0001",
            "rate_valid": "true",
        }
        for index in range(3)
    ]
    funding_name = "BTCUSDT_funding_rate_funding.csv"
    funding_csv = _csv_bytes(
        ["timestamp", "timestamp_ms", "symbol", "funding_rate", "rate_valid"],
        funding_rows,
    )
    payloads[funding_name] = funding_csv
    funding_manifest = {
        "schema_version": 1,
        "exchange": "Bybit",
        "api_version": "V5",
        "endpoint": "/v5/market/funding/history",
        "category": "linear",
        "symbol": "BTCUSDT",
        "price_type": "FUNDING_RATE",
        "interval": None,
        "range_semantics": "[start, end)",
        "requested_start": _utc(start),
        "requested_end": _utc(end),
        "retrieved_at": _utc(end + 1_000),
        "row_count": 3,
        "quality": {"expected": None, "received": 3, "missing": None, "duplicates": 0, "out_of_range": 0, "complete": True},
        "observed_interval_hours": [8, 8],
        "csv_sha256": _sha(funding_csv),
    }
    payloads[funding_name.replace(".csv", "-manifest.json")] = json.dumps(funding_manifest, separators=(",", ":")).encode()
    dataset_manifests.append({"price_type": "FUNDING_RATE", "interval": "funding", "manifest": funding_manifest})

    instrument = {
        "schema_version": 1, "snapshot_type": "current_at_retrieval",
        "historical_values_for_requested_range": False,
        "requested_range_is_not_supported_by_endpoint": True,
        "warning": "Current snapshot only", "exchange": "Bybit", "api_version": "V5",
        "endpoint": "/v5/market/instruments-info", "category": "linear", "symbol": "BTCUSDT",
        "retrieved_at": _utc(end + 2_000),
        "pages": [{"retCode": 0, "retMsg": "OK", "result": {"list": [{"symbol": "BTCUSDT", "contractType": "LinearPerpetual"}]}}],
    }
    risk = {
        "schema_version": 1, "snapshot_type": "current_at_retrieval",
        "historical_values_for_requested_range": False,
        "requested_range_is_not_supported_by_endpoint": True,
        "warning": "Current snapshot only", "exchange": "Bybit", "api_version": "V5",
        "endpoint": "/v5/market/risk-limit", "category": "linear", "symbol": "BTCUSDT",
        "retrieved_at": _utc(end + 3_000),
        "pages": [{"retCode": 0, "retMsg": "OK", "result": {"list": [{"symbol": "BTCUSDT", "riskId": 1}]}}],
    }
    payloads["instrument-metadata.json"] = json.dumps(instrument, separators=(",", ":")).encode()
    payloads["risk-limit.json"] = json.dumps(risk, separators=(",", ":")).encode()

    files = [{"filename": name, "sha256": _sha(data)} for name, data in sorted(payloads.items())]
    bundle = {
        "schema_version": 2,
        "symbol": "BTCUSDT",
        "range": {"start": _utc(start), "end": _utc(end), "semantics": "[start,end)", "end_date_selection": "inclusive UTC calendar date; stored end is exclusive"},
        "retrieved_at": _utc(end + 4_000),
        "last_mark_timestamp_alignment": True,
        "datasets": dataset_manifests,
        "snapshots": {
            "instrument_metadata": {"filename": "instrument-metadata.json", "snapshot_type": "current_at_retrieval", "retrieved_at": instrument["retrieved_at"], "endpoint": instrument["endpoint"], "sha256": _sha(payloads["instrument-metadata.json"]), "historical_values_for_requested_range": False},
            "risk_limit": {"filename": "risk-limit.json", "snapshot_type": "current_at_retrieval", "retrieved_at": risk["retrieved_at"], "endpoint": risk["endpoint"], "sha256": _sha(payloads["risk-limit.json"]), "historical_values_for_requested_range": False},
        },
        "files": files,
    }
    payloads["BTCUSDT_historical_bundle_manifest.json"] = json.dumps(bundle, separators=(",", ":")).encode()
    return payloads


def test_semantic_audit_accepts_complete_aligned_bundle_with_explicit_limitations() -> None:
    report = audit_payloads(_make_payloads())

    assert report["status"] == "PASS_WITH_LIMITATIONS"
    assert report["errors"] == []
    assert report["last_mark_alignment"] == {"15m": True, "1h": True}
    assert report["datasets"]["BTCUSDT_last_price_15m.csv"]["rows"] == 96
    assert report["datasets"]["BTCUSDT_last_price_1h.csv"]["aggregation_mismatches"] == 0
    assert report["funding"]["observed_interval_hours_distribution"] == {"8": 2}
    assert report["funding"]["historical_interval_proven"] is False


def test_semantic_audit_rejects_missing_candle_from_expected_grid() -> None:
    report = audit_payloads(_make_payloads(gap=True))

    assert report["status"] == "FAIL"
    assert any("incomplete grid" in error for error in report["errors"])


def test_semantic_audit_rejects_1h_aggregation_mismatch() -> None:
    report = audit_payloads(_make_payloads(aggregation_error=True))

    assert report["status"] == "FAIL"
    assert any("aggregation mismatches" in error for error in report["errors"])
