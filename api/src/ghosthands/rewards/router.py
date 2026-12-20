from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import require_app_user
from src.ghosthands.rewards import service
from src.ghosthands.social.models import GhProfile
from src.models.user import User
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/music/app/rewards", tags=["ghosthands-rewards"])
limiter = RateLimiter("rl:ghrewards:", 60, 3600)


class RingIn(BaseModel):
    ring: Optional[Literal[service.RINGS]] = None


async def _limited(user: User = Depends(require_app_user)) -> User:
    if not await limiter.check(f"u:{user.id}"):
        raise HTTPException(429, "too_many_requests")
    return user


@router.post("/freeze")
async def buy_freeze(user: User = Depends(_limited), db: AsyncSession = Depends(get_db)):
    try:
        await service.buy_freeze(db, user.id)
    except service.NotEnough:
        raise HTTPException(409, "not_enough_points")
    except ValueError:
        raise HTTPException(409, "freezes_full")
    return {"points": await service.balance(db, user.id), "freezes": await service.owned_freezes(db, user.id)}


@router.put("/ring")
async def set_ring(body: RingIn, user: User = Depends(_limited), db: AsyncSession = Depends(get_db)):
    profile = await db.get(GhProfile, user.id)
    if profile is None:
        raise HTTPException(409, "handle_required")
    try:
        await service.set_ring(db, profile, body.ring)
    except service.NotEnough:
        raise HTTPException(409, "not_enough_points")
    return {"points": await service.balance(db, user.id), "ring": body.ring,
            "rings": await service.bought_rings(db, user.id)}


@router.post("/moments/{moment_id}/seen", status_code=204)
async def moment_seen(moment_id: int, user: User = Depends(_limited), db: AsyncSession = Depends(get_db)):
    await service.seen(db, user.id, moment_id)
    return Response(status_code=204)
