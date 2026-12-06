"""Run Stage 9.3 NO_TRADE, Buy & Hold and Random Entry controls on frozen Bybit data."""
from __future__ import annotations

import argparse
import calendar
import csv
import gzip
import hashlib
import io
import json
import os
import tempfile
import zipfile
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from src.backtesting.research_baselines import BaselineResult, run_buy_and_hold_baseline, run_no_trade_baseline
from src.backtesting.random_entry_baselines import run_random_entry_control
from src.backtesting.research_dataset import load_frozen_research_dataset
from src.market_data.models import Candle
from tools.research_results.inspect_bundle import inspect_archive

REFERENCE_ID = "BYBIT_BTCUSDT_LINEAR_730D_2024-12-06_2026-12-06_V1"
LAST_15M_MEMBER = "BTCUSDT_last_price_15m.csv"
LAST_15M_MANIFEST = "BTCUSDT_last_price_15m-manifest.json"
ZERO = Decimal("0")


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _path_details_semantic_sha256(paths: list[dict[str, Any]]) -> str:
    """Hash ordered path records while excluding only per-run code provenance."""
    digest = hashlib.sha256()
    for path in paths:
        if not isinstance(path, dict):
            raise TypeError("path details must contain JSON objects")
        semantic_path = {key: value for key, value in path.items() if key != "code_revision"}
        canonical = json.dumps(
            semantic_path, ensure_ascii=False, separators=(",", ":"), sort_keys=True
        ).encode("utf-8")
        digest.update(canonical)
        digest.update(b"\n")
    return digest.hexdigest()


def _utc_ms(value: str) -> int:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValueError(f"timestamp must be explicit UTC: {value}")
    return calendar.timegm(parsed.utctimetuple()) * 1000 + parsed.microsecond // 1000


def parse_last_price_15m_csv(payload: bytes, *, expected_rows: int | None = None) -> tuple[Candle, ...]:
    """Parse a verified Last Price 15m CSV without float conversions."""
    try:
        reader = csv.DictReader(io.StringIO(payload.decode("utf-8-sig"), newline=""))
        required = {
            "timestamp", "timestamp_ms", "symbol", "interval", "price_type",
            "open", "high", "low", "close", "base_volume", "quote_volume",
            "ohlc_valid", "quality_status",
        }
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            raise ValueError("Last Price 15m CSV is missing required columns")
        candles: list[Candle] = []
        previous = -1
        for line_number, row in enumerate(reader, start=2):
            if None in row:
                raise ValueError(f"CSV line {line_number} has extra columns")
            if row["symbol"] != "BTCUSDT" or row["interval"] != "15m" or row["price_type"] != "LAST_PRICE":
                raise ValueError(f"CSV line {line_number} has wrong source identity")
            if row["quality_status"] != "valid" or row["ohlc_valid"].lower() != "true":
                raise ValueError(f"CSV line {line_number} is not quality-verified")
            try:
                timestamp_ms = int(row["timestamp_ms"])
                if _utc_ms(row["timestamp"]) != timestamp_ms:
                    raise ValueError("timestamp and timestamp_ms disagree")
                values = {
                    field: Decimal(row[field])
                    for field in ("open", "high", "low", "close", "base_volume", "quote_volume")
                }
            except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
                raise ValueError(f"CSV line {line_number} contains invalid values: {exc}") from exc
            if any(not value.is_finite() for value in values.values()):
                raise ValueError(f"CSV line {line_number} contains non-finite values")
            if timestamp_ms < 0 or timestamp_ms % 900_000:
                raise ValueError(f"CSV line {line_number} timestamp is not aligned to 15m")
            if previous >= 0 and timestamp_ms - previous != 900_000:
                raise ValueError(f"CSV line {line_number} is duplicate, unordered, or gapped")
            if min(values[field] for field in ("open", "high", "low", "close")) <= ZERO:
                raise ValueError(f"CSV line {line_number} has non-positive OHLC")
            if values["high"] < max(values["open"], values["close"], values["low"]):
                raise ValueError(f"CSV line {line_number} has invalid high")
            if values["low"] > min(values["open"], values["close"], values["high"]):
                raise ValueError(f"CSV line {line_number} has invalid low")
            if values["base_volume"] < ZERO or values["quote_volume"] < ZERO:
                raise ValueError(f"CSV line {line_number} has negative volume")
            candles.append(Candle(
                symbol="BTCUSDT", interval="15m", open_time_ms=timestamp_ms,
                open=values["open"], high=values["high"], low=values["low"],
                close=values["close"], base_volume=values["base_volume"],
                quote_volume=values["quote_volume"],
            ))
            previous = timestamp_ms
    except (UnicodeDecodeError, csv.Error) as exc:
        raise ValueError(f"cannot decode Last Price 15m CSV: {exc}") from exc
    if expected_rows is not None and len(candles) != expected_rows:
        raise ValueError(f"Last Price 15m row count mismatch: expected {expected_rows}, got {len(candles)}")
    if len(candles) < 2:
        raise ValueError("at least two Last Price 15m candles are required")
    return tuple(candles)


