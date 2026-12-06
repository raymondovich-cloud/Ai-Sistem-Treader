"""Deprecated legacy float-based backtest CLI.

The canonical execution/accounting path is the Decimal lifecycle runner.
This CLI is intentionally disabled until it can consume the complete paired
Last/Mark/Funding/instrument/risk data contract.
"""

DISABLED_MESSAGE = (
    "Legacy backtest CLI is disabled: it uses the float-based engine and "
    "does not satisfy the canonical paired Last/Mark/Funding/risk data contract. "
    "Use the registered Stage 9 Validation runners instead."
)


def main() -> None:
    raise SystemExit(DISABLED_MESSAGE)


if __name__ == "__main__":
    main()
