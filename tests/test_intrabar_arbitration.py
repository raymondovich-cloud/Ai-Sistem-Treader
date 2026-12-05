from decimal import Decimal

import pytest

from src.backtesting.bybit_market_data import MarkPriceBar
from src.backtesting.intrabar_arbitration import (
    IntrabarArbitrationPolicy,
    arbitrate_intrabar_events,
)
from src.backtesting.partial_fills import ExecutionMarketBar, LastPriceExecutionBar
from src.backtesting.protective_exits import ProtectiveExitConfig

D = Decimal
MINUTE = 60_000
PARENT = 5 * MINUTE


def row(
    timestamp: int,
    *,
    last_open: str = "50000",
    last_high: str = "50500",
    last_low: str = "49500",
    last_close: str = "50000",
    volume: str = "1",
    mark_open: str = "50000",
    mark_high: str = "50500",
    mark_low: str = "49500",
    mark_close: str = "50000",
) -> ExecutionMarketBar:
    last = LastPriceExecutionBar(
        timestamp, "BTCUSDT", D(last_open), D(last_high), D(last_low),
        D(last_close), D(volume), D(last_close) * D(volume),
    )
    mark = MarkPriceBar(
        timestamp, D(mark_open), D(mark_high), D(mark_low), D(mark_close)
    )
    return ExecutionMarketBar(last, mark)


def aggregate(rows: tuple[ExecutionMarketBar, ...]) -> ExecutionMarketBar:
    first, last = rows[0], rows[-1]
    volume = sum((item.last_price.volume_base for item in rows), D("0"))
    last_bar = LastPriceExecutionBar(
        first.last_price.timestamp_ms,
        "BTCUSDT",
        first.last_price.open,
        max(item.last_price.high for item in rows),
        min(item.last_price.low for item in rows),
        last.last_price.close,
        volume,
        None,
    )
    mark_bar = MarkPriceBar(
        first.mark_price.timestamp_ms,
        first.mark_price.open,
        max(item.mark_price.high for item in rows),
        min(item.mark_price.low for item in rows),
        last.mark_price.close,
    )
    return ExecutionMarketBar(last_bar, mark_bar)


def protective(*, stop="49000", take="51000", source="last_price"):
    return ProtectiveExitConfig(
        stop_loss_price=D(stop), stop_loss_source=source,
        take_profit_price=D(take), take_profit_source=source,
    )


def test_default_coarse_conflict_chooses_stop_loss_first():
    result = arbitrate_intrabar_events(
        side="LONG",
        market_bar=row(0, last_high="51200", last_low="48800"),
        protective=protective(),
        liquidation_price=None,
        interval_ms=PARENT,
    )
    assert result.winner == "stop_loss"
    assert result.simultaneous_events == ("stop_loss", "take_profit")
    assert result.resolution == "coarse_ohlc"


def test_protective_conflict_policy_can_choose_take_profit_first():
    result = arbitrate_intrabar_events(
        side="LONG",
        market_bar=row(0, last_high="51200", last_low="48800"),
        protective=protective(),
        liquidation_price=None,
        interval_ms=PARENT,
        policy=IntrabarArbitrationPolicy("take_profit_first"),
    )
    assert result.winner == "take_profit"


def test_liquidation_wins_unresolved_conflict_with_both_protective_orders():
    result = arbitrate_intrabar_events(
        side="LONG",
        market_bar=row(
            0, last_high="51200", last_low="48800",
            mark_high="51200", mark_low="44000",
        ),
        protective=protective(),
        liquidation_price=D("45000"),
        interval_ms=PARENT,
        policy=IntrabarArbitrationPolicy("take_profit_first"),
    )
    assert result.winner == "liquidation"
    assert result.trigger_source == "mark_price"
    assert result.trigger_price == D("45000")
    assert result.simultaneous_events == (
        "stop_loss", "take_profit", "liquidation"
    )


