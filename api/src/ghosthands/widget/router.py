from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.widget import service

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-widget"])


@router.get("/widget/song")
async def song_of_the_day(response: Response, db: AsyncSession = Depends(get_db)):
    """Public : le widget l'appelle sans compte, app fermée."""
    response.headers["Cache-Control"] = "public, max-age=600"
    return {"song": await service.song_of_the_day(db)}
