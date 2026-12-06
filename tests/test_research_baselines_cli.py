from decimal import Decimal
import json

from src.backtesting.research_baselines_cli import build_control_report

D = Decimal


def test_control_report_is_reproducible_for_fixed_inputs(tmp_path):
    archive = tmp_path / "not-used-until-loader"
    reference = tmp_path / "reference.json"
    # The report builder loads the canonical archive and record; this test is
    # integration-gated by the committed fixture test in test_research_dataset.
    # It validates the stable report serializer using a real frozen dataset.
    from pathlib import Path

    frozen_archive = Path("research-results/inbox/BTCUSDT_historical_bundle 2.zip")
    frozen_reference = Path(
        "research-results/reference-datasets/"
        "BTCUSDT_BYBIT_730D_2024-12-06_2026-12-06.v1.json"
    )
    if not frozen_archive.exists() or not frozen_reference.exists():
        import pytest
        pytest.skip("committed frozen reference bundle is not present")
    first = build_control_report(
        archive_path=frozen_archive,
        reference_path=frozen_reference,
        code_revision="a" * 40,
    )
    second = build_control_report(
        archive_path=frozen_archive,
        reference_path=frozen_reference,
        code_revision="a" * 40,
    )
    assert first == second
    assert first["status"] == "PARTIAL_CONTROLS_COMPLETE_RANDOM_ENTRY_PENDING"
    assert first["controls"]["NO_TRADE"]["net_return"] == "0"
    assert first["controls"]["BUY_AND_HOLD"]["completed_trades"] == 1
    assert first["random_entry"]["status"] == "NOT_RUN"
    json.dumps(first)
