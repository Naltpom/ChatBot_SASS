"""Avis lus par un agent avec la clé de service de music ; sa seule écriture est une réponse, comme celle d'un admin."""
import hmac
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import bearer_scheme
from src.ghosthands.feedback import service
from src.ghosthands.feedback.models import GhFeedbackImage
from src.services.rate_limit import RateLimiter

reply_limiter = RateLimiter("rl:ghfeedback-service:", 10, 3600)


def _require_service(credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme)) -> None:
    token = settings.MUSIC_INGEST_TOKEN
    if not token:
        raise HTTPException(503, "not_configured")
    if credentials is None or not hmac.compare_digest(credentials.credentials.encode(), token.encode()):
        raise HTTPException(401, "bad_token")


router = APIRouter(prefix="/api/music/service/feedback", tags=["ghosthands-feedback"],
                   dependencies=[Depends(_require_service)])


def _anonymous(item: dict) -> dict:
    """L'auteur n'est connu que par son pseudo et son numéro de compte."""
    return {k: v for k, v in item.items() if k != "name"}


@router.get("")
async def list_feedback(status: service.Status = "new", offset: int = Query(0, ge=0), db: AsyncSession = Depends(get_db)):
    page = await service.page(db, status, offset)
    return {**page, "items": [_anonymous(item) for item in page["items"]]}


@router.post("/{feedback_id}/reply")
async def reply(feedback_id: int, body: service.MessageIn, background: BackgroundTasks, db: AsyncSession = Depends(get_db)):
    if not await reply_limiter.check("all"):
        raise HTTPException(429, "too_many_requests")
    return _anonymous(await service.answer(db, background, feedback_id, service.ReplyIn(reply=body.body)))


@router.get("/{feedback_id}/image")
async def image(feedback_id: int, db: AsyncSession = Depends(get_db)):
    row = await db.get(GhFeedbackImage, feedback_id)
    if row is None:
        raise HTTPException(404, "not_found")
    return Response(row.jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
