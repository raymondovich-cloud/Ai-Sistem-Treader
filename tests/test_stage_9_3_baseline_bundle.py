from decimal import Decimal

import pytest

from tools.research_results.run_stage_9_3_baselines import parse_last_price_15m_csv

HEADER = (
    "timestamp,timestamp_ms,symbol,interval,price_type,open,high,low,close,"
    "base_volume,quote_volume,ohlc_valid,quality_status\n"
)


def row(timestamp: int, open_price: str = "100") -> str:
    minute = timestamp // 60_000
    return (
        f"1970-01-01T00:{minute:02d}:00Z,{timestamp},BTCUSDT,15m,LAST_PRICE,"
        f"{open_price},102,99,101,1,100,true,valid\n"
    )


def test_parse_last_price_15m_uses_decimal_and_accepts_contiguous_rows():
    candles = parse_last_price_15m_csv((HEADER + row(0) + row(900_000, "101")).encode(), expected_rows=2)
    assert len(candles) == 2
    assert candles[0].open == Decimal("100")
    assert candles[1].open_time_ms == 900_000


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ((HEADER + row(0) + row(0)).encode(), "duplicate, unordered, or gapped"),
        ((HEADER + row(0) + row(1_800_000)).encode(), "duplicate, unordered, or gapped"),
        ((HEADER + row(0).replace("LAST_PRICE", "MARK_PRICE")).encode(), "wrong source identity"),
        ((HEADER + row(0).replace(",true,valid", ",false,valid")).encode(), "not quality-verified"),
        ((HEADER + row(0).replace(",100,102", ",NaN,102")).encode(), "non-finite"),
    ],
)
def test_parse_last_price_15m_fails_closed(payload, message):
    with pytest.raises(ValueError, match=message):
        parse_last_price_15m_csv(payload)


def test_parse_last_price_15m_checks_expected_count():
    with pytest.raises(ValueError, match="row count mismatch"):
        parse_last_price_15m_csv((HEADER + row(0) + row(900_000)).encode(), expected_rows=3)


def test_path_details_semantic_checksum_ignores_only_code_revision():
    from tools.research_results.run_stage_9_3_baselines import _path_details_semantic_sha256

    first = [{
        "path_index": 0,
        "code_revision": "old-revision",
        "metrics": {"net_return": "-0.5", "fees_paid": "12.3"},
        "trades": [{"net_pnl": "-10.0"}],
    }]
    second = [{
        "path_index": 0,
        "code_revision": "new-revision",
        "metrics": {"net_return": "-0.5", "fees_paid": "12.3"},
        "trades": [{"net_pnl": "-10.0"}],
    }]

    assert _path_details_semantic_sha256(first) == _path_details_semantic_sha256(second)
    second[0]["metrics"]["net_return"] = "-0.4"
    assert _path_details_semantic_sha256(first) != _path_details_semantic_sha256(second)


def test_path_details_semantic_checksum_is_order_sensitive():
    from tools.research_results.run_stage_9_3_baselines import _path_details_semantic_sha256

    paths = [
        {"path_index": 0, "code_revision": "rev", "metrics": {"net_return": "-0.1"}},
        {"path_index": 1, "code_revision": "rev", "metrics": {"net_return": "-0.2"}},
    ]
    assert _path_details_semantic_sha256(paths) != _path_details_semantic_sha256(list(reversed(paths)))
