from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import app_user
from src.ghosthands.library import service
from src.models.user import User

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-library"])


@router.get("/library")
async def library(source: service.Source = "all", sort: service.Sort = "new", instrument: Optional[str] = Query(None, max_length=40),
                  level: list[int] = Query([], max_length=5), tempo: Optional[service.Tempo] = None,
                  style: Optional[service.Style] = None,
                  q: str = Query("", max_length=80), saved: bool = False, offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=50),
                  user: Optional[User] = Depends(app_user), db: AsyncSession = Depends(get_db)):
    levels = tuple(sorted({lv for lv in level if 1 <= lv <= 5}))
    return await service.listing(db, user, source, sort, instrument, levels, tempo, style, q, saved, offset, limit)
