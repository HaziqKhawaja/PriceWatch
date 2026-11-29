from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

DEFAULT_SMTP_FROM = "PriceWatch <alerts@localhost>"


class Settings(BaseSettings):
    # hide_input_in_errors: a failed validation must not echo secrets into logs.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    # "production" turns on startup validation and disables the API docs routes.
    APP_ENV: Literal["development", "production"] = "development"
    # When false, POST /auth/register returns 403.
    REGISTRATION_ENABLED: bool = True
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
    # (compose sets the four .mock aliases). Empty = no exemptions.
    SCRAPER_ALLOWED_HOSTS: str = ""
    # Largest image body the /images proxy will fetch and relay (SPEC 19.6).
    IMAGE_PROXY_MAX_BYTES: int = 5 * 1024 * 1024
    # Website product discovery (SPEC 19.7).
    DISCOVERY_BUDGET_SECONDS: int = 20
    DISCOVERY_MAX_ITEMS: int = 60
    DISCOVERY_CACHE_MINUTES: int = 15
    DISCOVERY_RATE_LIMIT_PER_HOUR: int = 10
    ROBOTS_CACHE_HOURS: int = 24
    BLOCK_COOLDOWN_DAYS: int = 7
    # Enables the Best Buy Products API strategy; empty = Best Buy URLs are rejected.
    BESTBUY_API_KEY: str = ""
    # Company-name site suggestions (SPEC 19.11). The key is a secret: never logged or repr'd.
    SITE_SUGGEST_PROVIDER: Literal["none", "logodev"] = "none"
    SITE_SUGGEST_API_KEY: str = Field(default="", repr=False)
    SITE_SUGGEST_RATE_LIMIT_PER_MINUTE: int = 60
    VARIANTS_RATE_LIMIT_PER_HOUR: int = 30
    SITE_SUGGEST_CACHE_HOURS: int = 24
    ADMIN_EMAIL: str | None = None
    ADMIN_PASSWORD: str | None = None
    LOG_LEVEL: str = "INFO"
    # Comma-separated hostnames exempt from the webhook private-address block
    # (e.g. "host.docker.internal" for local testing). Empty = no exemptions.
    WEBHOOK_ALLOWED_HOSTS: str = ""
    # Email alerts (SPEC 18). Empty SMTP_HOST disables email.
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_SECURITY: Literal["starttls", "ssl", "none"] = "starttls"
    SMTP_FROM: str = DEFAULT_SMTP_FROM
    SMTP_TIMEOUT_SECONDS: int = 10
    # Public origin of the web app, used to build links in emails.
    APP_BASE_URL: str = "http://localhost:5173"

    @field_validator("APP_BASE_URL")
    @classmethod
    def _strip_base_url_slash(cls, url: str) -> str:
        return url.strip().rstrip("/")

    @field_validator("DATABASE_URL", "TEST_DATABASE_URL")
    @classmethod
    def _use_psycopg_driver(cls, url: str) -> str:
        """Hosts like Neon hand out postgres:// or postgresql:// URLs, which SQLAlchemy
        maps to psycopg2 (not installed); point them at psycopg 3 instead."""
        for scheme in ("postgres://", "postgresql://"):
            if url.startswith(scheme):
                return "postgresql+psycopg://" + url[len(scheme) :]
        return url

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def email_enabled(self) -> bool:
        return bool(self.SMTP_HOST.strip())

    @model_validator(mode="after")
    def _validate_production(self) -> "Settings":
        if not self.is_production:
            return self
        problems: list[str] = []
        if len(self.JWT_SECRET) < 32 or self.JWT_SECRET in {"dev-insecure-secret", "change-me"}:
            problems.append("JWT_SECRET must be at least 32 characters and not a default value")
        if self.COOKIE_SECURE is not True:
            problems.append("COOKIE_SECURE must be true")
        admin_pw = self.ADMIN_PASSWORD
        if admin_pw and (admin_pw == "change-me" or len(admin_pw) < 12):
            problems.append("ADMIN_PASSWORD must be at least 12 characters and not 'change-me'")
        url = make_url(self.DATABASE_URL)
        if url.host == "db" or url.password == "pricewatch":
            problems.append("DATABASE_URL must not be the compose default (host db, pw pricewatch)")
        if self.scraper_allowed_hosts:
            problems.append("SCRAPER_ALLOWED_HOSTS must be empty in production")
        if self.webhook_allowed_hosts:
            problems.append("WEBHOOK_ALLOWED_HOSTS must be empty in production")
        if self.SITE_SUGGEST_PROVIDER == "logodev" and not self.SITE_SUGGEST_API_KEY.strip():
            problems.append("SITE_SUGGEST_API_KEY must be set when SITE_SUGGEST_PROVIDER=logodev")
        if self.email_enabled:
            if self.SMTP_SECURITY == "none":
                problems.append("SMTP_SECURITY must not be 'none' in production")
            base = urlparse(self.APP_BASE_URL)
            if base.scheme != "https" or base.hostname in {None, "localhost", "127.0.0.1", "::1"}:
                problems.append("APP_BASE_URL must be an https:// URL and not localhost")
            if self.SMTP_FROM == DEFAULT_SMTP_FROM:
                problems.append("SMTP_FROM must not be the default")
        if problems:
            raise ValueError("Invalid production settings:\n- " + "\n- ".join(problems))
        return self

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
