"""Read-only Bybit V5 public market-data availability auditor.

This tool never authenticates and never places or manages orders.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

BASE_URL = "https://api.bybit.com"
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT")
CANDLE_ENDPOINTS = {
    "last_price_1m": "/v5/market/kline",
    "mark_price_1m": "/v5/market/mark-price-kline",
    "index_price_1m": "/v5/market/index-price-kline",
}
USER_AGENT = "AI-SISTEM-TREADER-DataAuditor/0.1.0"


class AuditError(RuntimeError):
    """Raised when an exchange response cannot be safely interpreted."""


class BybitPublicClient:
    def __init__(self, timeout: float = 20.0, retries: int = 3, pause: float = 0.12,
                 raw_dir: Path | None = None):
        if timeout <= 0 or retries < 0 or pause < 0:
            raise ValueError("timeout must be positive; retries and pause cannot be negative")
        self.timeout = timeout
        self.retries = retries
        self.pause = pause
        self.raw_hashes: list[str] = []
        self.raw_dir = raw_dir
        if self.raw_dir is not None:
            self.raw_dir.mkdir(parents=True, exist_ok=True)

    def get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        url = f"{BASE_URL}{path}?{query}"
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    payload = response.read()
                digest = hashlib.sha256(payload).hexdigest()
                self.raw_hashes.append(digest)
                if self.raw_dir is not None:
                    (self.raw_dir / f"{digest}.json").write_bytes(payload)
                decoded = json.loads(payload)
                if not isinstance(decoded, dict):
                    raise AuditError(f"Non-object JSON response from {path}")
                code = decoded.get("retCode")
                if code != 0:
                    raise AuditError(f"Bybit retCode={code}: {decoded.get('retMsg', 'unknown error')}")
                time.sleep(self.pause)
                return decoded
            except urllib.error.HTTPError as exc:
                last_error = exc
                if exc.code not in (429, 500, 502, 503, 504) or attempt >= self.retries:
                    detail = exc.read(512).decode("utf-8", errors="replace").strip()
                    suffix = f"; response={detail[:300]}" if detail else ""
                    raise AuditError(f"HTTP {exc.code} from {path}{suffix}") from exc
                retry_after = exc.headers.get("Retry-After")
                delay = float(retry_after) if retry_after else min(2 ** attempt, 8)
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt >= self.retries:
                    raise AuditError(f"Request failed for {path}: {exc}") from exc
                delay = min(2 ** attempt, 8)
            if delay > 30:
                delay = 30
            time.sleep(delay)
        raise AuditError(f"Request failed: {last_error}")

    def result(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        payload = self.get(path, params)
        result = payload.get("result")
        if not isinstance(result, dict):
            raise AuditError(f"Missing result object from {path}")
        return result


def decimal_value(value: Any, field: str) -> Decimal:
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        raise AuditError(f"{field} must be a decimal string or integer")
    try:
        number = Decimal(str(value))
    except InvalidOperation as exc:
        raise AuditError(f"{field} is not a valid decimal") from exc
    if not number.is_finite():
        raise AuditError(f"{field} must be finite")
    return number


def validate_candle(row: Any, dataset: str) -> int:
    expected = 7 if dataset == "last_price_1m" else 5
    if not isinstance(row, list) or len(row) < expected:
        raise AuditError(f"{dataset}: malformed candle row")
    try:
        timestamp = int(row[0])
    except (TypeError, ValueError) as exc:
        raise AuditError(f"{dataset}: invalid candle timestamp") from exc
    open_price = decimal_value(row[1], "open")
    high = decimal_value(row[2], "high")
    low = decimal_value(row[3], "low")
    close = decimal_value(row[4], "close")
    if min(open_price, high, low, close) <= 0:
        raise AuditError(f"{dataset}: OHLC prices must be positive")
    if high < max(open_price, close) or low > min(open_price, close) or high < low:
        raise AuditError(f"{dataset}: invalid OHLC relationship")
    if dataset == "last_price_1m":
        volume = decimal_value(row[5], "volume")
        turnover = decimal_value(row[6], "turnover")
        if volume < 0 or turnover < 0:
            raise AuditError(f"{dataset}: volume and turnover cannot be negative")
    return timestamp


def summarize_candles(rows: list[Any], dataset: str, start_ms: int, end_ms: int) -> dict[str, Any]:
    timestamps: list[int] = []
    invalid_rows = 0
    for row in rows:
        try:
            ts = validate_candle(row, dataset)
            if start_ms <= ts <= end_ms:
                timestamps.append(ts)
        except AuditError:
            invalid_rows += 1
    unique = sorted(set(timestamps))
    duplicates = len(timestamps) - len(unique)
    gaps = 0
    if len(unique) > 1:
        gaps = sum(1 for left, right in zip(unique, unique[1:]) if right - left > 60_000)
    return {
        "row_count": len(timestamps),
        "unique_candle_count": len(unique),
        "duplicate_count": duplicates,
        "invalid_row_count": invalid_rows,
        "gap_count": gaps,
        "earliest_utc": iso_ms(unique[0]) if unique else None,
        "latest_utc": iso_ms(unique[-1]) if unique else None,
        "expected_start_utc": iso_ms(start_ms),
        "requested_end_utc": iso_ms(end_ms),
        "expected_candle_count": ((end_ms - start_ms) // 60_000) + 1,
        "complete_for_requested_window": (bool(unique) and unique[0] == start_ms and unique[-1] == end_ms
            and len(unique) == ((end_ms - start_ms) // 60_000) + 1
            and invalid_rows == 0 and duplicates == 0 and gaps == 0),
    }


def iso_ms(value: int | None) -> str | None:
    if value is None:
        return None
    return datetime.fromtimestamp(value / 1000, tz=timezone.utc).isoformat()


def fetch_candles(client: BybitPublicClient, symbol: str, endpoint: str, dataset: str,
                  start_ms: int, end_ms: int) -> dict[str, Any]:
    collected: list[Any] = []
    cursor_end = end_ms
    pages = 0
    while cursor_end >= start_ms:
        result = client.result(endpoint, {
            "category": "linear", "symbol": symbol, "interval": "1",
            "start": start_ms, "end": cursor_end, "limit": 1000,
        })
        page = result.get("list")
        if not isinstance(page, list):
            raise AuditError(f"{dataset}: result.list is missing or malformed")
        if not page:
            break
        collected.extend(page)
        pages += 1
        try:
            oldest = min(int(row[0]) for row in page)
        except (TypeError, ValueError, IndexError) as exc:
            raise AuditError(f"{dataset}: cannot determine pagination cursor") from exc
        if oldest <= start_ms:
            break
        next_end = oldest - 1
        if next_end >= cursor_end:
            raise AuditError(f"{dataset}: pagination cursor did not move backwards")
        cursor_end = next_end
    summary = summarize_candles(collected, dataset, start_ms, end_ms)
    summary["pages_fetched"] = pages
    summary["endpoint"] = endpoint
    return summary


def fetch_all_pages(client: BybitPublicClient, endpoint: str, params: dict[str, Any],
                    list_key: str = "list", max_pages: int = 100) -> tuple[list[Any], int]:
    rows: list[Any] = []
    cursor = None
    pages = 0
    while pages < max_pages:
        request_params = dict(params)
        if cursor:
            request_params["cursor"] = cursor
        result = client.result(endpoint, request_params)
        page = result.get(list_key)
        if not isinstance(page, list):
            raise AuditError(f"{endpoint}: result.{list_key} is missing or malformed")
        rows.extend(page)
        pages += 1
        next_cursor = result.get("nextPageCursor")
        if not next_cursor or not page:
            break
        if next_cursor == cursor:
            raise AuditError(f"{endpoint}: pagination cursor repeated")
        cursor = next_cursor
    else:
        raise AuditError(f"{endpoint}: exceeded safety limit of {max_pages} pages")
    return rows, pages


def audit_symbol(client: BybitPublicClient, symbol: str, start_ms: int, end_ms: int) -> dict[str, Any]:
    report: dict[str, Any] = {"symbol": symbol, "category": "linear", "datasets": {}, "errors": []}

    def run_dataset(name: str, operation):
        try:
            report["datasets"][name] = operation()
        except (AuditError, ValueError, TypeError) as exc:
            report["datasets"][name] = {"status": "ERROR", "error": str(exc)}
            report["errors"].append(f"{name}: {exc}")

    def instrument():
        result = client.result("/v5/market/instruments-info", {"category": "linear", "symbol": symbol})
        items = result.get("list")
        if not isinstance(items, list) or len(items) != 1:
            raise AuditError("Expected exactly one instrument record")
        item = items[0]
        if item.get("symbol") != symbol or item.get("settleCoin") != "USDT":
            raise AuditError("Instrument identity/settlement mismatch")
        lot = item.get("lotSizeFilter") or {}
        price = item.get("priceFilter") or {}
        required = {
            "status": item.get("status"), "baseCoin": item.get("baseCoin"),
            "quoteCoin": item.get("quoteCoin"), "settleCoin": item.get("settleCoin"),
            "launchTime": item.get("launchTime"), "fundingInterval": item.get("fundingInterval"),
            "tickSize": price.get("tickSize"), "qtyStep": lot.get("qtyStep"),
            "minOrderQty": lot.get("minOrderQty"), "maxOrderQty": lot.get("maxOrderQty"),
            "minNotionalValue": lot.get("minNotionalValue"),
        }
        missing = [key for key, value in required.items() if value in (None, "")]
        if missing:
            raise AuditError(f"Instrument metadata missing fields: {', '.join(missing)}")
        return {"status": "OK" if item.get("status") == "Trading" else "NOT_TRADING",
                "fields": required, "launch_time_utc": iso_ms(int(item["launchTime"]))}

    run_dataset("instrument", instrument)

    def risk_limits():
        rows, pages = fetch_all_pages(client, "/v5/market/risk-limit",
                                      {"category": "linear", "symbol": symbol})
        if not rows:
            raise AuditError("No risk-limit tiers returned")
        return {"status": "OK", "tier_count": len(rows), "pages_fetched": pages,
                "tiers": rows}

    run_dataset("risk_limits", risk_limits)

    for name, endpoint in CANDLE_ENDPOINTS.items():
        run_dataset(name, lambda endpoint=endpoint, name=name:
                    fetch_candles(client, symbol, endpoint, name, start_ms, end_ms))

    def funding():
        rows, pages = fetch_all_pages(client, "/v5/market/funding/history", {
            "category": "linear", "symbol": symbol, "startTime": start_ms,
            "endTime": end_ms, "limit": 200,
        })
        times = []
        for row in rows:
            if row.get("symbol") != symbol:
                raise AuditError("Funding record symbol mismatch")
            times.append(int(row["fundingRateTimestamp"]))
            decimal_value(row["fundingRate"], "fundingRate")
        ordered = sorted(set(times))
        return {"status": "OK" if rows else "EMPTY", "row_count": len(rows),
                "duplicate_count": len(times) - len(ordered),
                "earliest_utc": iso_ms(ordered[0]) if ordered else None,
                "latest_utc": iso_ms(ordered[-1]) if ordered else None,
                "pages_fetched": pages, "endpoint": "/v5/market/funding/history"}

    run_dataset("funding_history", funding)

    report["p0_data_ready"] = (
        not report["errors"]
        and report["datasets"].get("instrument", {}).get("status") == "OK"
        and report["datasets"].get("risk_limits", {}).get("status") == "OK"
        and all(report["datasets"].get(name, {}).get("complete_for_requested_window") is True
                for name in CANDLE_ENDPOINTS)
        and report["datasets"].get("funding_history", {}).get("status") == "OK"
    )
    return report


def run_audit(symbols: list[str], days: int, client: BybitPublicClient | None = None) -> dict[str, Any]:
    if days <= 0:
        raise ValueError("days must be greater than zero")
    unknown = sorted(set(symbols) - set(SYMBOLS))
    if unknown or not symbols:
        raise ValueError(f"symbols must be selected from {', '.join(SYMBOLS)}; invalid: {unknown}")
    client = client or BybitPublicClient()
    end = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(minutes=1)
    start = (end - timedelta(days=days) + timedelta(minutes=1)).replace(second=0, microsecond=0)
    start_ms = int(start.timestamp() * 1000)
    end_ms = int(end.timestamp() * 1000)
    try:
        server_payload = client.get("/v5/market/time", {})
        server_time = server_payload.get("time") or (server_payload.get("result") or {}).get("time")
    except AuditError as exc:
        server_time = None
        server_error = str(exc)
    else:
        server_error = None

    if server_error is not None:
        symbol_reports = [{
            "symbol": symbol, "category": "linear", "datasets": {},
            "errors": [f"Global public API connectivity check failed: {server_error}"],
            "p0_data_ready": False,
        } for symbol in symbols]
    else:
        symbol_reports = [audit_symbol(client, symbol, start_ms, end_ms) for symbol in symbols]
    return {
        "report_schema_version": "1.0.0",
        "tool_version": "0.1.0",
        "exchange": "bybit",
        "category": "linear",
        "settlement": "USDT",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "requested_window": {"days": days, "start_utc": start.isoformat(), "end_utc": end.isoformat()},
        "server_time_ms": server_time,
        "server_time_error": server_error,
        "connectivity_status": "REACHABLE" if server_time is not None else "BLOCKED_OR_UNAVAILABLE",
        "symbols": symbol_reports,
        "all_symbols_p0_data_ready": bool(symbol_reports) and all(x["p0_data_ready"] for x in symbol_reports),
        "raw_response_sha256": client.raw_hashes,
        "raw_response_files": ([str(client.raw_dir / f"{digest}.json") for digest in client.raw_hashes]
                               if client.raw_dir is not None else []),
        "safety": {"authenticated": False, "orders_enabled": False, "live_trading": False},
        "limitations": [
            "The requested lookback is not proof of the earliest history available at the exchange.",
            "A 1m candle gap is reported, not interpolated or repaired.",
            "Current instrument and risk-limit responses do not reconstruct historical parameter changes.",
            "REST candles cannot reconstruct exact intrabar price ordering or historical order-book depth.",
            "This auditor does not collect WebSocket streams, public trade archives, or account-specific fee tiers.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit public Bybit USDT-M Linear market-data availability.")
    parser.add_argument("--days", type=int, default=7, help="Lookback window in UTC days (default: 7).")
    parser.add_argument("--symbols", nargs="+", choices=SYMBOLS, default=list(SYMBOLS))
    parser.add_argument("--output", type=Path, default=Path("bybit-data-audit.json"))
    args = parser.parse_args(argv)
    try:
        raw_dir = args.output.parent / f"{args.output.stem}-raw"
        client = BybitPublicClient(raw_dir=raw_dir)
        report = run_audit(args.symbols, args.days, client=client)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except (AuditError, OSError, ValueError) as exc:
        print(f"AUDIT FAILED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({
        "report": str(args.output),
        "all_symbols_p0_data_ready": report["all_symbols_p0_data_ready"],
        "symbols": [{"symbol": item["symbol"], "p0_data_ready": item["p0_data_ready"],
                     "errors": item["errors"]} for item in report["symbols"]],
    }, indent=2))
    if report["connectivity_status"] != "REACHABLE":
        return 2
    return 0 if report["all_symbols_p0_data_ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
