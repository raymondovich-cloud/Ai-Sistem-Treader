from argparse import Namespace

import pytest

from src.market_data import mark_price_cli


def test_mark_price_cli_uses_half_open_range_and_saves_manifest(tmp_path, monkeypatch):
    captured = {}

    def fake_fetch(symbol, interval, start, end, *, require_complete):
        captured.update({
            "symbol": symbol, "interval": interval, "start": start,
            "end": end, "require_complete": require_complete,
        })
        from src.backtesting.bybit_market_data import MarkPriceBar
        from decimal import Decimal
        return (
            MarkPriceBar(0, Decimal("100"), Decimal("101"), Decimal("99"), Decimal("100")),
            MarkPriceBar(900_000, Decimal("100"), Decimal("101"), Decimal("99"), Decimal("100")),
        )

    monkeypatch.setattr(mark_price_cli, "fetch_mark_price_klines", fake_fetch)
    csv_path, manifest_path = mark_price_cli.run(Namespace(
        start=0, end=1_800_000, interval="15m", output_dir=tmp_path,
    ))

    assert captured == {
        "symbol": "BTCUSDT", "interval": "15", "start": 0,
        "end": 900_000, "require_complete": True,
    }
    assert csv_path.exists()
    assert manifest_path.exists()


def test_mark_price_cli_rejects_future_or_open_candle_boundary(tmp_path):
    from datetime import datetime, timezone
    from src.market_data.timeframes import interval_milliseconds

    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    interval_ms = interval_milliseconds("15m")
    future_boundary = ((now_ms // interval_ms) + 2) * interval_ms
    with pytest.raises(ValueError, match="latest closed candle boundary"):
        mark_price_cli.run(Namespace(
            start=future_boundary - interval_ms,
            end=future_boundary,
            interval="15m",
            output_dir=tmp_path,
        ))
