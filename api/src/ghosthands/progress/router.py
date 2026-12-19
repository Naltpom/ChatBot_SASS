from datetime import date
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import app_session, require_app_user
from src.ghosthands.progress import service
from src.ghosthands.referral import service as referral
from src.models.user import User
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-progress"])
limiter = RateLimiter("rl:ghpractice:", 240, 3600)


@router.post("/practice", status_code=204)
async def practice(body: service.SessionIn, background: BackgroundTasks, session=Depends(app_session),
                   db: AsyncSession = Depends(get_db)):
    if session is None:
        raise HTTPException(401, "sign_in_required")
    user, dev = session
    if not service.plausible(body.day):
        raise HTTPException(422, "bad_day")
    if not await limiter.check(f"u:{user.id}"):
        raise HTTPException(429, "too_many_requests")
    seconds = await service.credited(db, user.id, body.seconds, dev.created_at)
    if await service.record(db, user.id, body.model_copy(update={"seconds": seconds})) >= service.STREAK_SECONDS:
        await referral.after_practice(db, background, user.id)
    return Response(status_code=204)


@router.get("/progress")
async def progress(day: Optional[date] = Query(None), user: User = Depends(require_app_user),
                   db: AsyncSession = Depends(get_db)):
    today = day if day is not None and service.plausible(day) else service.server_day()
    return await service.summary(db, user.id, today)
