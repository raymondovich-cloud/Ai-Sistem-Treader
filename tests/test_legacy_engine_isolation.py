"""Architecture guard: production code must not depend on the legacy float engine."""
from __future__ import annotations

import ast
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
BACKTESTING_ROOT = REPOSITORY_ROOT / "src" / "backtesting"


def _imports_legacy_engine(source: str, *, path: Path) -> bool:
    tree = ast.parse(source, filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(
                alias.name == "src.backtesting.engine"
                or alias.name.startswith("src.backtesting.engine.")
                for alias in node.names
            ):
                return True
        elif isinstance(node, ast.ImportFrom):
            if node.module == "src.backtesting.engine":
                return True
            if node.module == "src.backtesting" and any(
                alias.name == "engine" for alias in node.names
            ):
                return True
            if (
                path.parent == BACKTESTING_ROOT
                and node.level == 1
                and node.module in (None, "engine")
                and any(alias.name == "engine" for alias in node.names)
            ):
                return True
    return False


def test_production_backtesting_modules_do_not_import_legacy_float_engine():
    violations: list[str] = []
    for path in sorted(BACKTESTING_ROOT.rglob("*.py")):
        if path.name == "engine.py":
            continue
        if _imports_legacy_engine(path.read_text(encoding="utf-8"), path=path):
            violations.append(path.relative_to(REPOSITORY_ROOT).as_posix())

    assert violations == [], (
        "Production backtesting modules must use the Decimal lifecycle; "
        "legacy engine imports are allowed only in compatibility tests. "
        f"Found: {violations}"
    )