def test_one_minute_path_uses_first_triggered_minute_not_parent_tie_break():
    minutes = (
        row(0, last_high="50500", last_low="49500"),
        row(MINUTE, last_high="51200", last_low="49500", last_close="51000"),
        row(2 * MINUTE, last_high="51000", last_low="48800"),
        row(3 * MINUTE, last_high="50500", last_low="49500"),
        row(4 * MINUTE, last_high="50500", last_low="49500"),
    )
    parent = aggregate(minutes)
    result = arbitrate_intrabar_events(
        side="LONG", market_bar=parent, protective=protective(),
        liquidation_price=None, interval_ms=PARENT,
        one_minute_bars=minutes,
    )
    assert result.winner == "take_profit"
    assert result.timestamp_ms == MINUTE
    assert result.resolution == "one_minute"


def test_same_one_minute_conflict_uses_sl_first_even_if_parent_has_many_minutes():
    minutes = (
        row(0, last_high="51200", last_low="48800"),
        row(MINUTE),
        row(2 * MINUTE),
        row(3 * MINUTE),
        row(4 * MINUTE),
    )
    result = arbitrate_intrabar_events(
        side="LONG", market_bar=aggregate(minutes), protective=protective(),
        liquidation_price=None, interval_ms=PARENT,
        one_minute_bars=minutes,
    )
    assert result.winner == "stop_loss"
    assert result.timestamp_ms == 0
    assert result.resolution == "one_minute"


def test_liquidation_wins_when_it_shares_the_same_one_minute_bucket():
    minutes = (
        row(0, last_high="51200", last_low="48800", mark_high="51200", mark_low="44000"),
        row(MINUTE),
        row(2 * MINUTE),
        row(3 * MINUTE),
        row(4 * MINUTE),
    )
    result = arbitrate_intrabar_events(
        side="LONG", market_bar=aggregate(minutes), protective=protective(),
        liquidation_price=D("45000"), interval_ms=PARENT,
        one_minute_bars=minutes,
    )
    assert result.winner == "liquidation"
    assert result.timestamp_ms == 0


def test_opening_protective_gap_precedes_liquidation_crossed_in_later_minute():
    minutes = (
        row(
            0, last_open="48000", last_high="50000", last_low="47500",
            mark_open="50000", mark_high="50500", mark_low="48000",
        ),
        row(
            MINUTE, last_open="48000", last_high="50000", last_low="47000", last_close="48000",
            mark_open="48000", mark_high="49000", mark_low="46000", mark_close="47000",
        ),
        row(2 * MINUTE, last_open="47000", last_high="48000", last_low="46500", last_close="47000",
            mark_open="47000", mark_high="48000", mark_low="46500", mark_close="47000"),
        row(3 * MINUTE, last_open="47000", last_high="48000", last_low="46500", last_close="47000",
            mark_open="47000", mark_high="48000", mark_low="46500", mark_close="47000"),
        row(4 * MINUTE, last_open="47000", last_high="48000", last_low="46500", last_close="47000",
            mark_open="47000", mark_high="48000", mark_low="46500", mark_close="47000"),
    )
    result = arbitrate_intrabar_events(
        side="LONG", market_bar=aggregate(minutes),
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        liquidation_price=D("47000"), interval_ms=PARENT,
        one_minute_bars=minutes,
    )
    assert result.winner == "stop_loss"
    assert result.timestamp_ms == 0
    assert result.triggered_at_open is True


def test_liquidation_open_gap_wins_simultaneous_protective_open_gap():
    minutes = (
        row(
            0, last_open="48000", last_high="50000", last_low="47500",
            mark_open="46000", mark_high="50000", mark_low="45000",
        ),
        row(MINUTE, last_open="48000", last_high="50000", last_low="47000", last_close="48000",
            mark_open="48000", mark_high="49000", mark_low="47000", mark_close="48000"),
        row(2 * MINUTE, last_open="47000", last_high="48000", last_low="46500", last_close="47000",
            mark_open="47000", mark_high="48000", mark_low="46500", mark_close="47000"),
        row(3 * MINUTE, last_open="47000", last_high="48000", last_low="46500", last_close="47000",
            mark_open="47000", mark_high="48000", mark_low="46500", mark_close="47000"),
        row(4 * MINUTE, last_open="47000", last_high="48000", last_low="46500", last_close="47000",
            mark_open="47000", mark_high="48000", mark_low="46500", mark_close="47000"),
    )
    result = arbitrate_intrabar_events(
        side="LONG", market_bar=aggregate(minutes),
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="last_price"
        ),
        liquidation_price=D("47000"), interval_ms=PARENT,
        one_minute_bars=minutes,
    )
    assert result.winner == "liquidation"
    assert result.triggered_at_open is True


