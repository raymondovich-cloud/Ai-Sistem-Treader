"""Frozen execution assumptions for Stage 9.3 control experiments."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from src.backtesting.liquidation_execution import LiquidationExecutionConfig
from src.backtesting.partial_fills import PartialFillConfig

_END_OF_DATA_POLICY = "synthetic_full_close_at_last_closed_candle_close"


@dataclass(frozen=True, slots=True)
class Stage93ExecutionAssumptions:
    """Immutable assumptions; scenario inputs, not measured exchange liquidity."""

    version: str = "stage-9.3-execution-v1"
    entry_participation_rate: Decimal = Decimal("0.05")
    protective_exit_participation_rate: Decimal = Decimal("0.10")
    liquidation_ioc_participation_rate: Decimal = Decimal("0.10")
    partial_fill_policy: Literal["carry"] = "carry"
    max_partial_fill_candles: int = 3
    taker_fee_rate: Decimal = Decimal("0.00055")
    spread_bps_per_fill: Decimal = Decimal("1")
    fixed_impact_bps_per_fill: Decimal = Decimal("1")
    end_of_data_policy: str = _END_OF_DATA_POLICY

    def __post_init__(self) -> None:
        if self.version != "stage-9.3-execution-v1":
            raise ValueError("unsupported Stage 9.3 execution assumptions version")
        for name in (
            "entry_participation_rate",
            "protective_exit_participation_rate",
            "liquidation_ioc_participation_rate",
        ):
            value = getattr(self, name)
            if not isinstance(value, Decimal) or not value.is_finite() or not Decimal("0") < value <= Decimal("1"):
                raise ValueError(f"{name} must be a Decimal in (0, 1]")
        if self.partial_fill_policy != "carry":
            raise ValueError("Stage 9.3 v1 requires carry partial-fill policy")
        if isinstance(self.max_partial_fill_candles, bool) or self.max_partial_fill_candles != 3:
            raise ValueError("Stage 9.3 v1 fixes partial-fill carry at three candles")
        if not isinstance(self.taker_fee_rate, Decimal) or self.taker_fee_rate != Decimal("0.00055"):
            raise ValueError("Stage 9.3 v1 taker fee must remain 0.00055")
        for name in ("spread_bps_per_fill", "fixed_impact_bps_per_fill"):
            value = getattr(self, name)
            if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
                raise ValueError(f"{name} must be a non-negative Decimal")
        if self.end_of_data_policy != _END_OF_DATA_POLICY:
            raise ValueError("unsupported Stage 9.3 end-of-data policy")

    def partial_fill_config(self, *, stressed: bool = False) -> PartialFillConfig:
        multiplier = Decimal("1.5") if stressed else Decimal("1")
        return PartialFillConfig(
            entry_participation_rate=self.entry_participation_rate,
            stop_exit_participation_rate=self.protective_exit_participation_rate,
            policy=self.partial_fill_policy,
            max_candles=self.max_partial_fill_candles,
            fixed_spread_bps=self.spread_bps_per_fill * multiplier,
            impact_bps_at_full_participation=Decimal("0"),
            fee_rate=self.taker_fee_rate,
            fixed_impact_bps=self.fixed_impact_bps_per_fill * multiplier,
        )

    def liquidation_config(self, *, stressed: bool = False) -> LiquidationExecutionConfig:
        multiplier = Decimal("1.5") if stressed else Decimal("1")
        return LiquidationExecutionConfig(
            ioc_participation_rate=self.liquidation_ioc_participation_rate,
            fixed_spread_bps=self.spread_bps_per_fill * multiplier,
            impact_bps_at_full_participation=Decimal("0"),
            fixed_impact_bps=self.fixed_impact_bps_per_fill * multiplier,
        )


def stage_93_execution_assumptions() -> Stage93ExecutionAssumptions:
    return Stage93ExecutionAssumptions()
