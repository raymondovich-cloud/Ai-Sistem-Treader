from decimal import Decimal

import pytest

from src.backtesting.bybit_market_data import RiskLimitTier
from src.backtesting.isolated_margin import (
    calculate_isolated_margin,
    select_risk_limit_tier,
)


D = Decimal


@pytest.fixture
def tiers():
    return (
        RiskLimitTier(1, D("300000"), D("0.0033"), D("0.0066"), D("0"), D("150"), True),
        RiskLimitTier(2, D("2000000"), D("0.005"), D("0.01"), D("510"), D("100"), False),
        RiskLimitTier(3, D("2600000"), D("0.0056"), D("0.0111"), D("1710"), D("90"), False),
    )


def test_long_margin_hand_calculated_reference(tiers):
    result = calculate_isolated_margin(
        side="LONG", quantity=D("0.1"), entry_price=D("50000"),
        mark_price=D("51000"), leverage=D("10"), tiers=tiers,
        taker_fee_rate=D("0.001"),
    )
    # Entry notional 5,000; close fee 5,000 * (1 - 0.1) * 0.001 = 4.5.
    assert result.position_value_at_entry == D("5000.0")
    assert result.position_value_at_mark == D("5100.0")
    assert result.risk_tier_id == 1
    assert result.estimated_close_fee == D("4.5000")
    assert result.initial_margin == D("514.5000")
    # MM = 5,100 * 0.0033 - 0 + 4.5 = 21.33.
    assert result.maintenance_margin_base == D("16.8300")
    assert result.maintenance_margin == D("21.3300")


def test_short_margin_uses_short_close_fee_factor(tiers):
    result = calculate_isolated_margin(
        side="SHORT", quantity=D("0.1"), entry_price=D("50000"),
        mark_price=D("51000"), leverage=D("10"), tiers=tiers,
        taker_fee_rate=D("0.001"),
    )
    # Short close fee = 5,000 * (1 + 0.1) * 0.001 = 5.5.
    assert result.estimated_close_fee == D("5.5000")
    assert result.initial_margin == D("515.5000")
    assert result.maintenance_margin == D("22.3300")


def test_risk_tier_boundary_is_inclusive_and_next_cent_moves_up(tiers):
    assert select_risk_limit_tier(D("300000"), tiers).risk_id == 1
    assert select_risk_limit_tier(D("300000.01"), tiers).risk_id == 2


def test_tier_two_maintenance_margin_includes_deduction(tiers):
    result = calculate_isolated_margin(
        side="LONG", quantity=D("6.1"), entry_price=D("50000"),
        mark_price=D("50000"), leverage=D("10"), tiers=tiers,
        taker_fee_rate=D("0.001"),
    )
    assert result.risk_tier_id == 2
    # MM base = 305,000 * 0.005 - 510 = 1,015; close fee = 274.5.
    assert result.maintenance_margin_base == D("1015.0000")
    assert result.estimated_close_fee == D("274.50000")
    assert result.maintenance_margin == D("1289.50000")


def test_rejects_leverage_above_selected_tier_maximum(tiers):
    with pytest.raises(ValueError, match="exceeds risk tier"):
        calculate_isolated_margin(
            side="LONG", quantity=D("6.1"), entry_price=D("50000"),
            mark_price=D("50000"), leverage=D("101"), tiers=tiers,
            taker_fee_rate=D("0.001"),
        )


def test_rejects_position_above_highest_tier(tiers):
    with pytest.raises(ValueError, match="exceeds the highest"):
        select_risk_limit_tier(D("2600000.01"), tiers)


@pytest.mark.parametrize("field,value", [
    ("quantity", D("0")), ("entry_price", D("-1")),
    ("mark_price", D("0")), ("leverage", D("0")),
])
def test_rejects_non_positive_inputs(tiers, field, value):
    values = {
        "side": "LONG", "quantity": D("0.1"), "entry_price": D("50000"),
        "mark_price": D("50000"), "leverage": D("10"), "tiers": tiers,
        "taker_fee_rate": D("0.001"),
    }
    values[field] = value
    with pytest.raises(ValueError):
        calculate_isolated_margin(**values)


def test_rejects_negative_fee_and_invalid_side(tiers):
    kwargs = dict(
        quantity=D("0.1"), entry_price=D("50000"), mark_price=D("50000"),
        leverage=D("10"), tiers=tiers,
    )
    with pytest.raises(ValueError, match="side"):
        calculate_isolated_margin(side="BOTH", taker_fee_rate=D("0"), **kwargs)
    with pytest.raises(ValueError, match="taker_fee_rate"):
        calculate_isolated_margin(side="LONG", taker_fee_rate=D("-0.001"), **kwargs)
