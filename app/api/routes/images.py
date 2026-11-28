from fastapi import APIRouter, HTTPException, Response, status

from app.services.images import ImageFetchError, fetch_image
from app.services.tokens import InvalidToken, read_image_token

router = APIRouter(prefix="/images", tags=["images"])

IMAGE_HEADERS = {
    "Cache-Control": "public, max-age=86400, immutable",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; sandbox",
    "Content-Disposition": "inline",
}


# Public on purpose: <img> loads carry no auth or CSRF header, and the signature is the
# credential. Only URLs the server itself signed can be fetched.
@router.get("/{token}", responses={200: {"content": {"image/*": {}}}})
def get_image(token: str) -> Response:
    try:
        url = read_image_token(token)
    except InvalidToken:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found") from None
    try:
        image = fetch_image(url)
    except ImageFetchError:
        return Response(status_code=status.HTTP_502_BAD_GATEWAY)
    return Response(content=image.body, media_type=image.content_type, headers=IMAGE_HEADERS)
