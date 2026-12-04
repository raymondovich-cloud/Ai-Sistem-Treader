"""Application entry point. Live trading is intentionally not implemented."""

from src.config.settings import settings


def main() -> None:
    print("Crypto Futures Bot")
    print(f"Mode: {settings.trading_mode}")
    print(f"Live trading enabled: {settings.enable_live_trading}")
    print("Live order execution is disabled in this development version.")


if __name__ == "__main__":
    main()
