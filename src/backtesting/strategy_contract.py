"""Shared, execution-agnostic contract for completed-candle strategy decisions.

A decision is timestamped at the source candle close. Conversion to an
EntryIntent preserves the source candle open so the lifecycle runner can
enforce execution no earlier than the following candle open.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from src.backtesting.integrated_simulation import EntryIntent

DecisionSide = Literal["LONG", "SHORT", "NO_TRADE"]


@dataclass(frozen=True, slots=True)
class StrategyDecision:
    """Normalized strategy output; it contains no sizing or execution state."""

    strategy_id: str
    strategy_version: str
    decision: DecisionSide
    source_candle_open_ms: int
    decision_timestamp_ms: int
    reason_code: str
    stop_distance: Decimal | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.strategy_id, str) or not self.strategy_id.strip():
            raise ValueError("strategy_id must be a non-empty string")
        if not isinstance(self.strategy_version, str) or not self.strategy_version.strip():
            raise ValueError("strategy_version must be a non-empty string")
        if self.decision not in ("LONG", "SHORT", "NO_TRADE"):
            raise ValueError("decision must be LONG, SHORT, or NO_TRADE")
        for field in ("source_candle_open_ms", "decision_timestamp_ms"):
            value = getattr(self, field)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{field} must be a non-negative integer")
        if self.decision_timestamp_ms <= self.source_candle_open_ms:
            raise ValueError("decision timestamp must follow the source candle open")
        if not isinstance(self.reason_code, str) or not self.reason_code.strip():
            raise ValueError("reason_code must be a non-empty string")
        if self.stop_distance is not None:
            if not isinstance(self.stop_distance, Decimal) or not self.stop_distance.is_finite() or self.stop_distance <= Decimal("0"):
                raise ValueError("stop_distance must be a positive finite Decimal when provided")
            if self.decision == "NO_TRADE":
                raise ValueError("NO_TRADE decisions cannot carry a stop_distance")

    def to_entry_intent(
        self,
        *,
        interval_ms: int,
        quantity: Decimal,
    ) -> EntryIntent:
        """Create an execution intent only for a valid directional decision."""
        if isinstance(interval_ms, bool) or not isinstance(interval_ms, int) or interval_ms <= 0:
            raise ValueError("interval_ms must be a positive integer")
        if self.decision_timestamp_ms != self.source_candle_open_ms + interval_ms:
            raise ValueError("decision timestamp must equal the source candle close")
        if self.decision == "NO_TRADE":
            raise ValueError("NO_TRADE decisions cannot create entry intents")
        return EntryIntent(
            signal_candle_open_ms=self.source_candle_open_ms,
            side=self.decision,
            quantity=quantity,
            stop_distance=self.stop_distance,
        )
