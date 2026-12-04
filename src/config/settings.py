"""Validated application settings."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    bitunix_base_url: str = "https://fapi.bitunix.com"
    trading_mode: str = "signals"
    enable_live_trading: bool = False
    log_level: str = "INFO"


settings = Settings()
