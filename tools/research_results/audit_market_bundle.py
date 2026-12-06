"""Semantic Stage 9.0 audit for a canonical Bybit BTCUSDT history bundle.

This module validates the five CSV datasets and the two explicitly current
metadata snapshots. It does not claim historical Risk Limit or funding-interval
semantics that the source endpoints cannot establish.
"""
from __future__ import annotations

import calendar
import csv
import hashlib
import io
import json
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any


SYMBOL = "BTCUSDT"
DATASETS = {
    "BTCUSDT_last_price_15m.csv": ("LAST_PRICE", "15m", 900_000, True),
    "BTCUSDT_last_price_1h.csv": ("LAST_PRICE", "1h", 3_600_000, True),
    "BTCUSDT_mark_price_15m.csv": ("MARK_PRICE", "15m", 900_000, False),
    "BTCUSDT_mark_price_1h.csv": ("MARK_PRICE", "1h", 3_600_000, False),
    "BTCUSDT_funding_rate_funding.csv": ("FUNDING_RATE", "funding", None, False),
}
SNAPSHOTS = ("instrument-metadata.json", "risk-limit.json")
BUNDLE_MANIFEST = "BTCUSDT_historical_bundle_manifest.json"


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _json(payloads: dict[str, bytes], name: str, errors: list[str]) -> dict[str, Any]:
    try:
        value = json.loads(payloads[name].decode("utf-8-sig"))
    except KeyError:
        errors.append(f"Missing JSON file: {name}")
        return {}
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        errors.append(f"Invalid JSON {name}: {exc}")
        return {}
    if not isinstance(value, dict):
        errors.append(f"JSON root must be an object: {name}")
        return {}
    return value


def _utc_ms(value: str) -> int:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValueError(f"timestamp is not explicit UTC: {value}")
    return calendar.timegm(parsed.utctimetuple()) * 1000 + parsed.microsecond // 1000


def _decimal(value: str, field: str, path: str) -> Decimal:
    try:
        parsed = Decimal(value)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{path}: invalid Decimal in {field}: {value!r}") from exc
    if not parsed.is_finite():
        raise ValueError(f"{path}: non-finite Decimal in {field}: {value!r}")
    return parsed


def _csv(payloads: dict[str, bytes], name: str, errors: list[str]) -> tuple[list[dict[str, str]], list[str]]:
    try:
        text = payloads[name].decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text, newline=""))
        if reader.fieldnames is None:
            raise ValueError("CSV has no header")
        rows = list(reader)
        if any(None in row for row in rows):
            raise ValueError("CSV row has more fields than its header")
        return rows, list(reader.fieldnames)
    except KeyError:
        errors.append(f"Missing CSV file: {name}")
    except (UnicodeDecodeError, csv.Error, ValueError) as exc:
        errors.append(f"Invalid CSV {name}: {exc}")
    return [], []


def _snapshot_rows(snapshot: dict[str, Any], filename: str, errors: list[str]) -> list[dict[str, Any]]:
    if snapshot.get("snapshot_type") != "current_at_retrieval":
        errors.append(f"{filename}: snapshot_type is not current_at_retrieval")
    if snapshot.get("historical_values_for_requested_range") is not False:
        errors.append(f"{filename}: historical_values_for_requested_range must be false")
    if snapshot.get("requested_range_is_not_supported_by_endpoint") is not True:
        errors.append(f"{filename}: missing endpoint range limitation flag")
    if snapshot.get("exchange") != "Bybit" or snapshot.get("api_version") != "V5":
        errors.append(f"{filename}: unexpected exchange or API version")
    if snapshot.get("category") != "linear" or snapshot.get("symbol") != SYMBOL:
        errors.append(f"{filename}: unexpected category or symbol")
    pages = snapshot.get("pages")
    if not isinstance(pages, list) or not pages:
        errors.append(f"{filename}: no raw API pages")
        return []
    rows: list[dict[str, Any]] = []
    for index, page in enumerate(pages):
        if not isinstance(page, dict) or page.get("retCode") != 0:
            errors.append(f"{filename}: page {index} has non-zero or missing retCode")
            continue
        page_rows = page.get("result", {}).get("list")
        if not isinstance(page_rows, list):
            errors.append(f"{filename}: page {index} result.list is missing")
            continue
        rows.extend(row for row in page_rows if isinstance(row, dict))
    return rows


