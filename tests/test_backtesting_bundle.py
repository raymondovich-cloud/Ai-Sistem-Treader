import csv
import io

import pytest

from src.backtesting.bundle_cli import parse_dataset


def _dataset(symbol: str = "BTCUSDT", interval: str = "15m", count: int = 3) -> dict:
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=[
        "timestamp_ms", "symbol", "open", "high", "low", "close", "quality_status"
    ])
    writer.writeheader()
    step = 900_000 if interval == "15m" else 3_600_000
    for index in range(count):
        close = 100 + index
        writer.writerow({
            "timestamp_ms": index * step,
            "symbol": symbol,
            "open": close,
            "high": close + 1,
            "low": close - 1,
            "close": close,
            "quality_status": "valid",
        })
    return {
        "symbol": symbol,
        "interval": interval,
        "csv": stream.getvalue(),
        "expected": count,
        "received": count,
        "missing": 0,
        "duplicates": 0,
        "valid_count": count,
        "invalid_count": 0,
    }


def test_legacy_bundle_parser_rejects_nonzero_quality_counters():
    item = _dataset()
    item["missing"] = 1
    with pytest.raises(ValueError, match="quality counters"):
        parse_dataset(item)
