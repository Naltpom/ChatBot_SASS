from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import music_admin
from src.ghosthands.insights import service
from src.models.user import User

router = APIRouter(prefix="/api/admin/music/insights", tags=["admin-ghosthands-insights"],
                   dependencies=[Depends(music_admin)])


@router.get("")
async def overview(scope: service.Scope = "beta", days: int = Query(7, ge=1, le=90), db: AsyncSession = Depends(get_db)):
    return await service.overview(db, scope, days)


@router.get("/members/{user_id}")
async def member(user_id: int, db: AsyncSession = Depends(get_db)):
    if await db.get(User, user_id) is None:
        raise HTTPException(404, "not_found")
    return await service.member(db, user_id)
