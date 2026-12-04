"""Application entry point. Live trading is intentionally not implemented."""

import asyncio

from src.config.settings import settings
from src.market_data.collector import collect_market_snapshot


def main() -> None:
    print("Crypto Futures Bot")
    print(f"Mode: {settings.trading_mode}")
    print(f"Live trading enabled: {settings.enable_live_trading}")
    print("Live order execution is disabled in this development version.")
    print()

    asyncio.run(collect_market_snapshot())


if __name__ == "__main__":
    main()
