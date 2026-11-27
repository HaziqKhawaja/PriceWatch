import pytest
from pydantic import ValidationError

from app.schemas.admin import RetailerCreate
from app.schemas.product import ProductCreate


@pytest.mark.parametrize("url", ["http://[::1/x", "ftp://shopalpha.mock/x", "http:///nohost"])
def test_product_create_defers_url_checks_to_service(url):
    # Reported as invalid_url by the add-product service (spec 16.7), not as a 422.
    assert ProductCreate(url=url).url == url


def test_product_create_rejects_oversized_url():
    with pytest.raises(ValidationError):
        ProductCreate(url="http://a.example/" + "x" * 2100)


@pytest.mark.parametrize("domain", ["-bad.mock", "bad..mock", "bad_domain.mock", ""])
def test_retailer_domain_rejects_invalid(domain):
    with pytest.raises(ValidationError):
        RetailerCreate(name="X", domain=domain, scraper_key="shopalpha")
