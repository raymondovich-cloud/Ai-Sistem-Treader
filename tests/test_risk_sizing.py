from dataclasses import replace
from decimal import Decimal

from src.backtesting.bybit_market_data import InstrumentMetadata, RiskLimitTier
from src.backtesting.risk_sizing import (
    calculate_risk_limited_quantity,
    calculate_risk_limited_quantity_for_stop_distance,
    estimate_adverse_entry_price,
)

D = Decimal


def instrument() -> InstrumentMetadata:
    return InstrumentMetadata(
        symbol="BTCUSDT",
        contract_type="LinearPerpetual",
        status="Trading",
        base_coin="BTC",
        quote_coin="USDT",
        settle_coin="USDT",
        min_price=D("0.1"),
        max_price=D("1000000"),
        tick_size=D("0.1"),
        min_order_qty=D("0.001"),
        max_order_qty=D("1000"),
        max_market_order_qty=D("1000"),
        qty_step=D("0.001"),
        min_notional_value=D("5"),
        min_leverage=D("1"),
        max_leverage=D("100"),
        leverage_step=D("0.01"),
        funding_interval_minutes=480,
        upper_funding_rate=D("0.00375"),
        lower_funding_rate=D("-0.00375"),
        unified_margin_trade=True,
        exchange_time_ms=1,
    )


def tiers(max_leverage: str = "100") -> tuple[RiskLimitTier, ...]:
    return (
        RiskLimitTier(
            risk_id=1,
            risk_limit_value=D("1000000"),
            maintenance_margin_rate=D("0.005"),
            initial_margin_rate=D("0.01"),
            maintenance_margin_deduction=D("0"),
            max_leverage=D(max_leverage),
            is_lowest_risk=True,
        ),
    )


def test_adverse_entry_estimate_rounds_against_trader_by_side():
    assert estimate_adverse_entry_price(
        D("100"), "LONG", spread_bps=D("1"), impact_bps=D("1"),
        tick_size=D("0.1"),
    ) == D("100.1")
    assert estimate_adverse_entry_price(
        D("100"), "SHORT", spread_bps=D("1"), impact_bps=D("1"),
        tick_size=D("0.1"),
    ) == D("99.9")


def test_risk_quantity_matches_hand_calculated_long_and_short_vectors():
    long = calculate_risk_limited_quantity(
        equity=D("10000"), side="LONG", stop_price=D("90"),
        entry_reference=D("100"), instrument=instrument(), risk_tiers=tiers(),
    )
    short = calculate_risk_limited_quantity(
        equity=D("10000"), side="SHORT", stop_price=D("110"),
        entry_reference=D("100"), instrument=instrument(), risk_tiers=tiers(),
    )
    assert long == (D("4.950"), D("100.1"), None)
    assert short == (D("4.950"), D("99.9"), None)


def test_leverage_cap_limits_quantity_when_stop_is_very_tight():
    quantity, estimate, rejection = calculate_risk_limited_quantity(
        equity=D("10000"), side="LONG", stop_price=D("99.9"),
        entry_reference=D("100"), instrument=instrument(), risk_tiers=tiers(),
        spread_bps=D("0"), impact_bps=D("0"),
    )
    assert estimate == D("100")
    assert quantity == D("200.000")
    assert rejection is None


def test_risk_limit_tier_leverage_cap_is_enforced():
    quantity, estimate, rejection = calculate_risk_limited_quantity(
        equity=D("10000"), side="LONG", stop_price=D("90"),
        entry_reference=D("100"), instrument=instrument(), risk_tiers=tiers("1"),
    )
    assert quantity is None
    assert estimate is None
    assert rejection == "risk_tier_leverage_below_configured_leverage"


def test_invalid_stop_tick_and_missing_tiers_fail_closed():
    result = calculate_risk_limited_quantity(
        equity=D("10000"), side="LONG", stop_price=D("90.05"),
        entry_reference=D("100"), instrument=instrument(), risk_tiers=tiers(),
    )
    assert result == (None, None, "stop_not_aligned_to_tick_size")
    missing = calculate_risk_limited_quantity(
        equity=D("10000"), side="LONG", stop_price=D("90"),
        entry_reference=D("100"), instrument=instrument(), risk_tiers=(),
    )
    assert missing == (None, None, "risk_tiers_unavailable")


def test_configured_leverage_must_fit_instrument_limits():
    restricted = replace(instrument(), max_leverage=D("1.5"))
    result = calculate_risk_limited_quantity(
        equity=D("10000"), side="LONG", stop_price=D("90"),
        entry_reference=D("100"), instrument=restricted, risk_tiers=tiers(),
    )
    assert result == (None, None, "configured_leverage_outside_instrument_limits")


def test_stop_distance_sizing_derives_outward_tick_aligned_long_and_short_stops():
    long = calculate_risk_limited_quantity_for_stop_distance(
        equity=D("10000"), side="LONG", stop_distance=D("10.05"),
        entry_reference=D("100"), instrument=instrument(), risk_tiers=tiers(),
    )
    short = calculate_risk_limited_quantity_for_stop_distance(
        equity=D("10000"), side="SHORT", stop_distance=D("10.05"),
        entry_reference=D("100"), instrument=instrument(), risk_tiers=tiers(),
    )
    assert long == (D("4.950"), D("100.1"), D("90.0"), None)
    assert short == (D("4.950"), D("99.9"), D("110.0"), None)


def test_stop_distance_sizing_rejects_invalid_distance():
    import pytest

    with pytest.raises(ValueError, match="finite positive Decimal"):
        calculate_risk_limited_quantity_for_stop_distance(
            equity=D("10000"), side="LONG", stop_distance=D("0"),
            entry_reference=D("100"), instrument=instrument(), risk_tiers=tiers(),
        )
