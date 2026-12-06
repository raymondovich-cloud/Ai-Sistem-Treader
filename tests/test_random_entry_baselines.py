from decimal import Decimal

from src.backtesting.bybit_market_data import InstrumentMetadata, MarkPriceBar, RiskLimitTier
from src.backtesting.partial_fills import ExecutionMarketBar, LastPriceExecutionBar
from src.backtesting.research_dataset import FrozenResearchDataset
from src.backtesting.random_entry_baselines import run_random_entry_control

D = Decimal
INTERVAL = 900_000


def _instrument():
    return InstrumentMetadata(
        symbol="BTCUSDT", contract_type="LinearPerpetual", status="Trading",
        base_coin="BTC", quote_coin="USDT", settle_coin="USDT",
        min_price=D("0.1"), max_price=D("1999999.8"), tick_size=D("0.1"),
        min_order_qty=D("0.001"), max_order_qty=D("1500"),
        max_market_order_qty=D("150"), qty_step=D("0.001"),
        min_notional_value=D("5"), min_leverage=D("1"), max_leverage=D("150"),
        leverage_step=D("0.01"), funding_interval_minutes=480,
        upper_funding_rate=D("0.00333"), lower_funding_rate=D("-0.00333"),
        unified_margin_trade=True, exchange_time_ms=1,
    )


def _dataset(*, bars=5, funding=(), start_timestamp_ms=0):
    paired = []
    last = []
    marks = []
    for index in range(bars):
        timestamp = start_timestamp_ms + index * INTERVAL
        last_bar = LastPriceExecutionBar(
            timestamp, "BTCUSDT", D("50000"), D("50100"), D("49900"),
            D("50000"), D("100"), D("5000000"),
        )
        mark_bar = MarkPriceBar(
            timestamp, D("50000"), D("50100"), D("49900"), D("50000")
        )
        paired.append(ExecutionMarketBar(last_bar, mark_bar))
        marks.append(mark_bar)
    candidate_hash = __import__("hashlib").sha256(
        b"".join(row.last_price.timestamp_ms.to_bytes(8, "big") for row in paired[:-1])
    ).hexdigest()
    return FrozenResearchDataset(
        reference_id="TEST_REFERENCE",
        archive_sha256="a" * 64,
        bundle_manifest_sha256="b" * 64,
        start_time_ms=start_timestamp_ms,
        end_time_ms_exclusive=start_timestamp_ms + bars * INTERVAL,
        last_price_15m=(),
        last_price_1h=(),
        mark_price_15m=tuple(marks),
        mark_price_1h=(),
        paired_15m=tuple(paired),
        funding_events=tuple(funding),
        instrument=_instrument(),
        risk_tiers=(
            RiskLimitTier(1, D("300000"), D("0.0033"), D("0.0066"),
                          D("0"), D("150"), True),
        ),
        instrument_snapshot_retrieved_at="2026-12-06T00:00:00Z",
        risk_limit_snapshot_retrieved_at="2026-12-06T00:00:00Z",
        candidate_universe_sha256=candidate_hash,
    )


def test_random_entry_control_is_reproducible_and_runs_all_requested_paths():
    dataset = _dataset()
    first = run_random_entry_control(
        dataset, code_revision="test-revision", path_count=5, master_seed=20261206,
        sample_size_per_path=4,
    )
    second = run_random_entry_control(
        dataset, code_revision="test-revision", path_count=5, master_seed=20261206,
        sample_size_per_path=4,
    )
    assert first == second
    assert first["status"] == "COMPLETED"
    assert first["aggregates"]["paths_requested"] == 5
    assert first["aggregates"]["paths_completed"] == 5
    assert first["aggregates"]["paths_failed"] == 0
    assert all(path["status"] == "completed" for path in first["paths"])
    assert all(path["metrics"]["open_at_end"] == 0 for path in first["paths"])


def test_random_entry_allows_funding_first_at_candidate_entry_boundary():
    from src.backtesting.ledger import FundingSettlementEvent

    dataset = _dataset(funding=(
        FundingSettlementEvent("funding-at-entry", INTERVAL, D("0.001"), D("50000")),
    ))
    result = run_random_entry_control(
        dataset, code_revision="test-revision", path_count=1, master_seed=7,
        sample_size_per_path=4,
    )
    path = result["paths"][0]
    assert path["status"] == "completed"
    assert path["candidate_decisions"][0]["signal_timestamp_ms"] == 0
    assert path["candidate_decisions"][0]["decision"] == "accepted"
    assert path["trades"][0]["funding_event_ids"] == ["funding-at-entry"]
    assert D(path["trades"][0]["funding_cashflow"]) == D("0")
    assert path["metrics"]["accepted_entries"] == 1


def test_random_entry_rejects_non_positive_path_count():
    import pytest

    with pytest.raises(ValueError, match="path_count must be a positive integer"):
        run_random_entry_control(_dataset(), code_revision="test", path_count=0)



def test_random_entry_rejects_sample_size_larger_than_candidate_universe():
    import pytest
    with pytest.raises(ValueError, match="sample_size cannot exceed"):
        run_random_entry_control(
            _dataset(bars=5),
            code_revision="test",
            path_count=1,
            sample_size_per_path=1000,
        )



def test_random_entry_maps_epoch_timestamps_relative_to_dataset_start():
    start = 1_733_443_200_000
    dataset = _dataset(bars=5, start_timestamp_ms=start)
    result = run_random_entry_control(
        dataset,
        code_revision="test-revision",
        path_count=2,
        master_seed=20261206,
        sample_size_per_path=4,
    )
    assert result["status"] == "COMPLETED"
    assert all(path["status"] == "completed" for path in result["paths"])
    assert all(
        path["selected_timestamps_ms"][0] >= start
        for path in result["paths"]
    )



def test_max_drawdown_duration_measures_peak_to_recovery_or_latest_point():
    from src.backtesting.random_entry_baselines import _max_drawdown_duration_ms

    assert _max_drawdown_duration_ms((
        (0, D("100")), (10, D("90")), (20, D("100")), (30, D("95")),
    )) == 20
    assert _max_drawdown_duration_ms(((0, D("100")), (30, D("90")))) == 30
    assert _max_drawdown_duration_ms(((0, D("100")), (10, D("101")), (20, D("102")))) == 0
