from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.ads import service as ads
from src.ghosthands.catalog import today
from src.ghosthands.core.auth import app_user, entitlement
from src.models.music import MusicSheet
from src.models.user import User
from src.services import music_service as ms

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-catalog"])


async def _sheet(db: AsyncSession, sheet_id: int) -> MusicSheet:
    s = await db.get(MusicSheet, sheet_id)
    if s is None or not s.has_notes or not s.published:
        raise HTTPException(404, "not_found")
    return s


@router.get("/sheets/{sheet_id}/preview.mp3")
async def preview_audio(sheet_id: int, db: AsyncSession = Depends(get_db)):
    """Extrait du son de la vidéo, pour tous comme le catalogue."""
    path = ms.audio_path((await _sheet(db, sheet_id)).id, True)
    if not path.exists():
        raise HTTPException(404, "not_found")
    return FileResponse(path, media_type="audio/mpeg", headers={"Cache-Control": "public, max-age=3600"})


@router.get("/sheets/{sheet_id}/audio.mp3")
async def full_audio(sheet_id: int, user: Optional[User] = Depends(app_user), db: AsyncSession = Depends(get_db)):
    """Son complet de la vidéo : morceau libre, offert du jour ou ouvert par une pub, ou abonné (comme les notes
    complètes)."""
    s = await _sheet(db, sheet_id)
    if not (await today.is_open(db, s) or (await entitlement(db, user))["plan"] is not None
            or await ads.song_until(db, user, s.id) is not None):
        raise HTTPException(403, "plan_required")
    path = ms.audio_path(s.id)
    if not path.exists():
        raise HTTPException(404, "not_found")
    return FileResponse(path, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=3600"})
