"""Capture public Bitunix WebSocket Kline updates for live diagnostics.

The documented WS payload has an update timestamp (ts), but does not document
it as the candle open timestamp. This probe therefore stores raw event time and
OHLC separately and does not falsely join WS updates to REST candle timestamps.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import websockets

CHANNEL_SUFFIX = {
    "1m": "1min",
    "3m": "3min",
    "5m": "5min",
    "15m": "15min",
    "30m": "30min",
    "1h": "60min",
    "2h": "2h",
    "4h": "4h",
    "6h": "6h",
    "8h": "8h",
    "12h": "12h",
    "1d": "1day",
    "3d": "3day",
    "1w": "1week",
    "1M": "1month",
}


def normalize_ws_message(payload: dict, received_at: datetime) -> dict | None:
    data = payload.get("data")
    if not isinstance(data, dict) or not all(key in data for key in ("o", "h", "l", "c", "b", "q")):
        return None
    opening, high, low, close = (Decimal(str(data[key])) for key in ("o", "h", "l", "c"))
    return {
        "received_at_utc": received_at.astimezone(timezone.utc).isoformat(),
        "event_timestamp_ms": int(payload["ts"]) if payload.get("ts") is not None else None,
        "symbol": payload.get("symbol"),
        "channel": payload.get("ch"),
        "open": str(opening),
        "high": str(high),
        "low": str(low),
        "close": str(close),
        "base_volume": str(Decimal(str(data["b"]))),
        "quote_volume": str(Decimal(str(data["q"]))),
        "ohlc_valid": (
            high >= max(opening, close)
            and low <= min(opening, close)
            and high >= low
        ),
    }


async def capture(symbol: str, interval: str, price_type: str, seconds: int, output: Path):
    if interval not in CHANNEL_SUFFIX:
        raise ValueError(f"Unsupported WebSocket interval: {interval}")
    if price_type not in {"LAST_PRICE", "MARK_PRICE"}:
        raise ValueError("price_type must be LAST_PRICE or MARK_PRICE")
    if seconds <= 0:
        raise ValueError("seconds must be positive")
    prefix = "market" if price_type == "LAST_PRICE" else "mark"
    channel = f"{prefix}_kline_{CHANNEL_SUFFIX[interval]}"
    uri = "wss://fapi.bitunix.com/public/"
    output.parent.mkdir(parents=True, exist_ok=True)
    count = invalid = 0
    async with websockets.connect(uri, ping_interval=20, ping_timeout=20) as socket:
        await socket.send(json.dumps({
            "op": "subscribe",
            "args": [{"symbol": symbol.upper(), "ch": channel}],
        }))
        deadline = asyncio.get_running_loop().time() + seconds
        with output.open("w", encoding="utf-8") as file:
            while True:
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    break
                try:
                    raw = await asyncio.wait_for(socket.recv(), timeout=remaining)
                except asyncio.TimeoutError:
                    break
                received = datetime.now(timezone.utc)
                try:
                    payload = json.loads(raw)
                except (TypeError, json.JSONDecodeError):
                    continue
                if not isinstance(payload, dict) or payload.get("ch") != channel:
                    continue
                row = normalize_ws_message(payload, received)
                if row is None:
                    continue
                count += 1
                invalid += not row["ohlc_valid"]
                file.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"Captured {count} WS updates; invalid OHLC updates: {invalid}; file: {output}")
    print("event_timestamp_ms is not documented as candle open time; do not join directly to REST by this field.")


def main():
    parser = argparse.ArgumentParser(description="Capture public Bitunix Kline WebSocket updates.")
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--interval", default="15m")
    parser.add_argument("--price-type", choices=("LAST_PRICE", "MARK_PRICE"), default="LAST_PRICE")
    parser.add_argument("--seconds", type=int, default=30)
    parser.add_argument("--output", type=Path, default=Path("data/quality_audit/ws_probe.jsonl"))
    args = parser.parse_args()
    asyncio.run(capture(args.symbol, args.interval, args.price_type, args.seconds, args.output))


if __name__ == "__main__":
    main()
