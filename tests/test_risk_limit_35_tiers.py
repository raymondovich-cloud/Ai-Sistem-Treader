from decimal import Decimal

import pytest

from src.backtesting.bybit_market_data import RiskLimitTier
from src.backtesting.isolated_margin import calculate_isolated_margin, select_risk_limit_tier


D = Decimal

# Exact BTCUSDT /v5/market/risk-limit snapshot supplied by the user on
# 2026-12-05. Values are exchange inputs, not permanent constants.
RAW_TIERS = (
    (1, "300000", "0.0033", "0.0066", "0", "150", True),
    (2, "2000000", "0.005", "0.01", "510", "100", False),
    (3, "2600000", "0.0056", "0.0111", "1710", "90", False),
    (4, "3200000", "0.0063", "0.0125", "3530", "80", False),
    (5, "3800000", "0.0067", "0.0133", "4810", "75", False),
    (6, "4400000", "0.0071", "0.0143", "6330", "70", False),
    (7, "5000000", "0.0077", "0.0154", "8970", "65", False),
    (8, "5600000", "0.0091", "0.0182", "15970", "55", False),
    (9, "8500000", "0.01", "0.02", "21010", "50", False),
    (10, "10000000", "0.013", "0.0222", "46510", "45", False),
    (11, "14000000", "0.015", "0.025", "66510", "40", False),
    (12, "20000000", "0.016", "0.0286", "80510", "35", False),
    (13, "28000000", "0.02", "0.0333", "160510", "30", False),
    (14, "38000000", "0.025", "0.04", "300510", "25", False),
    (15, "50000000", "0.029", "0.05", "452510", "20", False),
    (16, "55000000", "0.03", "0.0526", "502510", "19", False),
    (17, "60000000", "0.035", "0.0556", "777510", "18", False),
    (18, "65000000", "0.036", "0.0588", "837510", "17", False),
    (19, "70000000", "0.038", "0.0625", "967510", "16", False),
    (20, "75000000", "0.04", "0.0667", "1107510", "15", False),
    (21, "80000000", "0.045", "0.0714", "1482510", "14", False),
    (22, "85000000", "0.05", "0.0769", "1882510", "13", False),
    (23, "90000000", "0.055", "0.0833", "2307510", "12", False),
    (24, "95000000", "0.06", "0.0909", "2757510", "11", False),
    (25, "100000000", "0.065", "0.1", "3232510", "10", False),
    (26, "105000000", "0.07", "0.1111", "3732510", "9", False),
    (27, "110000000", "0.085", "0.125", "5307510", "8", False),
    (28, "115000000", "0.095", "0.1429", "6407510", "7", False),
    (29, "120000000", "0.1", "0.1667", "6982510", "6", False),
    (30, "150000000", "0.12", "0.2", "9382510", "5", False),
    (31, "200000000", "0.14", "0.25", "12382510", "4", False),
    (32, "250000000", "0.18", "0.3333", "20382510", "3", False),
    (33, "400000000", "0.3", "0.5", "50382510", "2", False),
    (34, "800000000", "0.42", "0.6993", "98382510", "1.43", False),
    (35, "1200000000", "0.6", "1", "242382510", "1", False),
)


@pytest.fixture
def all_35_tiers():
    return tuple(
        RiskLimitTier(
            risk_id=row[0],
            risk_limit_value=D(row[1]),
            maintenance_margin_rate=D(row[2]),
            initial_margin_rate=D(row[3]),
            maintenance_margin_deduction=D(row[4]),
            max_leverage=D(row[5]),
            is_lowest_risk=row[6],
        )
        for row in RAW_TIERS
    )


def test_snapshot_contains_all_35_exchange_tiers(all_35_tiers):
    assert len(all_35_tiers) == 35
    assert [tier.risk_id for tier in all_35_tiers] == list(range(1, 36))
    assert all_35_tiers[0].risk_limit_value == D("300000")
    assert all_35_tiers[-1].risk_limit_value == D("1200000000")
    assert sum(tier.is_lowest_risk for tier in all_35_tiers) == 1


@pytest.mark.parametrize("index", range(35))
def test_every_tier_selected_at_its_inclusive_upper_boundary(all_35_tiers, index):
    tier = all_35_tiers[index]
    assert select_risk_limit_tier(tier.risk_limit_value, all_35_tiers) == tier


@pytest.mark.parametrize("index", range(34))
def test_every_tier_transition_selects_next_tier_above_boundary(all_35_tiers, index):
    current = all_35_tiers[index]
    following = all_35_tiers[index + 1]
    assert select_risk_limit_tier(current.risk_limit_value + D("0.01"), all_35_tiers) == following


@pytest.mark.parametrize("index", range(35))
def test_mm_deduction_recurrence_for_every_tier_transition(all_35_tiers, index):
    if index == 0:
        assert all_35_tiers[index].maintenance_margin_deduction == D("0")
        return
    previous, current = all_35_tiers[index - 1], all_35_tiers[index]
    expected = (
        previous.risk_limit_value
        * (current.maintenance_margin_rate - previous.maintenance_margin_rate)
        + previous.maintenance_margin_deduction
    )
    assert current.maintenance_margin_deduction == expected


