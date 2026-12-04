"""Exchange-neutral timeframe utilities."""

INTERVAL_MS = {
    "1m": 60_000,
    "5m": 300_000,
    "15m": 900_000,
    "30m": 1_800_000,
    "1h": 3_600_000,
    "2h": 7_200_000,
    "4h": 14_400_000,
    "6h": 21_600_000,
    "8h": 28_800_000,
    "12h": 43_200_000,
    "1d": 86_400_000,
    "3d": 259_200_000,
    "1w": 604_800_000,
}


def interval_milliseconds(interval: str) -> int:
    try:
        return INTERVAL_MS[interval]
    except KeyError as exc:
        raise ValueError(f"Unsupported timeframe: {interval}") from exc


def find_missing_candles(candles, interval: str, start_time_ms: int, end_time_ms: int) -> list[int]:
    """Return missing candle open times in the half-open [start, end) range."""
    step = interval_milliseconds(interval)
    present = {c.open_time_ms for c in candles}
    first = ((start_time_ms + step - 1) // step) * step
    missing = []
    timestamp = first
    while timestamp < end_time_ms:
        if timestamp not in present:
            missing.append(timestamp)
        timestamp += step
    return missing