def audit_payloads(payloads: dict[str, bytes]) -> dict[str, Any]:
    """Return a deterministic semantic audit report for a ZIP's file payloads."""
    errors: list[str] = []
    warnings = [
        "Instrument Metadata and Risk Limit are current retrieval-time snapshots, not historical values.",
        "Observed funding timestamps do not prove the historical funding interval configured by the exchange.",
        "SHA-256 agreement proves internal byte consistency, not authenticity of the original Bybit responses.",
    ]
    expected_files = {
        *DATASETS.keys(),
        *(name.replace(".csv", "-manifest.json") for name in DATASETS),
        *SNAPSHOTS,
        BUNDLE_MANIFEST,
    }
    missing_files = sorted(expected_files - payloads.keys())
    extra_files = sorted(payloads.keys() - expected_files)
    if missing_files:
        errors.append(f"Missing required bundle files: {missing_files}")
    if extra_files:
        errors.append(f"Unexpected bundle files: {extra_files}")

    bundle = _json(payloads, BUNDLE_MANIFEST, errors)
    if bundle.get("schema_version") != 2 or bundle.get("symbol") != SYMBOL:
        errors.append("Bundle manifest schema_version or symbol is invalid")
    range_data = bundle.get("range", {})
    if range_data.get("semantics") != "[start,end)":
        errors.append("Bundle range semantics must be [start,end)")
    try:
        start_ms = _utc_ms(range_data["start"])
        end_ms = _utc_ms(range_data["end"])
        if start_ms >= end_ms:
            raise ValueError("range start must precede range end")
    except (KeyError, TypeError, ValueError) as exc:
        errors.append(f"Invalid bundle UTC range: {exc}")
        start_ms = end_ms = 0

    file_declarations = bundle.get("files")
    declared_hashes: dict[str, str] = {}
    if not isinstance(file_declarations, list):
        errors.append("Bundle manifest files must be an array")
    else:
        for declaration in file_declarations:
            if not isinstance(declaration, dict):
                errors.append("Malformed bundle file hash declaration")
                continue
            name, digest = declaration.get("filename"), declaration.get("sha256")
            if not isinstance(name, str) or not isinstance(digest, str):
                errors.append("Bundle file declaration lacks filename or sha256")
                continue
            if name in declared_hashes:
                errors.append(f"Duplicate bundle hash declaration: {name}")
            declared_hashes[name] = digest.lower()
        expected_hash_files = expected_files - {BUNDLE_MANIFEST}
        if set(declared_hashes) != expected_hash_files:
            errors.append("Bundle manifest hash inventory does not match the 12 payload files")
        for name, expected in declared_hashes.items():
            if name in payloads and _sha256(payloads[name]) != expected:
                errors.append(f"Bundle SHA-256 mismatch: {name}")

    bundle_datasets = bundle.get("datasets")
    if not isinstance(bundle_datasets, list) or len(bundle_datasets) != 5:
        errors.append("Bundle manifest must contain exactly five dataset records")
        bundle_datasets = []
    bundle_dataset_keys = {
        (item.get("price_type"), item.get("interval"))
        for item in bundle_datasets if isinstance(item, dict)
    }
    expected_dataset_keys = {
        ("LAST_PRICE", "15m"), ("LAST_PRICE", "1h"),
        ("MARK_PRICE", "15m"), ("MARK_PRICE", "1h"),
        ("FUNDING_RATE", "funding"),
    }
    if bundle_dataset_keys != expected_dataset_keys:
        errors.append("Bundle dataset records do not match the required five datasets")

    dataset_rows: dict[str, list[dict[str, str]]] = {}
    dataset_timestamps: dict[str, list[int]] = {}
    dataset_stats: dict[str, Any] = {}

    for filename, (price_type, interval, step_ms, has_volume) in DATASETS.items():
        manifest_name = filename.replace(".csv", "-manifest.json")
        manifest = _json(payloads, manifest_name, errors)
        rows, headers = _csv(payloads, filename, errors)
        dataset_rows[filename] = rows
        required = {"timestamp", "timestamp_ms", "symbol"}
        if interval == "funding":
            required |= {"funding_rate", "rate_valid"}
        else:
            required |= {"interval", "price_type", "open", "high", "low", "close", "ohlc_valid", "quality_status"}
            if has_volume:
                required |= {"base_volume", "quote_volume"}
            if interval == "1h":
                required.add("aggregation_valid")
        if not required.issubset(headers):
            errors.append(f"{filename}: missing CSV columns {sorted(required - set(headers))}")

        if (
            manifest.get("exchange") != "Bybit"
            or manifest.get("api_version") != "V5"
            or manifest.get("category") != "linear"
            or manifest.get("symbol") != SYMBOL
            or manifest.get("price_type") != price_type
            or manifest.get("interval") != (None if interval == "funding" else interval)
            or manifest.get("range_semantics") != "[start, end)"
        ):
            errors.append(f"{manifest_name}: source, symbol, interval, or range metadata mismatch")
        if manifest.get("requested_start") != range_data.get("start") or manifest.get("requested_end") != range_data.get("end"):
            errors.append(f"{manifest_name}: requested range differs from bundle range")
        if manifest.get("row_count") != len(rows):
            errors.append(f"{manifest_name}: row_count differs from CSV")
        if "csv_sha256" in manifest and filename in payloads:
            if manifest["csv_sha256"] != _sha256(payloads[filename]):
                errors.append(f"{manifest_name}: CSV SHA-256 mismatch")
        else:
            errors.append(f"{manifest_name}: csv_sha256 is missing")

        timestamps: list[int] = []
        duplicates = 0
        out_of_range = 0
        invalid = 0
        seen: set[int] = set()
        for row_number, row in enumerate(rows, start=2):
            try:
                timestamp_ms = int(row["timestamp_ms"])
                if _utc_ms(row["timestamp"]) != timestamp_ms:
                    raise ValueError("timestamp and timestamp_ms disagree")
                timestamps.append(timestamp_ms)
                if timestamp_ms in seen:
                    duplicates += 1
                seen.add(timestamp_ms)
                if not start_ms <= timestamp_ms < end_ms:
                    out_of_range += 1
                if row["symbol"] != SYMBOL:
                    raise ValueError(f"unexpected symbol {row['symbol']!r}")
                if interval != "funding":
                    if row["interval"] != interval or row["price_type"] != price_type:
                        raise ValueError("CSV interval or price_type mismatch")
                    values = {key: _decimal(row[key], key, filename) for key in ("open", "high", "low", "close")}
                    if min(values.values()) <= 0 or values["high"] < max(values["open"], values["close"], values["low"]) or values["low"] > min(values["open"], values["close"], values["high"]):
                        raise ValueError("invalid OHLC relationship")
                    if row.get("ohlc_valid", "").lower() != "true" or row.get("quality_status") != "valid":
                        invalid += 1
                    if has_volume:
                        for key in ("base_volume", "quote_volume"):
                            if _decimal(row[key], key, filename) < 0:
                                raise ValueError(f"negative {key}")
                    if interval == "1h" and row.get("aggregation_valid", "").lower() != "true":
                        invalid += 1
                else:
                    _decimal(row["funding_rate"], "funding_rate", filename)
                    if row.get("rate_valid", "").lower() != "true":
                        invalid += 1
            except (KeyError, TypeError, ValueError) as exc:
                errors.append(f"{filename}:{row_number}: {exc}")

        dataset_timestamps[filename] = timestamps
        if timestamps != sorted(timestamps):
            errors.append(f"{filename}: timestamps are not ascending")
        if step_ms is not None and end_ms > start_ms:
            if start_ms % step_ms or end_ms % step_ms:
                errors.append(f"{filename}: requested range is not aligned to {interval}")
            expected_count = (end_ms - start_ms) // step_ms
            expected_grid = list(range(start_ms, end_ms, step_ms))
            missing = len(set(expected_grid) - set(timestamps))
            if len(timestamps) != expected_count or missing:
                errors.append(f"{filename}: incomplete grid; expected={expected_count}, received={len(timestamps)}, missing={missing}")
        else:
            expected_count = None
            missing = None

        quality = manifest.get("quality", {})
        if interval != "funding":
            if quality.get("expected") != expected_count or quality.get("received") != len(rows):
                errors.append(f"{manifest_name}: quality expected/received mismatch")
            if quality.get("missing") != 0 or quality.get("duplicates") != 0 or quality.get("invalid") != 0 or quality.get("out_of_range") != 0 or quality.get("complete") is not True:
                errors.append(f"{manifest_name}: source quality flags are not complete and clean")
        else:
            if quality.get("received") != len(rows) or quality.get("duplicates") != 0 or quality.get("out_of_range") != 0 or quality.get("complete") is not True:
                errors.append(f"{manifest_name}: funding quality flags are not clean")
            if duplicates or out_of_range or invalid:
                errors.append(f"{filename}: duplicate, out-of-range, or invalid funding rows")
        if interval != "funding" and (duplicates or out_of_range or invalid):
            errors.append(f"{filename}: duplicate, out-of-range, or invalid candle rows")

        dataset_stats[filename] = {
            "rows": len(rows),
            "expected_rows": expected_count,
            "missing_rows": missing,
            "duplicates_in_csv": duplicates,
            "out_of_range_rows": out_of_range,
            "invalid_rows": invalid,
            "first_timestamp_ms": timestamps[0] if timestamps else None,
            "last_timestamp_ms": timestamps[-1] if timestamps else None,
        }

    # Exact Decimal aggregation: four 15m bars form each 1h bar.
    for price_type in ("LAST_PRICE", "MARK_PRICE"):
        lower = f"BTCUSDT_{price_type.lower()}_15m.csv"
        higher = f"BTCUSDT_{price_type.lower()}_1h.csv"
        grouped: dict[int, list[dict[str, str]]] = {}
        for row in dataset_rows.get(lower, []):
            try:
                stamp = int(row["timestamp_ms"])
                grouped.setdefault((stamp // 3_600_000) * 3_600_000, []).append(row)
            except (KeyError, ValueError):
                continue
        mismatches = 0
        for hourly in dataset_rows.get(higher, []):
            try:
                stamp = int(hourly["timestamp_ms"])
                children = sorted(grouped.get(stamp, []), key=lambda row: int(row["timestamp_ms"]))
                if len(children) != 4 or [int(row["timestamp_ms"]) for row in children] != [stamp + index * 900_000 for index in range(4)]:
                    mismatches += 1
                    continue
                expected = {
                    "open": _decimal(children[0]["open"], "open", lower),
                    "high": max(_decimal(row["high"], "high", lower) for row in children),
                    "low": min(_decimal(row["low"], "low", lower) for row in children),
                    "close": _decimal(children[-1]["close"], "close", lower),
                }
                actual = {key: _decimal(hourly[key], key, higher) for key in expected}
                if actual != expected:
                    mismatches += 1
                if price_type == "LAST_PRICE":
                    for key in ("base_volume", "quote_volume"):
                        total = sum((_decimal(row[key], key, lower) for row in children), Decimal(0))
                        if _decimal(hourly[key], key, higher) != total:
                            mismatches += 1
            except (KeyError, ValueError, InvalidOperation):
                mismatches += 1
        if mismatches:
            errors.append(f"{price_type}: {mismatches} exact 15m-to-1h aggregation mismatches")
        dataset_stats[higher]["aggregation_mismatches"] = mismatches

    # Last and Mark must use the same candle-open timestamp grids.
    last_15 = dataset_timestamps.get("BTCUSDT_last_price_15m.csv", [])
    mark_15 = dataset_timestamps.get("BTCUSDT_mark_price_15m.csv", [])
    last_1h = dataset_timestamps.get("BTCUSDT_last_price_1h.csv", [])
    mark_1h = dataset_timestamps.get("BTCUSDT_mark_price_1h.csv", [])
    alignment_15m = last_15 == mark_15
    alignment_1h = last_1h == mark_1h
    if not alignment_15m or not alignment_1h:
        errors.append("Last Price and Mark Price timestamp grids do not match")
    if bundle.get("last_mark_timestamp_alignment") is not alignment_15m:
        errors.append("Bundle manifest Last/Mark alignment flag does not match recomputed 15m grid")

    # Funding cadence is reported, not treated as a historically proven constant.
    funding_rows = dataset_rows.get("BTCUSDT_funding_rate_funding.csv", [])
    funding_times = dataset_timestamps.get("BTCUSDT_funding_rate_funding.csv", [])
    intervals = [
        Decimal(funding_times[index] - funding_times[index - 1]) / Decimal(3_600_000)
        for index in range(1, len(funding_times))
    ]
    observed_counts = Counter(str(value) for value in intervals)
    funding_manifest = _json(payloads, "BTCUSDT_funding_rate_funding-manifest.json", errors)
    declared_intervals = funding_manifest.get("observed_interval_hours", [])
    try:
        normalized_declared = [Decimal(str(value)) for value in declared_intervals]
        if normalized_declared != intervals:
            errors.append("Funding manifest observed_interval_hours differs from CSV timestamps")
    except (InvalidOperation, TypeError):
        errors.append("Funding manifest observed_interval_hours is malformed")
    funding_stats = {
        "events": len(funding_rows),
        "observed_interval_hours_distribution": dict(sorted(observed_counts.items())),
        "minimum_interval_hours": str(min(intervals)) if intervals else None,
        "maximum_interval_hours": str(max(intervals)) if intervals else None,
        "historical_interval_proven": False,
    }

    snapshot_stats: dict[str, Any] = {}
    for filename in SNAPSHOTS:
        snapshot = _json(payloads, filename, errors)
        rows = _snapshot_rows(snapshot, filename, errors)
        if filename == "instrument-metadata.json":
            if not any(row.get("symbol") == SYMBOL for row in rows):
                errors.append("Instrument Metadata snapshot does not contain BTCUSDT")
        else:
            if not rows or any(row.get("symbol") != SYMBOL for row in rows):
                errors.append("Risk Limit snapshot is empty or contains another symbol")
        snapshot_stats[filename] = {
            "retrieved_at": snapshot.get("retrieved_at"),
            "raw_pages": len(snapshot.get("pages", [])) if isinstance(snapshot.get("pages"), list) else 0,
            "rows": len(rows),
            "historical_values_for_requested_range": snapshot.get("historical_values_for_requested_range"),
        }

    bundle_snapshots = bundle.get("snapshots", {})
    for key, filename in (("instrument_metadata", "instrument-metadata.json"), ("risk_limit", "risk-limit.json")):
        entry = bundle_snapshots.get(key, {}) if isinstance(bundle_snapshots, dict) else {}
        if entry.get("filename") != filename or entry.get("snapshot_type") != "current_at_retrieval" or entry.get("historical_values_for_requested_range") is not False:
            errors.append(f"Bundle snapshot declaration is invalid: {key}")
        if filename in payloads and entry.get("sha256") != _sha256(payloads[filename].decode("utf-8-sig").encode("utf-8")):
            # Snapshot hashes are over the exact JSON text before UTF-8 encoding; ZIP stores UTF-8 bytes.
            if entry.get("sha256") != _sha256(payloads[filename]):
                errors.append(f"Bundle snapshot SHA-256 mismatch: {filename}")

    duration_days = (end_ms - start_ms) // 86_400_000 if end_ms > start_ms else None
    return {
        "status": "PASS_WITH_LIMITATIONS" if not errors else "FAIL",
        "data_quality_status": "PASS" if not errors else "FAIL",
        "symbol": SYMBOL,
        "range_utc": range_data if range_data else None,
        "duration_days": duration_days,
        "datasets": dataset_stats,
        "last_mark_alignment": {"15m": alignment_15m, "1h": alignment_1h},
        "funding": funding_stats,
        "snapshots": snapshot_stats,
        "limitations": warnings,
        "errors": errors,
    }
