from decimal import Decimal

import pytest

from src.backtesting.strategy_contract import StrategyDecision


def decision(side: str = "LONG") -> StrategyDecision:
    return StrategyDecision(
        strategy_id="fixture",
        strategy_version="1.0.0",
        decision=side,  # type: ignore[arg-type]
        source_candle_open_ms=900_000,
        decision_timestamp_ms=1_800_000,
        reason_code="fixture_signal",
    )


@pytest.mark.parametrize("side", ["LONG", "SHORT"])
def test_directional_decision_maps_to_next_candle_lifecycle_intent(side):
    normalized = decision(side)
    intent = normalized.to_entry_intent(
        interval_ms=900_000,
        quantity=Decimal("0.010"),
    )
    assert intent.signal_candle_open_ms == 900_000
    assert intent.side == side
    assert intent.quantity == Decimal("0.010")


def test_no_trade_cannot_be_converted_to_entry_intent():
    with pytest.raises(ValueError, match="NO_TRADE"):
        decision("NO_TRADE").to_entry_intent(
            interval_ms=900_000,
            quantity=Decimal("0.010"),
        )


def test_decision_must_be_timestamped_at_exact_source_candle_close():
    normalized = StrategyDecision(
        strategy_id="fixture",
        strategy_version="1.0.0",
        decision="LONG",
        source_candle_open_ms=900_000,
        decision_timestamp_ms=1_800_001,
        reason_code="fixture_signal",
    )
    with pytest.raises(ValueError, match="source candle close"):
        normalized.to_entry_intent(
            interval_ms=900_000,
            quantity=Decimal("0.010"),
        )


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("source_candle_open_ms", True, "non-negative integer"),
        ("decision_timestamp_ms", -1, "non-negative integer"),
        ("strategy_id", "", "strategy_id"),
        ("reason_code", " ", "reason_code"),
        ("decision", "BUY", "decision must be"),
    ],
)
def test_invalid_strategy_decision_fails_closed(field, value, message):
    values = {
        "strategy_id": "fixture",
        "strategy_version": "1.0.0",
        "decision": "LONG",
        "source_candle_open_ms": 900_000,
        "decision_timestamp_ms": 1_800_000,
        "reason_code": "fixture_signal",
    }
    values[field] = value
    with pytest.raises(ValueError, match=message):
        StrategyDecision(**values)


def test_entry_conversion_rejects_misaligned_interval():
    with pytest.raises(ValueError, match="interval_ms"):
        decision().to_entry_intent(
            interval_ms=0,
            quantity=Decimal("0.010"),
        )


def test_directional_decision_accepts_positive_decimal_stop_distance():
    normalized = StrategyDecision(
        strategy_id="fixture",
        strategy_version="1.0.0",
        decision="LONG",
        source_candle_open_ms=900_000,
        decision_timestamp_ms=1_800_000,
        reason_code="fixture_signal",
        stop_distance=Decimal("125.50"),
    )
    assert normalized.stop_distance == Decimal("125.50")


@pytest.mark.parametrize("stop_distance", [Decimal("0"), Decimal("-1"), Decimal("NaN"), 1.0])
def test_directional_decision_rejects_invalid_stop_distance(stop_distance):
    with pytest.raises(ValueError, match="stop_distance"):
        StrategyDecision(
            strategy_id="fixture",
            strategy_version="1.0.0",
            decision="LONG",
            source_candle_open_ms=900_000,
            decision_timestamp_ms=1_800_000,
            reason_code="fixture_signal",
            stop_distance=stop_distance,
        )


def test_no_trade_decision_cannot_carry_stop_distance():
    with pytest.raises(ValueError, match="NO_TRADE"):
        StrategyDecision(
            strategy_id="fixture",
            strategy_version="1.0.0",
            decision="NO_TRADE",
            source_candle_open_ms=900_000,
            decision_timestamp_ms=1_800_000,
            reason_code="no_setup",
            stop_distance=Decimal("10"),
        )
