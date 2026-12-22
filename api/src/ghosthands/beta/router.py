from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.beta import service
from src.ghosthands.core.auth import music_admin

admin_router = APIRouter(prefix="/api/admin/music/beta", tags=["admin-ghosthands-beta"],
                         dependencies=[Depends(music_admin)])


@admin_router.get("/move")
async def move_plan(db: AsyncSession = Depends(get_db)):
    """Testeurs du test interne pas encore prévenus du test fermé (envoi au prochain passage) et exemple d'e-mail."""
    return await service.move_plan(db)
