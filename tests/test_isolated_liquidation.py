from decimal import Decimal

import pytest

from src.backtesting.bybit_market_data import RiskLimitTier
from src.backtesting.isolated_liquidation import calculate_isolated_liquidation_price

D = Decimal


@pytest.fixture
def tiers():
    return (
        RiskLimitTier(1, D("300000"), D("0.0033"), D("0.0066"), D("0"), D("150"), True),
        RiskLimitTier(2, D("2000000"), D("0.005"), D("0.01"), D("510"), D("100"), False),
        RiskLimitTier(3, D("2600000"), D("0.0056"), D("0.0111"), D("1710"), D("90"), False),
    )


def test_long_hand_calculated_reference_uses_base_tier(tiers):
    result = calculate_isolated_liquidation_price(
        side="LONG", quantity=D("0.1"), entry_price=D("50000"),
        mark_price=D("51000"), leverage=D("10"), tiers=tiers,
    )
    # (5,000 - 500 - 0) / (0.1 - 0.1 * 0.0033)
    assert result.current_risk_tier_id == 1
    assert result.liquidation_risk_tier_id == 1
    assert result.liquidation_position_value == result.quantity * result.liquidation_price
    assert result.liquidation_price == D("4500") / D("0.09967")


def test_short_hand_calculated_reference_uses_base_tier(tiers):
    result = calculate_isolated_liquidation_price(
        side="SHORT", quantity=D("0.1"), entry_price=D("50000"),
        mark_price=D("49000"), leverage=D("10"), tiers=tiers,
    )
    # (5,000 + 500 + 0) / (0.1 + 0.1 * 0.0033)
    assert result.current_risk_tier_id == 1
    assert result.liquidation_risk_tier_id == 1
    assert result.liquidation_price == D("5500") / D("0.10033")


def test_long_reselects_lower_tier_at_liquidation_mark(tiers):
    result = calculate_isolated_liquidation_price(
        side="LONG", quantity=D("6.1"), entry_price=D("50000"),
        mark_price=D("50000"), leverage=D("10"), tiers=tiers,
    )
    assert result.current_risk_tier_id == 2
    assert result.liquidation_risk_tier_id == 1
    assert result.liquidation_position_value <= D("300000")


def test_short_uses_tier_that_contains_liquidation_position_value(tiers):
    result = calculate_isolated_liquidation_price(
        side="SHORT", quantity=D("6.1"), entry_price=D("50000"),
        mark_price=D("50000"), leverage=D("10"), tiers=tiers,
    )
    assert result.current_risk_tier_id == 2
    assert result.liquidation_risk_tier_id == 2
    assert D("300000") < result.liquidation_position_value <= D("2000000")


def test_zero_extra_margin_is_explicit(tiers):
    result = calculate_isolated_liquidation_price(
        side="LONG", quantity=D("0.1"), entry_price=D("50000"),
        mark_price=D("50000"), leverage=D("10"), tiers=tiers,
    )
    assert result.extra_margin_added == D("0")


@pytest.mark.parametrize("field,value", [
    ("quantity", D("0")), ("entry_price", D("-1")),
    ("mark_price", D("0")), ("leverage", D("0")),
])
def test_rejects_non_positive_inputs(tiers, field, value):
    values = {
        "side": "LONG", "quantity": D("0.1"), "entry_price": D("50000"),
        "mark_price": D("50000"), "leverage": D("10"), "tiers": tiers,
    }
    values[field] = value
    with pytest.raises(ValueError):
        calculate_isolated_liquidation_price(**values)


def test_rejects_invalid_side_and_missing_tiers():
    with pytest.raises(ValueError, match="side"):
        calculate_isolated_liquidation_price(
            side="BOTH", quantity=D("0.1"), entry_price=D("50000"),
            mark_price=D("50000"), leverage=D("10"), tiers=(),
        )
    with pytest.raises(ValueError, match="tiers"):
        calculate_isolated_liquidation_price(
            side="LONG", quantity=D("0.1"), entry_price=D("50000"),
            mark_price=D("50000"), leverage=D("10"), tiers=(),
        )


def test_rejects_leverage_above_current_tier_maximum(tiers):
    with pytest.raises(ValueError, match="exceeds current risk tier"):
        calculate_isolated_liquidation_price(
            side="LONG", quantity=D("6.1"), entry_price=D("50000"),
            mark_price=D("50000"), leverage=D("101"), tiers=tiers,
        )


def test_rejects_position_above_highest_tier(tiers):
    with pytest.raises(ValueError, match="exceeds the highest"):
        calculate_isolated_liquidation_price(
            side="SHORT", quantity=D("60"), entry_price=D("50000"),
            mark_price=D("50000"), leverage=D("10"), tiers=tiers,
        )


def test_rejects_non_positive_long_liquidation_price(tiers):
    with pytest.raises(ValueError, match="could not resolve a unique self-consistent liquidation risk tier"):
        calculate_isolated_liquidation_price(
            side="LONG", quantity=D("0.1"), entry_price=D("50000"),
            mark_price=D("50000"), leverage=D("1"), tiers=tiers,
        )
