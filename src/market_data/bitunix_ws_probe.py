"""Capture public Bitunix WebSocket Kline updates with reconnect/recovery.

The documented WS payload has an event timestamp (ts), but does not document
it as the candle open timestamp. This probe stores raw event time and OHLC
separately and never joins WS updates to REST by that field.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import websockets
from websockets.exceptions import ConnectionClosed, WebSocketException

CHANNEL_SUFFIX = {
    "1m": "1min", "3m": "3min", "5m": "5min", "15m": "15min",
    "30m": "30min", "1h": "60min", "2h": "2h", "4h": "4h",
    "6h": "6h", "8h": "8h", "12h": "12h", "1d": "1day",
    "3d": "3day", "1w": "1week", "1M": "1month",
}
WS_URI = "wss://fapi.bitunix.com/public/"


def normalize_ws_message(payload: dict, received_at: datetime) -> dict | None:
    data = payload.get("data")
    if not isinstance(data, dict) or not all(
        key in data for key in ("o", "h", "l", "c", "b", "q")
    ):
        return None
    opening, high, low, close = (
        Decimal(str(data[key])) for key in ("o", "h", "l", "c")
    )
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


async def _subscribe_and_record(
    socket, symbol: str, channel: str, deadline: float, output_file, totals: dict
) -> None:
    await socket.send(json.dumps({
        "op": "subscribe",
        "args": [{"symbol": symbol.upper(), "ch": channel}],
    }))
    loop = asyncio.get_running_loop()

    while True:
        remaining = deadline - loop.time()
        if remaining <= 0:
            break
        raw = await asyncio.wait_for(socket.recv(), timeout=remaining)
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
        output_file.write(json.dumps(row, ensure_ascii=False) + "\n")
        output_file.flush()
        # Update shared totals immediately: if recv() then disconnects, these
        # already-written rows must remain included in the final counters.
        totals["updates"] += 1
        totals["invalid_ohlc_updates"] += int(not row["ohlc_valid"])


async def capture(
    symbol: str,
    interval: str,
    price_type: str,
    seconds: int,
    output: Path,
    max_reconnects: int = 10,
    reconnect_delay_seconds: float = 1.0,
    max_reconnect_delay_seconds: float = 15.0,
) -> dict:
    if interval not in CHANNEL_SUFFIX:
        raise ValueError(f"Unsupported WebSocket interval: {interval}")
    if price_type not in {"LAST_PRICE", "MARK_PRICE"}:
        raise ValueError("price_type must be LAST_PRICE or MARK_PRICE")
    if seconds <= 0:
        raise ValueError("seconds must be positive")
    if max_reconnects < 0:
        raise ValueError("max_reconnects cannot be negative")

    prefix = "market" if price_type == "LAST_PRICE" else "mark"
    channel = f"{prefix}_kline_{CHANNEL_SUFFIX[interval]}"
    output.parent.mkdir(parents=True, exist_ok=True)
    deadline = asyncio.get_running_loop().time() + seconds
    total_count = total_invalid = reconnects = connection_attempts = 0
    last_error = None

    # Append mode is essential: a reconnect must never truncate earlier evidence.
    with output.open("a", encoding="utf-8") as file:
        while asyncio.get_running_loop().time() < deadline:
            connection_attempts += 1
            try:
                async with websockets.connect(
                    WS_URI, ping_interval=20, ping_timeout=20, close_timeout=5
                ) as socket:
                    await _subscribe_and_record(
                        socket, symbol, channel, deadline, file,
                        {"updates": total_count, "invalid_ohlc_updates": total_invalid},
                    )
                    # A normal deadline exit is the only successful terminal state.
                    if asyncio.get_running_loop().time() >= deadline:
                        break
                    # If recv returns unexpectedly, reconnect rather than silently stop.
                    last_error = "WebSocket stream ended before capture deadline"
            except asyncio.TimeoutError:
                # recv timeout is the capture deadline, not a transport failure.
                break
            except (ConnectionClosed, OSError, WebSocketException) as exc:
                last_error = f"{type(exc).__name__}: {exc}"

            if reconnects >= max_reconnects:
                break
            reconnects += 1
            delay = min(
                reconnect_delay_seconds * (2 ** (reconnects - 1)),
                max_reconnect_delay_seconds,
            )
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                break
            await asyncio.sleep(min(delay, remaining))

    result = {
        "updates": total_count,
        "invalid_ohlc_updates": total_invalid,
        "reconnects": reconnects,
        "connection_attempts": connection_attempts,
        "completed": asyncio.get_running_loop().time() >= deadline,
        "last_connection_error": last_error,
        "output": str(output),
    }
    print(json.dumps(result, ensure_ascii=False))
    print(
        "event_timestamp_ms is not documented as candle open time; "
        "do not join directly to REST by this field."
    )
    return result


def main():
    parser = argparse.ArgumentParser(
        description="Capture public Bitunix Kline WebSocket updates with reconnects."
    )
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--interval", default="15m")
    parser.add_argument(
        "--price-type", choices=("LAST_PRICE", "MARK_PRICE"), default="LAST_PRICE"
    )
    parser.add_argument("--seconds", type=int, default=120)
    parser.add_argument("--max-reconnects", type=int, default=10)
    parser.add_argument("--output", type=Path, default=Path("data/quality_audit/ws_probe.jsonl"))
    args = parser.parse_args()
    result = asyncio.run(capture(
        args.symbol, args.interval, args.price_type, args.seconds, args.output,
        max_reconnects=args.max_reconnects,
    ))
    if not result["completed"]:
        raise SystemExit("WebSocket capture stopped before its requested duration")


if __name__ == "__main__":
    main()