def test_invalid_or_incomplete_one_minute_refinement_fails_closed():
    minutes = tuple(row(i * MINUTE) for i in range(5))
    parent = aggregate(minutes)
    with pytest.raises(ValueError, match="exactly 5"):
        arbitrate_intrabar_events(
            side="LONG", market_bar=parent, protective=protective(),
            liquidation_price=None, interval_ms=PARENT,
            one_minute_bars=minutes[:-1],
        )
    broken = (minutes[0], minutes[2], minutes[1], minutes[3], minutes[4])
    with pytest.raises(ValueError, match="continuous"):
        arbitrate_intrabar_events(
            side="LONG", market_bar=parent, protective=protective(),
            liquidation_price=None, interval_ms=PARENT,
            one_minute_bars=broken,
        )


def test_one_minute_ohlc_must_aggregate_exactly_to_parent():
    minutes = tuple(row(i * MINUTE) for i in range(5))
    parent = aggregate(minutes)
    changed = (row(0, last_high="50600"), *minutes[1:])
    with pytest.raises(ValueError, match="does not exactly aggregate"):
        arbitrate_intrabar_events(
            side="LONG", market_bar=parent, protective=protective(),
            liquidation_price=None, interval_ms=PARENT,
            one_minute_bars=changed,
        )


def test_rejects_invalid_policy_and_liquidation_price():
    with pytest.raises(ValueError, match="protective_tie_break"):
        IntrabarArbitrationPolicy("random")
    with pytest.raises(ValueError, match="finite positive Decimal"):
        arbitrate_intrabar_events(
            side="LONG", market_bar=row(0), protective=None,
            liquidation_price=D("NaN"), interval_ms=PARENT,
        )



def test_short_position_uses_short_stop_and_target_directions():
    result = arbitrate_intrabar_events(
        side="SHORT",
        market_bar=row(
            0, last_high="51200", last_low="48800",
            mark_high="51200", mark_low="48800",
        ),
        protective=ProtectiveExitConfig(
            stop_loss_price=D("51000"), stop_loss_source="last_price",
            take_profit_price=D("49000"), take_profit_source="mark_price",
        ),
        liquidation_price=None,
        interval_ms=PARENT,
    )
    assert result.winner == "stop_loss"
    assert result.trigger_source == "last_price"
    assert result.trigger_price == D("51000")


def test_independent_mark_and_last_trigger_sources_are_respected():
    result = arbitrate_intrabar_events(
        side="LONG",
        market_bar=row(
            0, last_high="51200", last_low="49500",
            mark_high="50500", mark_low="48800",
        ),
        protective=ProtectiveExitConfig(
            stop_loss_price=D("49000"), stop_loss_source="mark_price",
            take_profit_price=D("51000"), take_profit_source="last_price",
        ),
        liquidation_price=None,
        interval_ms=PARENT,
    )
    assert result.winner == "stop_loss"
    assert result.trigger_source == "mark_price"
    assert result.trigger_price == D("49000")


def test_returns_no_trigger_when_all_levels_remain_untouched():
    result = arbitrate_intrabar_events(
        side="LONG",
        market_bar=row(0),
        protective=protective(),
        liquidation_price=D("45000"),
        interval_ms=PARENT,
    )
    assert result.winner is None
    assert result.resolution == "no_trigger"
    assert result.simultaneous_events == ()



def test_arbitrator_rejects_protective_levels_in_wrong_position_order():
    with pytest.raises(ValueError, match="LONG Stop Loss must be below"):
        arbitrate_intrabar_events(
            side="LONG",
            market_bar=row(0),
            protective=ProtectiveExitConfig(
                stop_loss_price=D("51000"), stop_loss_source="last_price",
                take_profit_price=D("50000"), take_profit_source="last_price",
            ),
            liquidation_price=None,
            interval_ms=PARENT,
        )
