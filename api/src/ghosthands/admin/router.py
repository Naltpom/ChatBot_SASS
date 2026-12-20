"""Mode admin de l'app Ghost Hands : déverrouillage de l'appareil par le second facteur et compteurs des onglets. Les
listes et les actions sont celles de l'admin de music, que l'app appelle avec son jeton (`music_admin`)."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.time import utcnow
from src.ghosthands.core.auth import app_session, music_admin
from src.ghosthands.social.models import GhReport, GhSanction
from src.ghosthands.social.moderation import reviews
from src.models.music import BETA_PENDING, MusicBetaSignup
from src.services import memberships, twofa_service as tf
from src.services import twofa_login as tl
from src.services.crypto import decrypt_secret

router = APIRouter(prefix="/api/music/app/admin", tags=["ghosthands-admin"])


class UnlockIn(BaseModel):
    code: str = Field(..., max_length=40)
    kind: Literal["totp", "recovery"] = "totp"


@router.post("/unlock", status_code=204)
async def unlock(body: UnlockIn, request: Request, session=Depends(app_session), db: AsyncSession = Depends(get_db)):
    """Appareil ouvert sans second facteur (avant le mode admin, ou par un lien du site) : un code TOTP ou de secours
    le déverrouille pour le mode admin, tant que l'appareil reste connecté."""
    if session is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "sign_in_required")
    user, dev = session
    if not await memberships.is_admin_db(db, user, "music"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "admin_required")
    await tl.throttle_management(request, user.id)
    if not user.totp_enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "twofa_setup_required")
    if body.kind == "totp":
        secret = decrypt_secret(user.totp_secret)
        ok = bool(secret) and tf.verify_totp(secret, body.code)
    else:
        ok, remaining = tf.consume_recovery_code(user.twofa_recovery, body.code)
        if ok:
            user.twofa_recovery = remaining
    if not ok:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "wrong_code")
    dev.mfa_at = utcnow()
    await db.commit()


async def _count(db: AsyncSession, stmt) -> int:
    return int(await db.scalar(stmt) or 0)


@router.get("/todo", dependencies=[Depends(music_admin)])
async def todo(db: AsyncSession = Depends(get_db)) -> dict:
    """Ce qui attend un admin, par onglet de l'app."""
    return {
        "reports": await _count(db, select(func.count(GhReport.id)).where(GhReport.status == "open")),
        "checks": await reviews.waiting_count(db),
        "appeals": await _count(db, select(func.count(GhSanction.id)).where(GhSanction.appeal_status == "pending")),
        "beta": await _count(db, select(func.count(MusicBetaSignup.id)).where(MusicBetaSignup.status == BETA_PENDING)),
    }
