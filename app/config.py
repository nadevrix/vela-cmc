from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CACHE_DIR = DATA_DIR / "cache"
STATIC_DIR = BASE_DIR / "static"


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    cmc_pro_api_key: str = ""
    cmc_base_url: str = "https://pro-api.coinmarketcap.com"

    ntfy_topic: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    app_host: str = "0.0.0.0"
    app_port: int = 8000

    # Background alert monitor (0 = off). Cooldown avoids repeating the same alert.
    alert_interval_minutes: int = 0
    alert_cooldown_hours: float = 6.0

    cache_ttl_listings_seconds: int = 120
    cache_ttl_historical_seconds: int = 3600
    cache_ttl_markets_seconds: int = 300
    cache_ttl_info_seconds: int = 86400
    cache_ttl_fear_greed_seconds: int = 1800

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def is_live_cmc(self) -> bool:
        return bool(self.cmc_pro_api_key and self.cmc_pro_api_key.strip())


def get_settings() -> Settings:
    """Load fresh settings so edits to .env take effect cleanly."""
    return Settings()
