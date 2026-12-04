from decimal import Decimal

from src.exchange.bitunix_public_client import Candle
from src.market_data.audit_cli import summarize


def test_audit_summary_includes_offending_ohlc_values_and_reason():
    invalid = Candle(
        symbol="BTCUSDT", interval="15m", open_time_ms=0,
        open=Decimal("100"), high=Decimal("99"), low=Decimal("98"),
        close=Decimal("101"), base_volume=Decimal("1"), quote_volume=Decimal("100"),
    )
    result = summarize([invalid], "15m", 0, 900_000)
    assert result["invalid_ohlc"] == 1
    assert result["invalid_ohlc_details"] == [{
        "open_time_ms": 0,
        "open": "100",
        "high": "99",
        "low": "98",
        "close": "101",
        "violations": ["high_below_open_or_close"],
    }]
