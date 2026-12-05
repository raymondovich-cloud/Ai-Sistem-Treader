import csv
import io
import json

import pytest

from src.backtesting import bundle_cli


def make_dataset(symbol, interval, count=70):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=[
        "timestamp_ms", "symbol", "open", "high", "low", "close", "quality_status"
    ])
    writer.writeheader()
    for i in range(count):
        close = 100 + i * 0.1
        writer.writerow({
            "timestamp_ms": i * (900_000 if interval == "15m" else 3_600_000),
            "symbol": symbol, "open": close, "high": close + 0.5,
            "low": close - 0.5, "close": close, "quality_status": "valid",
        })
    return {
        "symbol": symbol, "interval": interval, "csv": stream.getvalue(),
        "expected": count, "received": count, "missing": 0, "duplicates": 0,
        "valid_count": count, "invalid_count": 0,
    }


def test_bundle_runner_processes_exact_six_datasets(monkeypatch, tmp_path):
    pairs = [
        ("BTCUSDT", "15m"), ("BTCUSDT", "1h"),
        ("ETHUSDT", "15m"), ("ETHUSDT", "1h"),
        ("SOLUSDT", "15m"), ("SOLUSDT", "1h"),
    ]
    bundle = {
        "schema_version": 1,
        "source": "Bybit V5 public linear market API",
        "created_at": "2026-12-05T00:00:00Z",
        "days": 30,
        "datasets": [make_dataset(*pair) for pair in pairs],
    }

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return bundle

    monkeypatch.setattr(bundle_cli.httpx, "get", lambda *args, **kwargs: FakeResponse())
    funding_calls = []
    monkeypatch.setattr(
        bundle_cli,
        "fetch_historical_funding_events",
        lambda symbol, start, end: funding_calls.append((symbol, start, end)) or (),
    )
    args = type("Args", (), {
        "share_url": "https://ai-sistem-treader-share.shkeltinsh-b-r.workers.dev/share/00000000-0000-4000-8000-000000000000",
        "equity": 10_000.0, "risk": 0.005, "leverage": 3.0,
        "fee": 0.00055, "slippage": 0.0002,
    })()
    report = bundle_cli.run_bundle(args)
    assert len(report["results"]) == 6
    assert set(report["results"]) == {f"{symbol}_{interval}" for symbol, interval in pairs}
    assert len(funding_calls) == 6
    assert {symbol for symbol, _, _ in funding_calls} == {"BTCUSDT", "ETHUSDT", "SOLUSDT"}


def test_bundle_rejects_nonzero_quality_counters(monkeypatch):
    item = make_dataset("BTCUSDT", "15m")
    item["missing"] = 1
    with pytest.raises(ValueError, match="quality counters"):
        bundle_cli.parse_dataset(item)


def test_bundle_rejects_unverified_source(monkeypatch):
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"schema_version": 1, "source": "other", "datasets": []}

    monkeypatch.setattr(bundle_cli.httpx, "get", lambda *args, **kwargs: FakeResponse())
    args = type("Args", (), {"share_url": "https://ai-sistem-treader-share.shkeltinsh-b-r.workers.dev/share/00000000-0000-4000-8000-000000000000"})()
    with pytest.raises(ValueError, match="source"):
        bundle_cli.run_bundle(args)


def test_bundle_rejects_arbitrary_share_host():
    args = type("Args", (), {"share_url": "https://example.invalid/share/test"})()
    with pytest.raises(ValueError, match="Cloudflare market-data"):
        bundle_cli.run_bundle(args)
