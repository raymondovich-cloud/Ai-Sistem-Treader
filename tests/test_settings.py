from src.config.settings import Settings


def test_live_trading_is_disabled_by_default() -> None:
    settings = Settings(_env_file=None)
    assert settings.enable_live_trading is False
    assert settings.trading_mode == "signals"
    assert settings.bybit_base_url == "https://api.bybit.com"
