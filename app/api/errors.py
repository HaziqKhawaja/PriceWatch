import math

from fastapi import HTTPException

from app.services.products import AddProductError


def http_error(exc: AddProductError) -> HTTPException:
    """Coded errors use the {code, message} detail shape (spec 16.7); 429 adds Retry-After."""
    headers = None
    if exc.retry_after is not None:
        headers = {"Retry-After": str(math.ceil(exc.retry_after))}
    return HTTPException(
        status_code=exc.status,
        detail={"code": exc.code, "message": exc.message},
        headers=headers,
    )
