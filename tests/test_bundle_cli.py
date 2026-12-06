from __future__ import annotations

import pytest

from src.backtesting import bundle_cli
from src.backtesting.engine import FundingEvent


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def test_fetch_historical_funding_events_uses_settlement_and_mark_candle(monkeypatch):
    timestamp = 1_700_000_000_000
    calls = []

    def fake_get(url, *, params, timeout):
        calls.append((url, params, timeout))
        if url.endswith("/v5/market/funding/history"):
            return FakeResponse({
                "retCode": 0,
                "result": {"list": [{
                    "symbol": "BTCUSDT",
                    "fundingRate": "0.0001",
                    "fundingRateTimestamp": str(timestamp),
                }]},
            })
        return FakeResponse({
            "retCode": 0,
            "result": {"list": [[str(timestamp), "42000.5", "42010", "41990", "42001"]]},
        })

    monkeypatch.setattr(bundle_cli.httpx, "get", fake_get)
    events = bundle_cli.fetch_historical_funding_events(
        "BTCUSDT", timestamp - 1, timestamp + 1
    )

    assert events == (FundingEvent(timestamp, 0.0001, 42000.5),)
    assert len(calls) == 2
    assert calls[0][1]["category"] == "linear"
    assert calls[0][1]["symbol"] == "BTCUSDT"
    assert calls[1][1]["interval"] == "1"
    assert calls[1][1]["start"] == timestamp


def test_fetch_historical_funding_events_fails_closed_without_mark_price(monkeypatch):
    timestamp = 1_700_000_000_000

    def fake_get(url, *, params, timeout):
        if url.endswith("/v5/market/funding/history"):
            return FakeResponse({
                "retCode": 0,
                "result": {"list": [{
                    "fundingRate": "0.0001",
                    "fundingRateTimestamp": str(timestamp),
                }]},
            })
        return FakeResponse({"retCode": 0, "result": {"list": []}})

    monkeypatch.setattr(bundle_cli.httpx, "get", fake_get)
    with pytest.raises(ValueError, match="Missing unique one-minute mark candle"):
        bundle_cli.fetch_historical_funding_events(
            "BTCUSDT", timestamp, timestamp
        )


def test_bundle_cli_no_longer_exposes_fixed_eight_hour_funding():
    import inspect

    source = inspect.getsource(bundle_cli)
    assert "funding_rate_per_8h" not in source
    assert "--funding-8h" not in source



def test_legacy_bundle_execution_is_disabled():
    from argparse import Namespace

    with pytest.raises(RuntimeError, match="Legacy six-dataset backtest is disabled"):
        bundle_cli.run_bundle(Namespace(share_url="https://invalid.example/share/test"))


def test_legacy_bundle_cli_entrypoint_is_disabled():
    with pytest.raises(SystemExit, match="Legacy six-dataset workflow is disabled"):
        bundle_cli.main()


def test_legacy_single_dataset_cli_entrypoint_is_disabled():
    from src.backtesting import cli

    with pytest.raises(SystemExit, match="Legacy backtest CLI is disabled"):
        cli.main()
