import csv
import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from src.backtesting.bybit_market_data import MarkPriceBar
from src.market_data.mark_price_storage import (
    audit_mark_price_bars,
    write_mark_price_dataset,
)


def bar(timestamp: int, *, open_price: str = "100", high: str = "102",
        low: str = "99", close: str = "101") -> MarkPriceBar:
    return MarkPriceBar(
        timestamp,
        Decimal(open_price),
        Decimal(high),
        Decimal(low),
        Decimal(close),
    )


def test_mark_price_audit_accepts_complete_half_open_range():
    report = audit_mark_price_bars(
        [bar(0), bar(900_000)],
        "15m",
        0,
        1_800_000,
    )
    assert report.total_rows == 2
    assert report.is_complete_and_valid
    assert report.missing_times_ms == ()


def test_mark_price_audit_reports_gaps_duplicates_conflicts_and_invalid_ohlc():
    report = audit_mark_price_bars(
        [
            bar(0),
            bar(0, close="100.5"),
            bar(1_800_000, high="98"),
            bar(2_700_000),
        ],
        "15m",
        0,
        2_700_000,
    )
    assert report.duplicate_times_ms == (0,)
    assert report.conflicting_duplicate_times_ms == (0,)
    assert report.invalid_ohlc_times_ms == (1_800_000,)
    assert report.out_of_range_times_ms == (2_700_000,)
    assert report.missing_times_ms == (900_000,)
    assert not report.is_complete_and_valid


def test_mark_price_audit_rejects_unaligned_range():
    with pytest.raises(ValueError, match="candle-aligned"):
        audit_mark_price_bars([bar(0)], "15m", 1, 900_001)


def test_mark_price_persistence_writes_csv_and_provenance_manifest(tmp_path):
    csv_path, manifest_path, report = write_mark_price_dataset(
        [bar(900_000), bar(0)],
        tmp_path / "BTCUSDT_15m_mark_price.csv",
        symbol="BTCUSDT",
        interval="15m",
        start_time_ms=0,
        end_time_ms_exclusive=1_800_000,
        retrieved_at=datetime(2026, 12, 5, tzinfo=timezone.utc),
        code_version="test-commit",
    )

    assert report.is_complete_and_valid
    with csv_path.open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    assert [int(row["timestamp_ms"]) for row in rows] == [0, 900_000]
    assert {row["price_type"] for row in rows} == {"MARK_PRICE"}
    assert {row["category"] for row in rows} == {"linear"}
    assert rows[0]["timestamp"] == "1970-01-01T00:00:00.000Z"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["range_semantics"] == "[start_inclusive, end_exclusive)"
    assert manifest["requested_end_time_ms_exclusive"] == 1_800_000
    assert manifest["row_count"] == 2
    assert manifest["code_version"] == "test-commit"
    assert manifest["quality"]["complete_and_valid"] is True
    assert manifest["csv_sha256"] == hashlib.sha256(csv_path.read_bytes()).hexdigest()


@pytest.mark.parametrize(
    "bars",
    [
        [bar(0)],  # missing second candle
        [bar(0), bar(0)],  # duplicate
        [bar(0), bar(900_000, high="98")],  # invalid OHLC
    ],
)
def test_mark_price_persistence_refuses_untrusted_dataset(tmp_path, bars):
    output = tmp_path / "BTCUSDT_15m_mark_price.csv"
    with pytest.raises(ValueError, match="refusing to persist"):
        write_mark_price_dataset(
            bars,
            output,
            symbol="BTCUSDT",
            interval="15m",
            start_time_ms=0,
            end_time_ms_exclusive=1_800_000,
        )
    assert not output.exists()
    assert not output.with_suffix(".manifest.json").exists()


def test_mark_price_persistence_requires_timezone_aware_retrieval_time(tmp_path):
    with pytest.raises(ValueError, match="timezone-aware"):
        write_mark_price_dataset(
            [bar(0)],
            tmp_path / "BTCUSDT_15m_mark_price.csv",
            symbol="BTCUSDT",
            interval="15m",
            start_time_ms=0,
            end_time_ms_exclusive=900_000,
            retrieved_at=datetime(2026, 12, 5),
        )
