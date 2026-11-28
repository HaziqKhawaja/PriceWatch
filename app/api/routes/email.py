from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.api.deps import DbSession
from app.models import Watch
from app.services.tokens import InvalidToken, read_unsubscribe_token

router = APIRouter(prefix="/email", tags=["email"])


class UnsubscribeResult(BaseModel):
    product_title: str | None


# The body is deliberately not parsed: mail clients send the RFC 8058 one-click form
# (`List-Unsubscribe=One-Click`), and the token in the query is the credential.
@router.post("/unsubscribe", response_model=UnsubscribeResult)
def unsubscribe(token: str, db: DbSession) -> UnsubscribeResult:
    try:
        watch_id = read_unsubscribe_token(token)
    except InvalidToken:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="This unsubscribe link is invalid."
        ) from None
    watch = db.get(Watch, watch_id)
    if watch is None:
        return UnsubscribeResult(product_title=None)
    if watch.notify_by_email:
        watch.notify_by_email = False
        db.commit()
    return UnsubscribeResult(product_title=watch.product.title)
