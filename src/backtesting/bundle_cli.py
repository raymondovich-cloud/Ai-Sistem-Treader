"""Run the baseline backtest across all six datasets in a shared bundle."""
from __future__ import annotations

import argparse
import csv
import io
import json
from pathlib import Path
from urllib.parse import urlparse

import httpx

from src.backtesting.engine import BacktestConfig, Bar, FundingEvent, result_to_dict, run_backtest


EXPECTED = {
    ("BTCUSDT", "15m"), ("BTCUSDT", "1h"),
    ("ETHUSDT", "15m"), ("ETHUSDT", "1h"),
    ("SOLUSDT", "15m"), ("SOLUSDT", "1h"),
}


BYBIT_BASE_URL = "https://api.bybit.com"


def fetch_historical_funding_events(
    symbol: str,
    start_timestamp_ms: int,
    end_timestamp_ms: int,
) -> tuple[FundingEvent, ...]:
    """Fetch historical funding and matching one-minute mark-price candles.

    Bybit's funding history supplies the settled rate and timestamp. The mark
    price is sampled from the open of the one-minute mark-price candle whose
    start equals the settlement timestamp. This is minute-resolution historical
    data, not a tick-exact settlement snapshot.
    """
    if start_timestamp_ms > end_timestamp_ms:
        raise ValueError("funding range start must not exceed end")

    funding_rows: list[dict] = []
    cursor = start_timestamp_ms
    while cursor <= end_timestamp_ms:
        response = httpx.get(
            f"{BYBIT_BASE_URL}/v5/market/funding/history",
            params={
                "category": "linear",
                "symbol": symbol,
                "startTime": cursor,
                "endTime": end_timestamp_ms,
                "limit": 200,
            },
            timeout=30.0,
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get("retCode") != 0:
            raise RuntimeError(
                f"Bybit funding history error {payload.get('retCode')}: "
                f"{payload.get('retMsg', 'unknown error')}"
            )
        page = payload.get("result", {}).get("list")
        if not isinstance(page, list):
            raise ValueError("Bybit funding history response has no result.list")
        if not page:
            break
        page_rows = sorted(page, key=lambda row: int(row["fundingRateTimestamp"]))
        funding_rows.extend(
            row for row in page_rows
            if start_timestamp_ms <= int(row["fundingRateTimestamp"]) <= end_timestamp_ms
        )
        last_timestamp = int(page_rows[-1]["fundingRateTimestamp"])
        if last_timestamp < cursor:
            raise ValueError("Bybit funding history pagination did not advance")
        if len(page) < 200 or last_timestamp >= end_timestamp_ms:
            break
        cursor = last_timestamp + 1

    unique_rows = {
        int(row["fundingRateTimestamp"]): row for row in funding_rows
    }
    events: list[FundingEvent] = []
    for timestamp_ms, row in sorted(unique_rows.items()):
        mark_response = httpx.get(
            f"{BYBIT_BASE_URL}/v5/market/mark-price-kline",
            params={
                "category": "linear",
                "symbol": symbol,
                "interval": "1",
                "start": timestamp_ms,
                "end": timestamp_ms + 59_999,
                "limit": 2,
            },
            timeout=30.0,
        )
        mark_response.raise_for_status()
        mark_payload = mark_response.json()
        if mark_payload.get("retCode") != 0:
            raise RuntimeError(
                f"Bybit mark-price kline error {mark_payload.get('retCode')}: "
                f"{mark_payload.get('retMsg', 'unknown error')}"
            )
        mark_rows = mark_payload.get("result", {}).get("list")
        if not isinstance(mark_rows, list):
            raise ValueError("Bybit mark-price kline response has no result.list")
        matching = [item for item in mark_rows if int(item[0]) == timestamp_ms]
        if len(matching) != 1:
            raise ValueError(
                f"Missing unique one-minute mark candle for {symbol} funding at {timestamp_ms}"
            )
        events.append(FundingEvent(
            timestamp_ms=timestamp_ms,
            rate=float(row["fundingRate"]),
            mark_price=float(matching[0][1]),
        ))
    return tuple(events)


def parse_dataset(item: dict) -> list[Bar]:
    required = {"timestamp_ms", "symbol", "open", "high", "low", "close", "quality_status"}
    reader = csv.DictReader(io.StringIO(item["csv"]))
    if not reader.fieldnames or not required.issubset(reader.fieldnames):
        raise ValueError(f"{item.get('symbol')} {item.get('interval')}: required CSV columns missing")
    bars = []
    for row in reader:
        if (row.get("quality_status") or "").strip().lower() != "valid":
            raise ValueError(f"{item['symbol']} {item['interval']}: non-valid row in shared CSV")
        bar = Bar(
            timestamp_ms=int(row["timestamp_ms"]),
            symbol=row["symbol"].strip(),
            open=float(row["open"]),
            high=float(row["high"]),
            low=float(row["low"]),
            close=float(row["close"]),
            quality_status="valid",
        )
        bars.append(bar)
    if len(bars) != int(item.get("valid_count", -1)):
        raise ValueError(
            f"{item['symbol']} {item['interval']}: CSV rows {len(bars)} "
            f"do not match valid_count {item.get('valid_count')}"
        )
    if int(item.get("missing", 0)) or int(item.get("duplicates", 0)) or int(item.get("invalid_count", 0)):
        raise ValueError(f"{item['symbol']} {item['interval']}: bundle quality counters are not clean")
    if len(bars) != int(item.get("expected", len(bars))):
        raise ValueError(f"{item['symbol']} {item['interval']}: received rows do not match expected")
    expected_step = {"15m": 900_000, "1h": 3_600_000}.get(item["interval"])
    if expected_step is None:
        raise ValueError(f"unsupported interval: {item['interval']}")
    if any(bar.symbol != item["symbol"] for bar in bars):
        raise ValueError(f"{item['symbol']} {item['interval']}: CSV symbol mismatch")
    if len(bars) > 1 and any(
        right.timestamp_ms - left.timestamp_ms != expected_step
        for left, right in zip(sorted(bars, key=lambda row: row.timestamp_ms), sorted(bars, key=lambda row: row.timestamp_ms)[1:])
    ):
        raise ValueError(f"{item['symbol']} {item['interval']}: timestamp interval mismatch")
    return bars


def run_bundle(args: argparse.Namespace) -> dict:
    """Reject the legacy bundle runner until its market-data contract is complete."""
    raise RuntimeError(
        "Legacy six-dataset backtest is disabled: the bundle contains Last-only "
        "OHLCV and a minute Mark proxy for Funding, not paired Last/Mark OHLC, "
        "explicit Funding events, and complete instrument/risk metadata."
    )


def main() -> None:
    raise SystemExit(
        "Legacy six-dataset workflow is disabled: its Last-only bundle does not "
        "satisfy the paired Last/Mark/Funding/instrument/risk data contract."
    )

if __name__ == "__main__":
    main()
