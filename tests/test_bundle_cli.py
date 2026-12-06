from __future__ import annotations

import ast
from argparse import Namespace
from pathlib import Path

import pytest

from src.backtesting import bundle_cli


LEGACY_ENGINE_MODULE = "src.backtesting.engine"


def _imports_legacy_engine(source: str, *, module_package: str) -> bool:
    """Return whether static Python imports reference the legacy engine."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(
                alias.name == LEGACY_ENGINE_MODULE
                or alias.name.startswith(f"{LEGACY_ENGINE_MODULE}.")
                for alias in node.names
            ):
                return True
            continue

        if not isinstance(node, ast.ImportFrom):
            continue

        if node.level == 0:
            imported_module = node.module or ""
        else:
            package_parts = module_package.split(".") if module_package else []
            retained_parts = len(package_parts) - node.level + 1
            if retained_parts < 0:
                continue
            resolved_parts = package_parts[:retained_parts]
            if node.module:
                resolved_parts.extend(node.module.split("."))
            imported_module = ".".join(resolved_parts)

        if (
            imported_module == LEGACY_ENGINE_MODULE
            or imported_module.startswith(f"{LEGACY_ENGINE_MODULE}.")
        ):
            return True

        if imported_module == "src.backtesting" and any(
            alias.name == "engine" or alias.name.startswith("engine.")
            for alias in node.names
        ):
            return True

    return False


def test_legacy_engine_import_detector_covers_absolute_and_relative_forms():
    cases = (
        ("import src.backtesting.engine", "src.backtesting", True),
        ("import src.backtesting.engine as legacy", "tools", True),
        ("from src.backtesting.engine import run_backtest", "tools", True),
        ("from src.backtesting import engine", "tools", True),
        ("from .engine import run_backtest", "src.backtesting", True),
        ("from . import engine", "src.backtesting", True),
        ("from ..backtesting.engine import run_backtest", "src.market_data", True),
        ("from src.backtesting import lifecycle_simulation", "tools", False),
        ("import src.backtesting.lifecycle_simulation", "tools", False),
    )
    for source, package, expected in cases:
        assert _imports_legacy_engine(source, module_package=package) is expected


def test_disabled_bundle_cli_exposes_no_legacy_data_adapters():
    assert not hasattr(bundle_cli, "fetch_historical_funding_events")
    assert not hasattr(bundle_cli, "parse_dataset")


def test_legacy_bundle_execution_fails_closed():
    with pytest.raises(RuntimeError, match="Legacy six-dataset backtest is disabled"):
        bundle_cli.run_bundle(
            Namespace(
                share_url="https://invalid.example/share/test"
            )
        )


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


def test_runtime_source_and_tools_do_not_import_legacy_engine():
    repository_root = Path(__file__).resolve().parents[1]
    for directory in ("src", "tools"):
        for path in sorted((repository_root / directory).rglob("*.py")):
            if path == repository_root / "src" / "backtesting" / "engine.py":
                continue
            module_package = ".".join(path.relative_to(repository_root).parent.parts)
            source = path.read_text(encoding="utf-8")
            try:
                imports_legacy_engine = _imports_legacy_engine(
                    source, module_package=module_package
                )
            except SyntaxError as exc:
                pytest.fail(f"invalid Python source in {path}: {exc}")
            assert not imports_legacy_engine, f"legacy engine import remains in {path}"
