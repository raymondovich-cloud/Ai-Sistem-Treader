from decimal import Decimal

import pytest

from src.backtesting.bybit_market_data import MarkPriceBar
from src.backtesting.intrabar_liquidation import detect_intrabar_liquidation

D = Decimal


def make_bar(open_: str, high: str, low: str, close: str) -> MarkPriceBar:
    return MarkPriceBar(1_800_000, D(open_), D(high), D(low), D(close))


@pytest.mark.parametrize(
    ("bar", "side", "expected_observed", "at_open"),
    [
        (make_bar("100", "105", "95", "102"), "LONG", "98", False),
        (make_bar("100", "105", "95", "102"), "SHORT", "103", False),
        (make_bar("97", "103", "94", "101"), "LONG", "97", True),
        (make_bar("104", "106", "99", "105"), "SHORT", "104", True),
    ],
)
def test_detects_long_and_short_intrabar_touches(bar, side, expected_observed, at_open):
    touch = detect_intrabar_liquidation(
        bar=bar, side=side, liquidation_price=D("98") if side == "LONG" else D("103")
    )
    assert touch is not None
    assert touch.side == side
    assert touch.liquidation_price == (D("98") if side == "LONG" else D("103"))
    assert touch.observed_mark_price == D(expected_observed)
    assert touch.triggered_at_open is at_open
    assert touch.timestamp_ms == bar.timestamp_ms


@pytest.mark.parametrize(
    ("bar", "side"),
    [
        (make_bar("100", "105", "98.01", "102"), "LONG"),
        (make_bar("100", "102", "99", "101"), "SHORT"),
    ],
)
def test_returns_none_when_mark_price_does_not_touch_threshold(bar, side):
    assert detect_intrabar_liquidation(
        bar=bar, side=side, liquidation_price=D("98") if side == "LONG" else D("103")
    ) is None


@pytest.mark.parametrize(
    ("bar", "side"),
    [
        (make_bar("100", "105", "98", "102"), "LONG"),
        (make_bar("100", "103", "98", "99"), "SHORT"),
    ],
)
def test_exact_threshold_equality_counts_as_liquidation_touch(bar, side):
    assert detect_intrabar_liquidation(
        bar=bar, side=side, liquidation_price=D("98") if side == "LONG" else D("103")
    ) is not None


@pytest.mark.parametrize("side", ["LONG", "SHORT"])
def test_opening_gap_is_distinguished_from_intrabar_crossing(side):
    bar = make_bar("97", "103", "94", "99") if side == "LONG" else make_bar(
        "104", "106", "99", "105"
    )
    touch = detect_intrabar_liquidation(
        bar=bar, side=side, liquidation_price=D("98") if side == "LONG" else D("103")
    )
    assert touch is not None
    assert touch.triggered_at_open is True


def test_rejects_last_price_like_invalid_ohlc_instead_of_guessing():
    invalid = MarkPriceBar(0, D("100"), D("99"), D("98"), D("100"))
    with pytest.raises(ValueError, match="invalid Mark Price OHLC"):
        detect_intrabar_liquidation(
            bar=invalid, side="LONG", liquidation_price=D("95")
        )


@pytest.mark.parametrize("side", ["BUY", "BOTH", ""])
def test_rejects_unsupported_side(side):
    with pytest.raises(ValueError, match="side"):
        detect_intrabar_liquidation(
            bar=make_bar("100", "105", "95", "102"),
            side=side,
            liquidation_price=D("98"),
        )


@pytest.mark.parametrize("price", [D("0"), D("-1"), D("NaN"), D("Infinity")])
def test_rejects_invalid_liquidation_price(price):
    with pytest.raises(ValueError, match="liquidation_price"):
        detect_intrabar_liquidation(
            bar=make_bar("100", "105", "95", "102"),
            side="LONG",
            liquidation_price=price,
        )


def test_does_not_mutate_or_recalculate_liquidation_price():
    supplied_price = D("98.123456789")
    touch = detect_intrabar_liquidation(
        bar=make_bar("100", "105", "95", "102"),
        side="LONG",
        liquidation_price=supplied_price,
    )
    assert touch is not None
    assert touch.liquidation_price is supplied_price
