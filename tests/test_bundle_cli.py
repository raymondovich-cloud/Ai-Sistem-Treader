from __future__ import annotations

from argparse import Namespace

import pytest

from src.backtesting import bundle_cli


def test_disabled_bundle_cli_exposes_no_legacy_data_adapters():
    assert not hasattr(bundle_cli, "fetch_historical_funding_events")
    assert not hasattr(bundle_cli, "parse_dataset")


def test_legacy_bundle_execution_fails_closed():
    with pytest.raises(RuntimeError, match="Legacy six-dataset backtest is disabled"):
        bundle_cli.run_bundle(Namespace(share_url="https://invalid.example/share/test"))


def test_legacy_bundle_cli_entrypoint_fails_closed():
    with pytest.raises(SystemExit, match="Legacy six-dataset backtest is disabled"):
        bundle_cli.main()


def test_legacy_single_dataset_cli_entrypoint_fails_closed():
    from src.backtesting import cli

    with pytest.raises(SystemExit, match="Legacy backtest CLI is disabled"):
        cli.main()


def test_backtesting_package_root_does_not_export_legacy_engine_api():
    import src.backtesting as backtesting

    assert backtesting.__all__ == []
    assert not hasattr(backtesting, "BacktestConfig")
    assert not hasattr(backtesting, "BacktestResult")
    assert not hasattr(backtesting, "run_backtest")