@pytest.mark.parametrize("index", range(35))
def test_mm_is_continuous_at_each_tier_boundary(all_35_tiers, index):
    tier = all_35_tiers[index]
    assert tier.risk_limit_value * tier.maintenance_margin_rate - tier.maintenance_margin_deduction >= 0
    if index:
        previous = all_35_tiers[index - 1]
        # At the previous tier's upper limit, switching to the next tier
        # must preserve the maintenance-margin amount exactly.
        boundary = previous.risk_limit_value
        mm_previous = boundary * previous.maintenance_margin_rate - previous.maintenance_margin_deduction
        mm_next = boundary * tier.maintenance_margin_rate - tier.maintenance_margin_deduction
        assert mm_next == mm_previous


@pytest.mark.parametrize("index", range(35))
def test_margin_calculation_uses_each_of_35_tiers(all_35_tiers, index):
    tier = all_35_tiers[index]
    # Choose Mark notional strictly inside this tier (except first, where
    # half the cap is valid); all values remain exact Decimal.
    lower = D("0") if index == 0 else all_35_tiers[index - 1].risk_limit_value
    mark_notional = (lower + tier.risk_limit_value) / D("2")
    mark_price = D("50000")
    quantity = mark_notional / mark_price
    entry_price = D("49000")
    entry_notional = quantity * entry_price
    leverage = min(D("10"), tier.max_leverage)
    result = calculate_isolated_margin(
        side="LONG", quantity=quantity, entry_price=entry_price,
        mark_price=mark_price, leverage=leverage, tiers=all_35_tiers,
        taker_fee_rate=D("0.001"),
    )
    close_fee = entry_notional * (D("1") - D("1") / leverage) * D("0.001")
    expected_mm_base = mark_notional * tier.maintenance_margin_rate - tier.maintenance_margin_deduction
    assert result.risk_tier_id == tier.risk_id
    assert result.initial_margin == entry_notional / leverage + close_fee
    assert result.maintenance_margin_base == expected_mm_base
    assert result.maintenance_margin == expected_mm_base + close_fee


def test_rejects_notional_above_highest_of_35_tiers(all_35_tiers):
    with pytest.raises(ValueError, match="exceeds the highest"):
        select_risk_limit_tier(D("1200000000.01"), all_35_tiers)


def test_all_35_tiers_enforce_their_own_maximum_leverage(all_35_tiers):
    for index, tier in enumerate(all_35_tiers):
        lower = D("0") if index == 0 else all_35_tiers[index - 1].risk_limit_value
        notional = (lower + tier.risk_limit_value) / D("2")
        with pytest.raises(ValueError, match="exceeds risk tier"):
            calculate_isolated_margin(
                side="LONG", quantity=notional / D("50000"),
                entry_price=D("50000"), mark_price=D("50000"),
                leverage=tier.max_leverage + D("0.01"),
                tiers=all_35_tiers, taker_fee_rate=D("0.001"),
            )


from src.backtesting.isolated_liquidation import calculate_isolated_liquidation_price


@pytest.mark.parametrize("index", range(35))
@pytest.mark.parametrize("side", ["LONG", "SHORT"])
def test_liquidation_price_is_self_consistent_across_all_35_tiers(
    all_35_tiers, index, side
):
    current = all_35_tiers[index]
    lower = D("0") if index == 0 else all_35_tiers[index - 1].risk_limit_value
    current_notional = lower + (current.risk_limit_value - lower) / D("100")
    entry_price = D("50000")
    quantity = current_notional / entry_price
    leverage = min(D("10"), current.max_leverage)


    if side == "LONG" and leverage == D("1"):
        # At 1x, the LONG numerator is non-positive for every tier in this
        # snapshot. This is a valid no-positive-LP case, not a tier resolver bug.
        with pytest.raises(ValueError, match="no positive liquidation price exists"):
            calculate_isolated_liquidation_price(
                side=side,
                quantity=quantity,
                entry_price=entry_price,
                mark_price=entry_price,
                leverage=leverage,
                tiers=all_35_tiers,
            )
        return

    result = calculate_isolated_liquidation_price(
        side=side,
        quantity=quantity,
        entry_price=entry_price,
        mark_price=entry_price,
        leverage=leverage,
        tiers=all_35_tiers,
    )
    liquidation_tier_index = next(
        i for i, tier in enumerate(all_35_tiers)
        if result.liquidation_risk_tier_id == tier.risk_id
    )
    liquidation_lower = (
        D("0") if liquidation_tier_index == 0
        else all_35_tiers[liquidation_tier_index - 1].risk_limit_value
    )
    assert liquidation_lower < result.liquidation_position_value
    assert result.liquidation_position_value <= all_35_tiers[
        liquidation_tier_index
    ].risk_limit_value
    assert result.liquidation_position_value == quantity * result.liquidation_price
