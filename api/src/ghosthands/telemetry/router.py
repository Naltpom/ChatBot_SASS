from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import app_user
from src.ghosthands.telemetry import service
from src.models.user import User
from src.services import memberships
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-telemetry"])
admin_router = APIRouter(prefix="/api/admin/music/telemetry", tags=["admin-ghosthands-telemetry"],
                         dependencies=[Depends(memberships.require_admin("music"))])
limiter = RateLimiter("rl:ghtelemetry:", 120, 3600)


@router.post("/telemetry", status_code=204)
async def receive(body: service.BatchIn, user: Optional[User] = Depends(app_user), db: AsyncSession = Depends(get_db)):
    if not await limiter.check(body.install_id):
        raise HTTPException(429, "too_many_requests")
    await service.record(db, body, user.id if user else None)
    return Response(status_code=204)


@admin_router.get("")
async def overview(days: int = Query(7, ge=1, le=90), db: AsyncSession = Depends(get_db)):
    return await service.summary(db, days)
