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


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def test_write_candles_csv_has_explicit_columns_and_utc_timestamp(tmp_path):
    candle = make_candle(0)
    path = write_candles_csv([candle], tmp_path / "BTCUSDT_15m.csv")
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        rows = list(reader)
    assert tuple(reader.fieldnames) == CSV_COLUMNS
    assert rows[0]["timestamp"] == "1970-01-01T00:00:00.000Z"
    assert rows[0]["timestamp_ms"] == "0"
    assert rows[0]["close"] == "10"
    assert rows[0]["ohlc_valid"] == "true"
    assert rows[0]["quality_status"] == "unverified"


def test_quality_split_keeps_unverified_out_of_backtest_csv_and_quarantines_invalid(tmp_path):
    unverified = make_candle(0)
    invalid = make_candle(900_000, high="9.5")
    clean, quarantine, pending = write_quality_split(
        [invalid, unverified], tmp_path / "BTCUSDT_15m.csv"
    )
    assert quarantine is not None
    assert pending is not None
    assert len(read_rows(clean)) == 0
    assert read_rows(quarantine)[0]["quality_status"] == "invalid"
    assert read_rows(pending)[0]["quality_status"] == "unverified"


def test_quality_split_allows_only_explicitly_verified_timestamps(tmp_path):
    verified = make_candle(0)
    unverified = make_candle(900_000)
    clean, quarantine, pending = write_quality_split(
        [verified, unverified],
        tmp_path / "BTCUSDT_15m.csv",
        verified_timestamps={0},
    )
    assert quarantine is None
    assert pending is not None
    clean_rows = read_rows(clean)
    assert [row["timestamp_ms"] for row in clean_rows] == ["0"]
    assert clean_rows[0]["quality_status"] == "valid"


def test_quality_split_quarantines_misaligned_and_negative_volume_rows(tmp_path):
    misaligned = make_candle(1)
    negative_volume = make_candle(900_000, base_volume="-1")
    clean, quarantine, pending = write_quality_split(
        [misaligned, negative_volume], tmp_path / "BTCUSDT_15m.csv"
    )
    assert quarantine is not None
    assert pending is None
    assert len(read_rows(clean)) == 0
    assert {row["timestamp_ms"] for row in read_rows(quarantine)} == {"1", "900000"}


def test_quality_split_removes_stale_sidecars_when_no_rows_of_that_class_remain(tmp_path):
    output = tmp_path / "BTCUSDT_15m.csv"
    stale_quarantine = tmp_path / "BTCUSDT_15m_quarantine.csv"
    stale_unverified = tmp_path / "BTCUSDT_15m_unverified.csv"
    stale_quarantine.write_text("old rejected data", encoding="utf-8")
    stale_unverified.write_text("old pending data", encoding="utf-8")

    clean, quarantine, pending = write_quality_split(
        [make_candle(0)], output, verified_timestamps={0}
    )

    assert clean.exists()
    assert quarantine is None
    assert pending is None
    assert not stale_quarantine.exists()
    assert not stale_unverified.exists()
