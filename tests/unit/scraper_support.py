"""Helpers shared by the real-retailer scraper tests."""

from pathlib import Path

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def real_html(name: str) -> str:
    return (FIXTURES / "html" / "real" / name).read_text()


def json_fixture(name: str) -> str:
    return (FIXTURES / "json" / name).read_text()


def ld(payload: str) -> str:
    return f'<script type="application/ld+json">{payload}</script>'


def product_ld(offers: str, extra: str = '"name": "Thing"') -> str:
    return ld(f'{{"@type": "Product", {extra}, "offers": {offers}}}')
