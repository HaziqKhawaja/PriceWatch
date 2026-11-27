import pytest

from app.scrapers.registry import REGISTRY, get_scraper_by_key, get_scraper_for_url


@pytest.mark.parametrize(
    ("url", "key"),
    [
        ("http://shopalpha.mock:8080/items/1001", "shopalpha"),
        ("http://shopalpha.mock/items/1001", "shopalpha"),
        ("https://SHOPALPHA.mock:9999/items/1", "shopalpha"),
        ("http://betamart.mock:8080/items/1002", "betamart"),
        ("http://gammagoods.mock:8080/items/1003", "gammagoods"),
        ("https://www.bestbuy.com/site/mouse/6501234.p", "bestbuy"),
        ("https://bestbuy.com/site/mouse/6501234.p", "bestbuy"),
        ("https://www.amazon.com/dp/B000000000", "amazon"),
        ("https://smile.amazon.com/dp/B000000000", "amazon"),
        ("https://www.walmart.com/ip/x/1", "walmart"),
        ("https://www.target.com/p/x/-/A-1", "target"),
        ("https://WWW.Target.com/p/x", "target"),
    ],
)
def test_url_resolves(url, key):
    scraper = get_scraper_for_url(url)
    assert scraper is not None
    assert scraper.key == key


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/items/1",
        "http://notbestbuy.com/x",
        "http://bestbuy.com.evil.com/x",
        "http://amazon.co.uk/x",
        "http://shopalpha.mock.evil.com/",
        "not a url",
        "http://[bad/",
    ],
)
def test_unknown_url(url):
    assert get_scraper_for_url(url) is None


def test_by_key():
    assert get_scraper_by_key("betamart").key == "betamart"
    assert get_scraper_by_key("nope") is None


def test_registry_keys():
    assert set(REGISTRY) == {
        "shopalpha", "betamart", "gammagoods", "bestbuy", "amazon",
        "walmart", "target", "shopify", "generic",
    }  # fmt: skip
    assert all(REGISTRY[key].key == key for key in REGISTRY)


def test_domain_agnostic_strategies_never_match_a_url():
    assert get_scraper_for_url("http://store.example/products/x") is None
    assert REGISTRY["shopify"].domain is None
    assert REGISTRY["generic"].domain is None
