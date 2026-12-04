import asyncio
import json
from datetime import datetime, timezone

import pytest

from src.market_data import bitunix_ws_probe as probe


def _payload():
    return json.dumps({
        "ch": "market_kline_15min",
        "symbol": "BTCUSDT",
        "ts": 123456789,
        "data": {"o": "100", "h": "102", "l": "99", "c": "101", "b": "1", "q": "100"},
    })


def test_normalize_ws_message_keeps_event_timestamp_separate():
    row = probe.normalize_ws_message(
        json.loads(_payload()), datetime.now(timezone.utc)
    )
    assert row["event_timestamp_ms"] == 123456789
    assert row["ohlc_valid"] is True
    assert "open_time_ms" not in row


@pytest.mark.asyncio
async def test_capture_reconnects_and_appends_after_connection_drop(tmp_path, monkeypatch):
    class FakeSocket:
        def __init__(self, fail=False):
            self.fail = fail
            self.sent_before_fail = False

        async def send(self, message):
            assert json.loads(message)["op"] == "subscribe"

        async def recv(self):
            if self.fail and not self.sent_before_fail:
                self.sent_before_fail = True
                return _payload()
            if self.fail:
                raise OSError("simulated connection drop")
            await asyncio.sleep(0.01)
            return _payload()

    class FakeContext:
        def __init__(self, socket):
            self.socket = socket

        async def __aenter__(self):
            return self.socket

        async def __aexit__(self, *_):
            return None

    sockets = [FakeSocket(fail=True), FakeSocket()]
    calls = []

    def fake_connect(*args, **kwargs):
        calls.append((args, kwargs))
        return FakeContext(sockets.pop(0))

    async def short_sleep(_):
        return None

    monkeypatch.setattr(probe.websockets, "connect", fake_connect)
    monkeypatch.setattr(probe.asyncio, "sleep", short_sleep)

    output = tmp_path / "capture.jsonl"
    output.write_text('{"prior":"record"}\n', encoding="utf-8")
    result = await probe.capture(
        "BTCUSDT", "15m", "LAST_PRICE", 0.08, output,
        max_reconnects=2, reconnect_delay_seconds=0,
    )

    lines = output.read_text(encoding="utf-8").splitlines()
    assert result["reconnects"] == 1
    assert result["connection_attempts"] == 2
    # A row written before a transport failure must still be counted.
    assert result["updates"] >= 1
    assert len(lines) >= 2
    assert json.loads(lines[0]) == {"prior": "record"}
    assert json.loads(lines[1])["symbol"] == "BTCUSDT"
