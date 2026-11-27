from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str = "postgresql+psycopg://pricewatch:pricewatch@db:5432/pricewatch"
    TEST_DATABASE_URL: str = (
        "postgresql+psycopg://pricewatch:pricewatch@db-test:5432/pricewatch_test"
    )
    # Insecure development default; must be overridden outside local dev.
    JWT_SECRET: str = "dev-insecure-secret"
    JWT_EXPIRE_MINUTES: int = 60
    # Adds the Secure flag to session cookies; must be true behind HTTPS.
    COOKIE_SECURE: bool = False
    # Absolute session lifetime; sliding renewal stops after this.
    SESSION_MAX_HOURS: int = 168
    SCRAPE_INTERVAL_MINUTES: int = 360
    SCRAPE_JITTER_PERCENT: int = 10
    SCHEDULER_TICK_MINUTES: int = 15
    SCHEDULER_ENABLED: bool = True
    SCRAPER_TIMEOUT_SECONDS: int = 10
    SCRAPER_MAX_RETRIES: int = 3
    SCRAPER_USER_AGENT: str = (
        "PriceWatch/1.0 (+https://github.com/HaziqKhawaja/PriceWatch/blob/main/docs/bot.md)"
    )
    SCRAPER_MAX_BYTES: int = 5 * 1024 * 1024
    # Comma-separated hostnames exempt from the scraper's private-address block
    # (compose sets the three .mock aliases). Empty = no exemptions.
    SCRAPER_ALLOWED_HOSTS: str = ""
    ROBOTS_CACHE_HOURS: int = 24
    BLOCK_COOLDOWN_DAYS: int = 7
    # Enables the Best Buy Products API strategy; empty = Best Buy URLs are rejected.
    BESTBUY_API_KEY: str = ""
    ADMIN_EMAIL: str | None = None
    ADMIN_PASSWORD: str | None = None
    LOG_LEVEL: str = "INFO"
    # Comma-separated hostnames exempt from the webhook private-address block
    # (e.g. "host.docker.internal" for local testing). Empty = no exemptions.
    WEBHOOK_ALLOWED_HOSTS: str = ""

    @property
    def webhook_allowed_hosts(self) -> frozenset[str]:
        return _host_set(self.WEBHOOK_ALLOWED_HOSTS)

    @property
    def scraper_allowed_hosts(self) -> frozenset[str]:
        return _host_set(self.SCRAPER_ALLOWED_HOSTS)


def _host_set(raw: str) -> frozenset[str]:
    hosts = (h.strip().lower().rstrip(".") for h in raw.split(","))
    return frozenset(h for h in hosts if h)


@lru_cache
def get_settings() -> Settings:
    return Settings()
