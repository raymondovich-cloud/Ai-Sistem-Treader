"""Download, validate, and persist paired Bybit Last/Mark Price plus funding history.

All exchange access is public/read-only. Candle series remain separate and
funding rates are stored as settlement events, not interpolated into candles.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable

import httpx

from src.backtesting.bybit_market_data import (
    BYBIT_BASE_URL,
    MarkPriceBar,
    _decimal,
    _request,
    fetch_mark_price_klines,
)
from src.market_data.models import Candle
from src.market_data.timeframes import interval_milliseconds

SYMBOL = "BTCUSDT"
CATEGORY = "linear"
API_VERSION = "V5"
BYBIT_INTERVALS = {"15m": "15", "1h": "60"}
KLINE_LIMIT = 1000
FUNDING_LIMIT = 200


@dataclass(frozen=True, slots=True)
class FundingRateEvent:
    symbol: str
    timestamp_ms: int
    funding_rate: Decimal


@dataclass(frozen=True, slots=True)
class PairedSeriesQuality:
    interval: str
    expected_rows: int
    last_rows: int
    mark_rows: int
    missing_last_times_ms: tuple[int, ...]
    missing_mark_times_ms: tuple[int, ...]
    invalid_last_times_ms: tuple[int, ...]
    invalid_mark_times_ms: tuple[int, ...]
    out_of_range_times_ms: tuple[int, ...]
    misaligned_times_ms: tuple[int, ...]
    duplicate_last_times_ms: tuple[int, ...]
    duplicate_mark_times_ms: tuple[int, ...]
    conflicting_last_times_ms: tuple[int, ...]
    conflicting_mark_times_ms: tuple[int, ...]
    mismatched_timestamps_ms: tuple[int, ...]

    @property
    def is_complete_and_valid(self) -> bool:
        return not any((
            self.missing_last_times_ms, self.missing_mark_times_ms,
            self.invalid_last_times_ms, self.invalid_mark_times_ms,
            self.out_of_range_times_ms, self.misaligned_times_ms,
            self.duplicate_last_times_ms, self.duplicate_mark_times_ms,
            self.conflicting_last_times_ms, self.conflicting_mark_times_ms,
            self.mismatched_timestamps_ms,
        ))


@dataclass(frozen=True, slots=True)
class TimeframeConsistencyQuality:
    missing_15m_groups_ms: tuple[int, ...]
    mismatched_last_1h_ms: tuple[int, ...]
    mismatched_mark_1h_ms: tuple[int, ...]

    @property
    def is_complete_and_valid(self) -> bool:
        return not any((
            self.missing_15m_groups_ms,
            self.mismatched_last_1h_ms,
            self.mismatched_mark_1h_ms,
        ))


@dataclass(frozen=True, slots=True)
class FundingQuality:
    total_rows: int
    duplicate_times_ms: tuple[int, ...]
    conflicting_duplicate_times_ms: tuple[int, ...]
    out_of_range_times_ms: tuple[int, ...]
    invalid_times_ms: tuple[int, ...]
    missing_expected_events: int
    irregular_intervals: tuple[tuple[int, int], ...]

    @property
    def is_complete_and_valid(self) -> bool:
        return not any((
            self.duplicate_times_ms, self.conflicting_duplicate_times_ms,
            self.out_of_range_times_ms, self.invalid_times_ms,
            self.missing_expected_events, self.irregular_intervals,
        ))


def _response_result(response: httpx.Response, endpoint: str) -> dict[str, Any]:
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("retCode") != 0:
        code = payload.get("retCode") if isinstance(payload, dict) else "invalid"
        message = payload.get("retMsg") if isinstance(payload, dict) else "invalid JSON"
        raise RuntimeError(f"Bybit {endpoint} failed ({code}): {message}")
    result = payload.get("result")
    if not isinstance(result, dict):
        raise ValueError(f"Bybit {endpoint} response has no result object")
    return result


def fetch_last_price_klines(
    client: httpx.Client,
    interval: str,
    start_time_ms: int,
    end_time_ms_exclusive: int,
) -> tuple[Candle, ...]:
    """Fetch complete Last Price OHLCV candles in the half-open UTC range."""
    step = interval_milliseconds(interval)
    if interval not in BYBIT_INTERVALS:
        raise ValueError("supported intervals are 15m and 1h")
    if start_time_ms < 0 or end_time_ms_exclusive <= start_time_ms:
        raise ValueError("invalid Last Price range")
    if start_time_ms % step or end_time_ms_exclusive % step:
        raise ValueError("Last Price range must be candle-aligned")

    rows: dict[int, Candle] = {}
    cursor_end = end_time_ms_exclusive - 1
    seen_boundaries: set[int] = set()
    while cursor_end >= start_time_ms:
        if cursor_end in seen_boundaries:
            raise ValueError("Bybit Last Price pagination boundary repeated")
        seen_boundaries.add(cursor_end)
        response = client.get("/v5/market/kline", params={
            "category": CATEGORY, "symbol": SYMBOL,
            "interval": BYBIT_INTERVALS[interval],
            "start": start_time_ms, "end": cursor_end, "limit": KLINE_LIMIT,
        })
        result = _response_result(response, "/v5/market/kline")
        if result.get("symbol") not in (None, SYMBOL):
            raise ValueError("Bybit Last Price response symbol mismatch")
        if result.get("category") not in (None, CATEGORY):
            raise ValueError("Bybit Last Price response category mismatch")
        page = result.get("list")
        if not isinstance(page, list):
            raise ValueError("Bybit Last Price response result.list must be a list")
        if not page:
            break

        page_times: list[int] = []
        for row in page:
            if not isinstance(row, list) or len(row) < 7:
                raise ValueError("malformed Bybit Last Price kline row")
            try:
                timestamp = int(row[0])
            except (TypeError, ValueError) as exc:
                raise ValueError("invalid Bybit Last Price timestamp") from exc
            if timestamp < start_time_ms or timestamp >= end_time_ms_exclusive:
                raise ValueError("Bybit returned Last Price candle outside requested range")
            if timestamp % step:
                raise ValueError(f"misaligned Last Price candle at {timestamp}")
            values = tuple(_decimal(row[index], f"last candle[{index}]") for index in range(1, 7))
            open_price, high, low, close, base_volume, quote_volume = values
            if min(open_price, high, low, close) <= 0 or min(base_volume, quote_volume) < 0:
                raise ValueError("Bybit Last Price candle has invalid price or volume")
            if high < max(open_price, close, low) or low > min(open_price, close):
                raise ValueError("invalid Bybit Last Price OHLC")
            candle = Candle(
                symbol=SYMBOL, interval=interval, open_time_ms=timestamp,
                open=open_price, high=high, low=low, close=close,
                base_volume=base_volume, quote_volume=quote_volume,
            )
            previous = rows.get(timestamp)
            if previous is not None:
                if previous != candle:
                    raise ValueError(f"conflicting duplicate Last Price candle at {timestamp}")
                raise ValueError(f"duplicate Last Price candle at {timestamp}")
            rows[timestamp] = candle
            page_times.append(timestamp)

        if len(page) < KLINE_LIMIT:
            break
        oldest = min(page_times)
        next_end = oldest - 1
        if next_end >= cursor_end:
            raise ValueError("Bybit Last Price pagination did not move backwards")
        cursor_end = next_end

    ordered = tuple(rows[key] for key in sorted(rows))
    expected = tuple(range(start_time_ms, end_time_ms_exclusive, step))
    if tuple(item.open_time_ms for item in ordered) != expected:
        actual = {item.open_time_ms for item in ordered}
        missing = len(set(expected) - actual)
        raise ValueError(f"incomplete Bybit Last Price history: {missing} missing candles")
    return ordered


def _fetch_funding_window(
    client: httpx.Client, start_time_ms: int, end_time_ms_exclusive: int
) -> list[FundingRateEvent]:
    """Fetch one funding time window; recursively split a full 200-row response."""
    response = client.get("/v5/market/funding/history", params={
        "category": CATEGORY, "symbol": SYMBOL,
        "startTime": start_time_ms, "endTime": end_time_ms_exclusive - 1,
        "limit": FUNDING_LIMIT,
    })
    result = _response_result(response, "/v5/market/funding/history")
    if result.get("category") not in (None, CATEGORY):
        raise ValueError("Bybit funding response category mismatch")
    raw_rows = result.get("list")
    if not isinstance(raw_rows, list):
        raise ValueError("Bybit funding response result.list must be a list")
    if len(raw_rows) >= FUNDING_LIMIT:
        midpoint = (start_time_ms + end_time_ms_exclusive) // 2
        if midpoint <= start_time_ms or midpoint >= end_time_ms_exclusive:
            raise ValueError("funding history remains capped in the smallest time window")
        return (
            _fetch_funding_window(client, start_time_ms, midpoint)
            + _fetch_funding_window(client, midpoint, end_time_ms_exclusive)
        )

    events: list[FundingRateEvent] = []
    for row in raw_rows:
        if not isinstance(row, dict) or row.get("symbol") != SYMBOL:
            raise ValueError("Bybit funding response contains an invalid symbol row")
        try:
            timestamp = int(row["fundingRateTimestamp"])
            rate = _decimal(row["fundingRate"], "fundingRate")
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"malformed Bybit funding row: {row!r}") from exc
        if timestamp < start_time_ms or timestamp >= end_time_ms_exclusive:
            raise ValueError("Bybit returned a funding event outside the requested half-open range")
        if timestamp < 0:
            raise ValueError("negative Bybit funding timestamp")
        events.append(FundingRateEvent(SYMBOL, timestamp, rate))
    return events


def fetch_funding_history(
    client: httpx.Client, start_time_ms: int, end_time_ms_exclusive: int
) -> tuple[FundingRateEvent, ...]:
    """Fetch all public funding-rate events in [start, end), independent of candle interval."""
    if start_time_ms < 0 or end_time_ms_exclusive <= start_time_ms:
        raise ValueError("invalid funding history range")
    events = _fetch_funding_window(client, start_time_ms, end_time_ms_exclusive)
    by_time: dict[int, FundingRateEvent] = {}
    for event in events:
        previous = by_time.get(event.timestamp_ms)
        if previous is not None:
            if previous != event:
                raise ValueError(f"conflicting duplicate funding event at {event.timestamp_ms}")
            raise ValueError(f"duplicate funding event at {event.timestamp_ms}")
        by_time[event.timestamp_ms] = event
    return tuple(by_time[key] for key in sorted(by_time))


def _duplicates(rows: Iterable[Any], key_fn, value_fn):
    seen: dict[int, Any] = {}
    duplicates: set[int] = set()
    conflicts: set[int] = set()
    for row in rows:
        key = key_fn(row)
        value = value_fn(row)
        if key in seen:
            duplicates.add(key)
            if seen[key] != value:
                conflicts.add(key)
        else:
            seen[key] = value
    return seen, tuple(sorted(duplicates)), tuple(sorted(conflicts))


def audit_paired_series(
    last_bars: Iterable[Candle],
    mark_bars: Iterable[MarkPriceBar],
    interval: str,
    start_time_ms: int,
    end_time_ms_exclusive: int,
) -> PairedSeriesQuality:
    step = interval_milliseconds(interval)
    if start_time_ms < 0 or end_time_ms_exclusive <= start_time_ms:
        raise ValueError("invalid paired-series range")
    if start_time_ms % step or end_time_ms_exclusive % step:
        raise ValueError("paired-series range must be candle-aligned")
    last_rows = list(last_bars)
    mark_rows = list(mark_bars)
    last_seen, last_dupes, last_conflicts = _duplicates(
        last_rows, lambda row: row.open_time_ms, lambda row: row
    )
    mark_seen, mark_dupes, mark_conflicts = _duplicates(
        mark_rows, lambda row: row.timestamp_ms, lambda row: row
    )
    expected = set(range(start_time_ms, end_time_ms_exclusive, step))
    last_times, mark_times = set(last_seen), set(mark_seen)
    invalid_last = tuple(sorted(
        row.open_time_ms for row in last_rows if row.symbol != SYMBOL
        or row.interval != interval or not row.ohlc_valid
        or min(row.open, row.high, row.low, row.close) <= 0
        or min(row.base_volume, row.quote_volume) < 0
    ))
    invalid_mark = tuple(sorted(
        row.timestamp_ms for row in mark_rows if min(row.open, row.high, row.low, row.close) <= 0
        or row.high < max(row.open, row.close, row.low)
        or row.low > min(row.open, row.close)
    ))
    all_times = last_times | mark_times
    out_of_range = tuple(sorted(t for t in all_times if t < start_time_ms or t >= end_time_ms_exclusive))
    misaligned = tuple(sorted(t for t in all_times if t % step))
    return PairedSeriesQuality(
        interval=interval, expected_rows=len(expected),
        last_rows=len(last_rows), mark_rows=len(mark_rows),
        missing_last_times_ms=tuple(sorted(expected - last_times)),
        missing_mark_times_ms=tuple(sorted(expected - mark_times)),
        invalid_last_times_ms=invalid_last, invalid_mark_times_ms=invalid_mark,
        out_of_range_times_ms=out_of_range, misaligned_times_ms=misaligned,
        duplicate_last_times_ms=last_dupes, duplicate_mark_times_ms=mark_dupes,
        conflicting_last_times_ms=last_conflicts,
        conflicting_mark_times_ms=mark_conflicts,
        mismatched_timestamps_ms=tuple(sorted(last_times ^ mark_times)),
    )


def audit_funding_history(
    events: Iterable[FundingRateEvent],
    start_time_ms: int,
    end_time_ms_exclusive: int,
    funding_interval_minutes: int,
) -> FundingQuality:
    if funding_interval_minutes <= 0:
        raise ValueError("funding interval must be positive")
    rows = list(events)
    seen, duplicates, conflicts = _duplicates(
        rows, lambda row: row.timestamp_ms, lambda row: row
    )
    out_of_range = tuple(sorted(
        row.timestamp_ms for row in rows
        if row.timestamp_ms < start_time_ms or row.timestamp_ms >= end_time_ms_exclusive
    ))
    invalid = tuple(sorted(
        row.timestamp_ms for row in rows
        if row.symbol != SYMBOL or not row.funding_rate.is_finite()
        or row.timestamp_ms < 0
    ))
    ordered_times = sorted(seen)
    interval_ms = funding_interval_minutes * 60_000
    # Bybit's public endpoint does not expose historical funding-interval
    # metadata. Use the current instrument interval only as a conservative
    # schedule check, anchored to UTC epoch boundaries; any schedule mismatch
    # remains a visible quality failure rather than being silently repaired.
    first_expected = ((start_time_ms + interval_ms - 1) // interval_ms) * interval_ms
    expected_times = set(range(first_expected, end_time_ms_exclusive, interval_ms))
    actual_times = set(ordered_times)
    missing = len(expected_times - actual_times)
    irregular: list[tuple[int, int]] = []
    for previous, current in zip(ordered_times, ordered_times[1:]):
        delta = current - previous
        if delta != interval_ms:
            irregular.append((previous, current))
    if any(timestamp % interval_ms for timestamp in ordered_times):
        irregular.append((start_time_ms, end_time_ms_exclusive))
    return FundingQuality(
        total_rows=len(rows), duplicate_times_ms=duplicates,
        conflicting_duplicate_times_ms=conflicts,
        out_of_range_times_ms=out_of_range, invalid_times_ms=invalid,
        missing_expected_events=missing, irregular_intervals=tuple(irregular),
    )


def audit_timeframe_consistency(
    last_15m: Iterable[Candle],
    last_1h: Iterable[Candle],
    mark_15m: Iterable[MarkPriceBar],
    mark_1h: Iterable[MarkPriceBar],
) -> TimeframeConsistencyQuality:
    """Require each 1h bar to equal aggregation of its four 15m source bars."""
    last_15m_by_time = {row.open_time_ms: row for row in last_15m}
    last_1h_rows = list(last_1h)
    mark_15m_by_time = {row.timestamp_ms: row for row in mark_15m}
    mark_1h_rows = list(mark_1h)
    missing_groups: set[int] = set()
    last_mismatches: set[int] = set()
    mark_mismatches: set[int] = set()
    step = interval_milliseconds("15m")

    for hour in last_1h_rows:
        children = [last_15m_by_time.get(hour.open_time_ms + index * step) for index in range(4)]
        if any(row is None for row in children):
            missing_groups.add(hour.open_time_ms)
            continue
        first, second, third, fourth = children
        expected = (
            first.open, max(row.high for row in children),
            min(row.low for row in children), fourth.close,
            sum((row.base_volume for row in children), Decimal("0")),
            sum((row.quote_volume for row in children), Decimal("0")),
        )
        actual = (
            hour.open, hour.high, hour.low, hour.close,
            hour.base_volume, hour.quote_volume,
        )
        if actual != expected:
            last_mismatches.add(hour.open_time_ms)

    for hour in mark_1h_rows:
        children = [mark_15m_by_time.get(hour.timestamp_ms + index * step) for index in range(4)]
        if any(row is None for row in children):
            missing_groups.add(hour.timestamp_ms)
            continue
        first, second, third, fourth = children
        expected = (
            first.open, max(row.high for row in children),
            min(row.low for row in children), fourth.close,
        )
        actual = (hour.open, hour.high, hour.low, hour.close)
        if actual != expected:
            mark_mismatches.add(hour.timestamp_ms)

    return TimeframeConsistencyQuality(
        missing_15m_groups_ms=tuple(sorted(missing_groups)),
        mismatched_last_1h_ms=tuple(sorted(last_mismatches)),
        mismatched_mark_1h_ms=tuple(sorted(mark_mismatches)),
    )


def _write_csv(path: Path, columns: tuple[str, ...], rows: Iterable[dict[str, str]]) -> str:
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    digest = hashlib.sha256(tmp.read_bytes()).hexdigest()
    tmp.replace(path)
    return digest


def write_history_bundle(
    last_by_interval: dict[str, tuple[Candle, ...]],
    mark_by_interval: dict[str, tuple[MarkPriceBar, ...]],
    funding_events: tuple[FundingRateEvent, ...],
    output_dir: str | Path,
    *,
    start_time_ms: int,
    end_time_ms_exclusive: int,
    funding_interval_minutes: int,
    retrieved_at: datetime | None = None,
    code_version: str | None = None,
) -> tuple[Path, dict[str, Any]]:
    if set(last_by_interval) != set(BYBIT_INTERVALS) or set(mark_by_interval) != set(BYBIT_INTERVALS):
        raise ValueError("bundle must contain both 15m and 1h Last/Mark Price series")
    quality = {
        interval: audit_paired_series(
            last_by_interval[interval], mark_by_interval[interval],
            interval, start_time_ms, end_time_ms_exclusive,
        )
        for interval in BYBIT_INTERVALS
    }
    timeframe_quality = audit_timeframe_consistency(
        last_by_interval["15m"], last_by_interval["1h"],
        mark_by_interval["15m"], mark_by_interval["1h"],
    )
    funding_quality = audit_funding_history(
        funding_events, start_time_ms, end_time_ms_exclusive, funding_interval_minutes,
    )
    if not all(report.is_complete_and_valid for report in quality.values()):
        raise ValueError("refusing to persist incomplete or invalid paired candle history")
    if not timeframe_quality.is_complete_and_valid:
        raise ValueError("refusing to persist inconsistent 15m/1h OHLCV aggregation")
    if not funding_quality.is_complete_and_valid:
        raise ValueError("refusing to persist incomplete or invalid funding history")

    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    hashes: dict[str, str] = {}
    for interval in BYBIT_INTERVALS:
        last_path = root / f"BTCUSDT_{interval}_last_price.csv"
        mark_path = root / f"BTCUSDT_{interval}_mark_price.csv"
        hashes[last_path.name] = _write_csv(last_path, (
            "timestamp_ms", "symbol", "category", "price_type", "interval",
            "open", "high", "low", "close", "base_volume", "quote_volume",
        ), ({
            "timestamp_ms": str(row.open_time_ms), "symbol": SYMBOL,
            "category": CATEGORY, "price_type": "LAST_PRICE", "interval": interval,
            "open": str(row.open), "high": str(row.high), "low": str(row.low),
            "close": str(row.close), "base_volume": str(row.base_volume),
            "quote_volume": str(row.quote_volume),
        } for row in sorted(last_by_interval[interval], key=lambda item: item.open_time_ms)))
        hashes[mark_path.name] = _write_csv(mark_path, (
            "timestamp_ms", "symbol", "category", "price_type", "interval",
            "open", "high", "low", "close",
        ), ({
            "timestamp_ms": str(row.timestamp_ms), "symbol": SYMBOL,
            "category": CATEGORY, "price_type": "MARK_PRICE", "interval": interval,
            "open": str(row.open), "high": str(row.high), "low": str(row.low),
            "close": str(row.close),
        } for row in sorted(mark_by_interval[interval], key=lambda item: item.timestamp_ms)))
    funding_path = root / "BTCUSDT_funding_rate.csv"
    hashes[funding_path.name] = _write_csv(funding_path, (
        "funding_timestamp_ms", "symbol", "category", "funding_rate",
    ), ({
        "funding_timestamp_ms": str(row.timestamp_ms), "symbol": row.symbol,
        "category": CATEGORY, "funding_rate": str(row.funding_rate),
    } for row in sorted(funding_events, key=lambda item: item.timestamp_ms)))

    retrieved = retrieved_at or datetime.now(timezone.utc)
    if retrieved.tzinfo is None:
        raise ValueError("retrieved_at must be timezone-aware")
    manifest = {
        "schema_version": 1, "exchange": "bybit", "api_version": API_VERSION,
        "category": CATEGORY, "symbol": SYMBOL,
        "range_semantics": "[start_inclusive, end_exclusive)",
        "requested_start_time_ms": start_time_ms,
        "requested_end_time_ms_exclusive": end_time_ms_exclusive,
        "retrieved_at_utc": retrieved.astimezone(timezone.utc).isoformat(),
        "code_version": code_version, "price_series": {
            interval: {
                "last_price_endpoint": "/v5/market/kline",
                "mark_price_endpoint": "/v5/market/mark-price-kline",
                "expected_candles": report.expected_rows,
                "last_price_rows": report.last_rows,
                "mark_price_rows": report.mark_rows,
                "quality": asdict(report),
            } for interval, report in quality.items()
        },
        "timeframe_consistency": asdict(timeframe_quality),
        "funding": {
            "endpoint": "/v5/market/funding/history",
            "rows": funding_quality.total_rows,
            "current_instrument_funding_interval_minutes": funding_interval_minutes,
            "historical_interval_assumption": (
                "Current instrument interval is used only as a gap diagnostic; "
                "historical interval changes are not represented by this snapshot."
            ),
            "quality": asdict(funding_quality),
        },
        "sha256": hashes,
        "source_verification": (
            "Downloaded from public Bybit V5 endpoints; hashes verify persisted bytes, "
            "not cryptographic authenticity of the original exchange response."
        ),
    }
    manifest_path = root / "BTCUSDT_history_bundle.manifest.json"
    tmp = manifest_path.with_name(manifest_path.name + ".tmp")
    tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(manifest_path)
    return manifest_path, manifest


def parse_utc_ms(value: str) -> int:
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid ISO-8601 timestamp: {value}") from exc
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError("timestamp must include a timezone")
    utc_value = parsed.astimezone(timezone.utc)
    if utc_value.microsecond % 1000:
        raise argparse.ArgumentTypeError("timestamp precision must not exceed milliseconds")
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    elapsed = utc_value - epoch
    return (
        elapsed.days * 86_400_000
        + elapsed.seconds * 1000
        + elapsed.microseconds // 1000
    )


def _current_code_version() -> str | None:
    configured = os.environ.get("GITHUB_SHA")
    if configured:
        return configured
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True, timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    revision = result.stdout.strip()
    return revision or None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download paired Bybit BTCUSDT Last/Mark Price and funding history."
    )
    parser.add_argument("--start", required=True, type=parse_utc_ms,
                        help="Inclusive UTC start, e.g. 2026-09-06T14:00:00Z")
    parser.add_argument("--end", required=True, type=parse_utc_ms,
                        help="Exclusive UTC end, e.g. 2026-12-05T14:00:00Z")
    parser.add_argument("--output-dir", type=Path, default=Path("data/bybit_history"))
    return parser


def run(args: argparse.Namespace) -> tuple[Path, dict[str, Any]]:
    if args.end <= args.start:
        raise ValueError("--end must be later than --start")
    latest_closed_15m = (
        int(datetime.now(timezone.utc).timestamp() * 1000) // interval_milliseconds("15m")
    ) * interval_milliseconds("15m")
    if args.end > latest_closed_15m:
        raise ValueError("end must not be later than the latest closed 15m boundary")
    for interval in BYBIT_INTERVALS:
        step = interval_milliseconds(interval)
        if args.start % step or args.end % step:
            raise ValueError(f"range must align to {interval} boundaries")

    with httpx.Client(base_url=BYBIT_BASE_URL, timeout=httpx.Timeout(30.0)) as client:
        last = {
            interval: fetch_last_price_klines(client, interval, args.start, args.end)
            for interval in BYBIT_INTERVALS
        }
        mark = {
            interval: fetch_mark_price_klines(
                SYMBOL, BYBIT_INTERVALS[interval], args.start,
                args.end - interval_milliseconds(interval), client=client,
                require_complete=True,
            )
            for interval in BYBIT_INTERVALS
        }
        funding = fetch_funding_history(client, args.start, args.end)
        instrument = _request(client, "/v5/market/instruments-info", {
            "category": CATEGORY, "symbol": SYMBOL,
        })
        if instrument.get("category") != CATEGORY:
            raise ValueError("instrument metadata category mismatch")
        items = instrument.get("list")
        if (
            not isinstance(items, list) or len(items) != 1
            or not isinstance(items[0], dict) or items[0].get("symbol") != SYMBOL
        ):
            raise ValueError("could not retrieve exactly one BTCUSDT instrument")
        funding_interval = int(items[0]["fundingInterval"])
        if funding_interval <= 0:
            raise ValueError("instrument funding interval must be positive")
        manifest_path, manifest = write_history_bundle(
            last, mark, funding, args.output_dir,
            start_time_ms=args.start, end_time_ms_exclusive=args.end,
            funding_interval_minutes=funding_interval,
            code_version=_current_code_version(),
        )
    for interval in BYBIT_INTERVALS:
        report = manifest["price_series"][interval]
        print(f"{interval}: Last={report['last_price_rows']}, Mark={report['mark_price_rows']}")
    print(f"Funding events: {manifest['funding']['rows']}")
    print(f"Manifest -> {manifest_path}")
    return manifest_path, manifest


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        run(args)
    except (ValueError, RuntimeError, httpx.HTTPError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
