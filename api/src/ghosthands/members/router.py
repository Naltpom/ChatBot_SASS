from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import require_app_user
from src.ghosthands.members import service
from src.models.user import User

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-members"])


@router.post("/member/seen", status_code=204)
async def member_seen(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    """L'annonce du numéro d'inscrit a été affichée : elle ne revient sur aucun appareil du compte."""
    await service.seen(db, user.id)
