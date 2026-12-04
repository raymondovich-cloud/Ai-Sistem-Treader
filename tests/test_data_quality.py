from decimal import Decimal

from src.exchange.bitunix_public_client import Candle
from src.market_data.data_quality import audit_candles, compare_candle_sets


def make_candle(timestamp, close="11", high="12", low="9"):
    return Candle(
        symbol="BTCUSDT",
        interval="15m",
        open_time_ms=timestamp,
        open=Decimal("10"),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
        base_volume=Decimal("1"),
        quote_volume=Decimal("11"),
    )


def test_audit_finds_invalid_ohlc_misalignment_and_gaps():
    rows = [
        make_candle(0),
        make_candle(900_000, high="9.5"),
        make_candle(2_700_000),
    ]
    report = audit_candles(rows, "15m", 0, 3_600_000)

    assert report.total == 3
    assert report.invalid_ohlc_times_ms == (900_000,)
    assert report.missing_times_ms == (1_800_000,)
    assert report.misaligned_times_ms == ()


def test_audit_flags_misaligned_timestamp():
    report = audit_candles([make_candle(1)], "15m", 0, 900_000)
    assert report.misaligned_times_ms == (1,)


def test_cross_source_comparison_matches_open_times_not_row_order():
    primary = [make_candle(0, close="11"), make_candle(900_000, close="12")]
    reference = [make_candle(900_000, close="11.5"), make_candle(1_800_000)]
    result = compare_candle_sets(primary, reference)

    assert result.common_timestamps == 1
    assert result.only_primary == (0,)
    assert result.only_reference == (1_800_000,)
    assert result.close_abs_differences == ((900_000, Decimal("0.5")),)



def test_candle_classification_separates_structure_from_source_verification():
    from src.market_data.data_quality import classify_candle

    structurally_valid = make_candle(0)
    structurally_invalid = make_candle(900_000, high="9.5")

    assert classify_candle(structurally_valid) == "unverified"
    assert classify_candle(structurally_valid, source_verified=True) == "valid"
    assert classify_candle(structurally_invalid, source_verified=True) == "invalid"
    assert classify_candle(make_candle(1)) == "invalid"
