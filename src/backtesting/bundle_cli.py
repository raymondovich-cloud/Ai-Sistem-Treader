"""Disabled legacy six-dataset backtest entry point.

The legacy bundle does not provide paired Last/Mark OHLC, explicit Funding
events, or complete instrument and Risk Limit metadata. It must not be used
for research until that data contract is implemented and independently tested.
"""

from argparse import Namespace


DISABLED_MESSAGE = (
    "Legacy six-dataset backtest is disabled: its Last-only bundle and "
    "minute Mark Price proxy do not satisfy the paired Last/Mark/Funding/"
    "instrument/risk data contract. Do not substitute Last for Mark."
)


def run_bundle(args: Namespace) -> dict:
    """Fail closed; retained only to provide a clear error to old callers."""
    raise RuntimeError(DISABLED_MESSAGE)


def main() -> None:
    raise SystemExit(DISABLED_MESSAGE)


if __name__ == "__main__":
    main()
