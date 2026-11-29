"""Company-name site suggestions (SPEC 19.11)."""

from typing import Literal

from pydantic import BaseModel

from app.schemas.product import ImageURL

SuggestProvider = Literal["none", "logodev"]


class SiteSuggestion(BaseModel):
    name: str
    domain: str
    url: str  # "https://<domain>/" (known retailers keep their own scheme/port, e.g. mocks)
    logo_url: ImageURL
    region: Literal["US", "CA"] | None
    source: Literal["known", "external"]


class SiteSuggestRead(BaseModel):
    suggestions: list[SiteSuggestion]
    # Which external provider is configured; the UI shows its attribution (e.g. Logo.dev).
    provider: SuggestProvider
