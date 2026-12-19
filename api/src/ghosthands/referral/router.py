from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import require_app_user
from src.ghosthands.referral import service
from src.models.user import User
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-referral"])
limiter = RateLimiter("rl:ghreferral:", 10, 3600)


class RedeemIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=40)


@router.get("/referral")
async def referral(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    return await service.state(db, user)


@router.post("/referral")
async def redeem(body: RedeemIn, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    if not await limiter.check(f"u:{user.id}"):
        raise HTTPException(429, "too_many_requests")
    await service.redeem(db, user, body.code)
    return await service.state(db, user)
