from decimal import Decimal

import pytest

from src.backtesting.stage_9_3_execution import (
    Stage93ExecutionAssumptions,
    stage_93_execution_assumptions,
)


def test_stage_93_execution_assumptions_are_explicit_and_versioned():
    assumptions = stage_93_execution_assumptions()
    assert assumptions.version == "stage-9.3-execution-v1"
    assert assumptions.entry_participation_rate == Decimal("0.05")
    assert assumptions.protective_exit_participation_rate == Decimal("0.10")
    assert assumptions.liquidation_ioc_participation_rate == Decimal("0.10")
    assert assumptions.max_partial_fill_candles == 3
    assert assumptions.end_of_data_policy == "synthetic_full_close_at_last_closed_candle_close"


def test_stage_93_base_and_stressed_execution_configs_use_fixed_impact():
    assumptions = stage_93_execution_assumptions()
    base = assumptions.partial_fill_config()
    stress = assumptions.partial_fill_config(stressed=True)
    liquidation = assumptions.liquidation_config()
    liquidation_stress = assumptions.liquidation_config(stressed=True)
    assert base.entry_participation_rate == Decimal("0.05")
    assert base.stop_exit_participation_rate == Decimal("0.10")
    assert base.policy == "carry"
    assert base.max_candles == 3
    assert base.fee_rate == Decimal("0.00055")
    assert base.fixed_spread_bps == Decimal("1")
    assert base.fixed_impact_bps == Decimal("1")
    assert base.impact_bps_at_full_participation == Decimal("0")
    assert stress.fixed_spread_bps == Decimal("1.5")
    assert stress.fixed_impact_bps == Decimal("1.5")
    assert liquidation.ioc_participation_rate == Decimal("0.10")
    assert liquidation.fixed_spread_bps == Decimal("1")
    assert liquidation.fixed_impact_bps == Decimal("1")
    assert liquidation_stress.fixed_spread_bps == Decimal("1.5")
    assert liquidation_stress.fixed_impact_bps == Decimal("1.5")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"entry_participation_rate": Decimal("0")},
        {"protective_exit_participation_rate": Decimal("1.1")},
        {"liquidation_ioc_participation_rate": Decimal("-0.1")},
        {"max_partial_fill_candles": 2},
        {"taker_fee_rate": Decimal("0.001")},
        {"end_of_data_policy": "mark_to_market"},
    ],
)
def test_stage_93_execution_assumptions_reject_unapproved_overrides(kwargs):
    with pytest.raises(ValueError):
        Stage93ExecutionAssumptions(**kwargs)
