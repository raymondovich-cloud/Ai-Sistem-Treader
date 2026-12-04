import csv
from decimal import Decimal

from src.exchange.bitunix_public_client import Candle
from src.market_data.history_storage import CSV_COLUMNS, write_candles_csv


def test_write_candles_csv_has_explicit_columns_and_utc_timestamp(tmp_path):
    candle = Candle(
        symbol="BTCUSDT",
        interval="15m",
        open_time_ms=0,
        open=Decimal("100"),
        high=Decimal("110"),
        low=Decimal("90"),
        close=Decimal("105"),
        base_volume=Decimal("2"),
        quote_volume=Decimal("205"),
    )
    path = write_candles_csv([candle], tmp_path / "BTCUSDT_15m.csv")

    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        rows = list(reader)

    assert tuple(reader.fieldnames) == CSV_COLUMNS
    assert rows[0]["timestamp"] == "1970-01-01T00:00:00.000Z"
    assert rows[0]["timestamp_ms"] == "0"
    assert rows[0]["close"] == "105"
    assert rows[0]["ohlc_valid"] == "true"
