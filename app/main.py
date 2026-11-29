import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.routes import api_router
from app.config import Settings, get_settings
from app.db import get_db
from app.scheduler import shutdown_scheduler, start_scheduler
from app.services.auth import set_session_cookies
from app.services.site_suggest import RedactSuggestQuery

logger = logging.getLogger("pricewatch")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logging.basicConfig(
        level=settings.LOG_LEVEL.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("uvicorn.access").addFilter(RedactSuggestQuery())
    scheduler = start_scheduler()
    try:
        yield
    finally:
        shutdown_scheduler(scheduler)


def _docs_kwargs(settings: Settings) -> dict[str, str | None]:
    """Disable the interactive docs and schema routes in production."""
    if settings.is_production:
        return {"docs_url": None, "redoc_url": None, "openapi_url": None}
    return {}


app = FastAPI(title="PriceWatch", lifespan=lifespan, **_docs_kwargs(get_settings()))
app.include_router(api_router)


@app.middleware("http")
async def renew_session_cookies(request: Request, call_next):
    """Attach renewed session cookies recorded by get_current_user (works for streaming too)."""
    response = await call_next(request)
    token = getattr(request.state, "renewed_token", None)
    if token is not None:
        set_session_cookies(response, token, getattr(request.state, "renewed_csrf", None))
    return response


@app.get("/health")
def health(db: Annotated[Session, Depends(get_db)]) -> JSONResponse:
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.exception("Health check failed")
        return JSONResponse(status_code=503, content={"detail": "database unavailable"})
    return JSONResponse(content={"status": "ok"})