def _result_payload(result: BaselineResult) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for field in (
        "name", "exposure", "completed_trades", "rejected_trades", "open_at_end",
        "liquidation_count", "long_trades", "short_trades", "exposure_time_ms",
    ):
        payload[field] = getattr(result, field)
    for field in (
        "initial_equity", "final_equity", "gross_pnl", "fees_paid", "spread_cost",
        "impact_cost", "funding_cashflow", "net_pnl", "net_return",
        "max_drawdown", "turnover_usdt",
    ):
        payload[field] = str(getattr(result, field))
    payload["gross_return"] = str(result.gross_pnl / result.initial_equity)
    payload["max_drawdown_duration_ms"] = result.max_drawdown_duration_ms
    return payload


def run_frozen_bundle_baselines(
    archive_path: str | Path, reference_path: str | Path, *, code_revision: str
) -> dict[str, Any]:
    archive_file = Path(archive_path)
    reference = json.loads(Path(reference_path).read_text(encoding="utf-8"))
    if reference.get("reference_id") != REFERENCE_ID or reference.get("status") != "FROZEN":
        raise ValueError("reference dataset record is not the approved frozen BTCUSDT V1")
    archive_bytes = archive_file.read_bytes()
    archive_sha = _sha256(archive_bytes)
    archive_record = reference.get("archive", {})
    if archive_sha != archive_record.get("sha256") or len(archive_bytes) != archive_record.get("size_bytes"):
        raise ValueError("archive bytes do not match the frozen reference record")

    with tempfile.TemporaryDirectory(prefix="stage-9-3-") as temp_dir:
        intake = inspect_archive(str(archive_file), str(Path(temp_dir) / "intake-report.json"))
    audit = intake.get("stage_9_0_audit", {})
    if intake.get("status") != "INTAKE_OK" or audit.get("data_quality_status") != "PASS" or audit.get("status") != "PASS_WITH_LIMITATIONS":
        raise ValueError(f"frozen archive failed intake/data-quality gate: {intake.get('errors', [])}; {audit.get('errors', [])}")

    dataset = next((item for item in reference.get("datasets", []) if item.get("name") == "Last Price 15m"), None)
    if not isinstance(dataset, dict):
        raise ValueError("frozen reference record lacks Last Price 15m dataset")
    with zipfile.ZipFile(archive_file) as bundle:
        csv_payload = bundle.read(LAST_15M_MEMBER)
        manifest_payload = bundle.read(LAST_15M_MANIFEST)
    if _sha256(csv_payload) != dataset.get("csv_sha256"):
        raise ValueError("Last Price 15m CSV hash differs from frozen reference record")
    if _sha256(manifest_payload) != dataset.get("dataset_manifest_sha256"):
        raise ValueError("Last Price 15m manifest hash differs from frozen reference record")
    manifest = json.loads(manifest_payload.decode("utf-8-sig"))
    if manifest.get("csv_sha256") != dataset.get("csv_sha256") or manifest.get("row_count") != dataset.get("rows"):
        raise ValueError("Last Price 15m manifest content differs from frozen reference record")

    candles = parse_last_price_15m_csv(csv_payload, expected_rows=dataset["rows"])
    scope = reference["scope"]["range_utc"]
    if candles[0].open_time_ms != _utc_ms(scope["start"]):
        raise ValueError("first Last Price 15m candle does not match frozen range start")
    if candles[-1].open_time_ms + 900_000 != _utc_ms(scope["end"]):
        raise ValueError("last Last Price 15m candle does not close at frozen range end")

    assumptions = {
        "initial_capital_usdt": "10000",
        "buy_and_hold_fee_rate": "0.00055",
        "buy_and_hold_spread_bps_per_execution": "1",
        "buy_and_hold_fixed_impact_bps_per_execution": "1",
        "buy_and_hold_exposure": "unleveraged_spot_like_price_exposure",
        "no_trade_exposure": "cash_only",
        "buy_and_hold_note": "descriptive only; not directly comparable with leveraged perpetual controls",
    }
    config_hash = _sha256(json.dumps(assumptions, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    no_trade = run_no_trade_baseline(Decimal(assumptions["initial_capital_usdt"]))
    buy_hold = run_buy_and_hold_baseline(
        candles,
        initial_capital=Decimal(assumptions["initial_capital_usdt"]),
        taker_fee_rate=Decimal(assumptions["buy_and_hold_fee_rate"]),
        spread_bps=Decimal(assumptions["buy_and_hold_spread_bps_per_execution"]),
        impact_bps=Decimal(assumptions["buy_and_hold_fixed_impact_bps_per_execution"]),
    )
    frozen_dataset = load_frozen_research_dataset(archive_file, reference_path)
    random_entry = run_random_entry_control(
        frozen_dataset, code_revision=code_revision, path_count=1000,
        master_seed=20261206, sample_size_per_path=1000,
    )
    path_details = random_entry.pop("paths")
    random_entry["path_summaries"] = [
        {
            "path_index": path["path_index"],
            "path_seed": path["path_seed"],
            "status": path["status"],
            "failure": path["failure"],
            "sample_size": path["sample_size"],
            "selected_timestamps_sha256": path["selected_timestamps_sha256"],
            "metrics": path["metrics"],
        }
        for path in path_details
    ]
    random_entry["path_details"] = path_details
    return {
        "schema_version": 2,
        "experiment_id": "STAGE_9_3_CONTROL_BASELINES_V2",
        "status": "COMPLETED" if random_entry["status"] == "COMPLETED" else "INCOMPLETE",
        "reference_dataset_id": REFERENCE_ID,
        "reference_range_utc": scope,
        "archive_sha256": archive_sha,
        "last_price_15m_sha256": dataset["csv_sha256"],
        "last_price_15m_rows": len(candles),
        "first_candle_open_ms": candles[0].open_time_ms,
        "last_candle_open_ms": candles[-1].open_time_ms,
        "code_revision": code_revision,
        "config_sha256": config_hash,
        "assumptions": assumptions,
        "data_quality": {
            "intake_status": intake["status"],
            "data_quality_status": audit["data_quality_status"],
            "audit_status": audit["status"],
            "limitations": audit.get("limitations", []),
        },
        "baselines": {
            "NO_TRADE": _result_payload(no_trade),
            "BUY_AND_HOLD": _result_payload(buy_hold),
            "RANDOM_ENTRY": random_entry,
        },
        "scope_note": "NO_TRADE, descriptive Buy & Hold, and the 1,000-path Random Entry perpetual control are included. No H1 strategy results are included.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", default="research-results/inbox/BTCUSDT_historical_bundle 2.zip")
    parser.add_argument("--reference", default="research-results/reference-datasets/BTCUSDT_BYBIT_730D_2024-12-06_2026-12-06.v1.json")
    parser.add_argument("--output", required=True)
    parser.add_argument("--random-entry-details-output", default="research-results/baselines/stage-9.3-random-entry-paths.v1.json.gz")
    parser.add_argument("--code-revision", default=os.environ.get("GITHUB_SHA", "working-tree-uncommitted"))
    args = parser.parse_args()
    report = run_frozen_bundle_baselines(args.archive, args.reference, code_revision=args.code_revision)
    random_entry = report["baselines"]["RANDOM_ENTRY"]
    details = random_entry.pop("path_details")
    random_entry["path_details_semantic_sha256"] = _path_details_semantic_sha256(details)
    random_entry["path_details_semantic_checksum_version"] = "stage-9.3-path-semantic-v1"
    details_payload = json.dumps(details, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    compressed_details = gzip.compress(details_payload, mtime=0)
    details_path = Path(args.random_entry_details_output)
    details_path.parent.mkdir(parents=True, exist_ok=True)
    details_path.write_bytes(compressed_details)
    random_entry["path_details_artifact"] = {
        "path": str(details_path),
        "sha256": _sha256(compressed_details),
        "size_bytes": len(compressed_details),
        "compression": "gzip-json-mtime-zero",
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "reference_dataset_id": report["reference_dataset_id"],
        "last_price_15m_rows": report["last_price_15m_rows"],
        "config_sha256": report["config_sha256"],
        "output": str(output),
        "random_entry_status": random_entry["status"],
        "random_entry_paths": random_entry["aggregates"]["paths_requested"],
        "random_entry_details": str(details_path),
    }, ensure_ascii=False))

if __name__ == "__main__":
    main()
