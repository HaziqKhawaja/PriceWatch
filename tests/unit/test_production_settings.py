import pytest
from pydantic import ValidationError

from app.config import Settings
from app.main import _docs_kwargs

GOOD = {
    "APP_ENV": "production",
    "JWT_SECRET": "x" * 40,
    "COOKIE_SECURE": True,
    "ADMIN_PASSWORD": "a-long-admin-password",
    "DATABASE_URL": "postgresql+psycopg://u:s3cret@ep.neon.tech/db?sslmode=require",
    "SCRAPER_ALLOWED_HOSTS": "",
    "WEBHOOK_ALLOWED_HOSTS": "",
}


def make(**overrides) -> Settings:
    return Settings(_env_file=None, **{**GOOD, **overrides})


def test_valid_production_config():
    s = make()
    assert s.is_production


def test_development_skips_validation():
    s = Settings(_env_file=None, APP_ENV="development", JWT_SECRET="x", COOKIE_SECURE=False)
    assert not s.is_production


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"JWT_SECRET": "short"}, "JWT_SECRET"),
        ({"JWT_SECRET": "change-me"}, "JWT_SECRET"),
        ({"COOKIE_SECURE": False}, "COOKIE_SECURE"),
        ({"ADMIN_PASSWORD": "change-me"}, "ADMIN_PASSWORD"),
        ({"ADMIN_PASSWORD": "short"}, "ADMIN_PASSWORD"),
        ({"DATABASE_URL": "postgresql+psycopg://u:p@db:5432/x"}, "DATABASE_URL"),
        ({"DATABASE_URL": "postgresql+psycopg://u:pricewatch@h:5432/x"}, "DATABASE_URL"),
        ({"SCRAPER_ALLOWED_HOSTS": "a.mock"}, "SCRAPER_ALLOWED_HOSTS"),
        ({"WEBHOOK_ALLOWED_HOSTS": "localhost"}, "WEBHOOK_ALLOWED_HOSTS"),
    ],
)
def test_each_rule(overrides, fragment):
    with pytest.raises(ValidationError) as exc:
        make(**overrides)
    assert "Invalid production settings:" in str(exc.value)
    assert fragment in str(exc.value)


def test_unset_admin_password_is_fine():
    assert make(ADMIN_PASSWORD=None).is_production


def test_all_problems_listed_together():
    with pytest.raises(ValidationError) as exc:
        make(
            JWT_SECRET="change-me",
            COOKIE_SECURE=False,
            ADMIN_PASSWORD="change-me",
            DATABASE_URL="postgresql+psycopg://pricewatch:pricewatch@db:5432/pricewatch",
            SCRAPER_ALLOWED_HOSTS="a.mock",
            WEBHOOK_ALLOWED_HOSTS="localhost",
        )
    msg = str(exc.value)
    for name in (
        "JWT_SECRET",
        "COOKIE_SECURE",
        "ADMIN_PASSWORD",
        "DATABASE_URL",
        "SCRAPER_ALLOWED_HOSTS",
        "WEBHOOK_ALLOWED_HOSTS",
    ):
        assert name in msg
    assert msg.count("\n- ") == 6


def test_logodev_requires_key_in_production():
    with pytest.raises(ValidationError) as exc:
        make(SITE_SUGGEST_PROVIDER="logodev")
    assert "SITE_SUGGEST_API_KEY" in str(exc.value)
    assert make(SITE_SUGGEST_PROVIDER="logodev", SITE_SUGGEST_API_KEY="sk_x").is_production


def test_logodev_without_key_outside_production_is_fine():
    s = Settings(_env_file=None, SITE_SUGGEST_PROVIDER="logodev")
    assert not s.is_production
    assert "sk_secret" not in repr(Settings(_env_file=None, SITE_SUGGEST_API_KEY="sk_secret"))


def test_docs_kwargs():
    assert _docs_kwargs(make()) == {"docs_url": None, "redoc_url": None, "openapi_url": None}
    assert _docs_kwargs(Settings(_env_file=None, APP_ENV="development")) == {}


@pytest.mark.parametrize(
    "raw",
    [
        "postgres://u:p@ep-x.neon.tech/db?sslmode=require",
        "postgresql://u:p@ep-x.neon.tech/db?sslmode=require",
        "postgresql+psycopg://u:p@ep-x.neon.tech/db?sslmode=require",
    ],
)
def test_database_url_uses_psycopg_driver(raw):
    s = Settings(_env_file=None, DATABASE_URL=raw, TEST_DATABASE_URL=raw)
    expected = "postgresql+psycopg://u:p@ep-x.neon.tech/db?sslmode=require"
    assert s.DATABASE_URL == expected
    assert s.TEST_DATABASE_URL == expected


EMAIL_GOOD = {
    "SMTP_HOST": "smtp.resend.com",
    "SMTP_FROM": "PriceWatch <alerts@example.com>",
    "APP_BASE_URL": "https://pricewatch.vercel.app/",
}


def test_email_disabled_by_default_and_skips_email_rules():
    s = make(SMTP_SECURITY="none", APP_BASE_URL="http://localhost:5173")
    assert not s.email_enabled


def test_valid_production_email_config_strips_slash():
    s = make(**EMAIL_GOOD)
    assert s.email_enabled
    assert s.APP_BASE_URL == "https://pricewatch.vercel.app"


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"SMTP_SECURITY": "none"}, "SMTP_SECURITY"),
        ({"APP_BASE_URL": "http://pricewatch.vercel.app"}, "APP_BASE_URL"),
        ({"APP_BASE_URL": "https://localhost:5173"}, "APP_BASE_URL"),
        ({"SMTP_FROM": "PriceWatch <alerts@localhost>"}, "SMTP_FROM"),
    ],
)
def test_each_email_rule(overrides, fragment):
    with pytest.raises(ValidationError) as exc:
        make(**{**EMAIL_GOOD, **overrides})
    assert fragment in str(exc.value)


def test_development_email_settings_are_not_validated():
    s = Settings(_env_file=None, SMTP_HOST="mailpit", SMTP_SECURITY="none")
    assert s.email_enabled
