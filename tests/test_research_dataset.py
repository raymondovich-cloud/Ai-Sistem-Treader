from pathlib import Path

import pytest

from src.backtesting.research_dataset import (
    EXPECTED_ARCHIVE_SHA256,
    load_frozen_research_dataset,
)


ARCHIVE = Path("research-results/inbox/BTCUSDT_historical_bundle 2.zip")
REFERENCE = Path(
    "research-results/reference-datasets/"
    "BTCUSDT_BYBIT_730D_2024-12-06_2026-12-06.v1.json"
)


def test_loads_exact_frozen_730_day_reference_bundle():
    if not ARCHIVE.exists() or not REFERENCE.exists():
        pytest.skip("committed frozen reference bundle is not present in this checkout")
    dataset = load_frozen_research_dataset(ARCHIVE, REFERENCE)
    assert dataset.archive_sha256 == EXPECTED_ARCHIVE_SHA256
    assert dataset.reference_id == "BYBIT_BTCUSDT_LINEAR_730D_2024-12-06_2026-12-06_V1"
    assert len(dataset.last_price_15m) == 70_080
    assert len(dataset.last_price_1h) == 17_520
    assert len(dataset.mark_price_15m) == 70_080
    assert len(dataset.mark_price_1h) == 17_520
    assert len(dataset.paired_15m) == 70_080
    assert len(dataset.funding_events) == 2_190
    assert len(dataset.risk_tiers) == 35
    assert dataset.instrument.symbol == "BTCUSDT"
    assert dataset.instrument.tick_size == __import__("decimal").Decimal("0.10")
    assert dataset.instrument.qty_step == __import__("decimal").Decimal("0.001")
    assert dataset.funding_events[0].mark_price == dataset.mark_price_15m[0].open
    assert len(dataset.candidate_universe_sha256) == 64


def test_rejects_non_reference_archive_hash(tmp_path):
    archive = tmp_path / "not-the-frozen-bundle.zip"
    archive.write_bytes(b"not a zip")
    with pytest.raises(ValueError, match="archive SHA-256"):
        load_frozen_research_dataset(archive, REFERENCE)
