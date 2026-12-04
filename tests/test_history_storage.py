import csv
from decimal import Decimal

from src.exchange.bitunix_public_client import Candle
from src.market_data.history_storage import CSV_COLUMNS, write_candles_csv, write_quality_split


def make_candle(timestamp, high="11", low="9", base_volume="1"):
    return Candle(
        symbol="BTCUSDT", interval="15m", open_time_ms=timestamp,
        open=Decimal("10"), high=Decimal(high), low=Decimal(low),
        close=Decimal("10"), base_volume=Decimal(base_volume),
        quote_volume=Decimal("10"),
    )


def test_write_candles_csv_has_explicit_columns_and_utc_timestamp(tmp_path):
    candle = make_candle(0, high="11", low="9")
    path = write_candles_csv([candle], tmp_path / "BTCUSDT_15m.csv")
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        rows = list(reader)
    assert tuple(reader.fieldnames) == CSV_COLUMNS
    assert rows[0]["timestamp"] == "1970-01-01T00:00:00.000Z"
    assert rows[0]["timestamp_ms"] == "0"
    assert rows[0]["close"] == "10"
    assert rows[0]["ohlc_valid"] == "true"


def test_quality_split_quarantines_invalid_ohlc_and_preserves_valid_rows(tmp_path):
    valid = make_candle(0)
    invalid = make_candle(900_000, high="9.5")
    clean, quarantine = write_quality_split(
        [invalid, valid], tmp_path / "BTCUSDT_15m.csv"
    )
    assert quarantine is not None
    clean_text = clean.read_text(encoding="utf-8")
    rejected_text = quarantine.read_text(encoding="utf-8")
    assert "1970-01-01T00:15:00.000Z" not in clean_text
    assert "1970-01-01T00:15:00.000Z" in rejected_text


def test_quality_split_quarantines_misaligned_and_negative_volume_rows(tmp_path):
    valid = make_candle(0)
    misaligned = make_candle(1)
    negative_volume = make_candle(900_000, base_volume="-1")
    clean, quarantine = write_quality_split(
        [valid, misaligned, negative_volume], tmp_path / "BTCUSDT_15m.csv"
    )
    assert quarantine is not None
    clean_rows = list(csv.DictReader(clean.open(encoding="utf-8")))
    quarantine_rows = list(csv.DictReader(quarantine.open(encoding="utf-8")))
    assert [row["timestamp_ms"] for row in clean_rows] == ["0"]
    assert {row["timestamp_ms"] for row in quarantine_rows} == {"1", "900000"}


def test_quality_split_removes_stale_quarantine_when_all_rows_are_valid(tmp_path):
    from src.market_data.history_storage import write_quality_split

    output = tmp_path / "BTCUSDT_15m.csv"
    stale_quarantine = tmp_path / "BTCUSDT_15m_quarantine.csv"
    stale_quarantine.write_text("old rejected data", encoding="utf-8")

    clean, quarantine = write_quality_split([make_candle(0)], output)

    assert clean.exists()
    assert quarantine is None
    assert not stale_quarantine.exists()
