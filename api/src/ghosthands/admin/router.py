"""Mode admin de l'app Ghost Hands : déverrouillage de l'appareil par le second facteur et compteurs des onglets. Les
listes et les actions sont celles de l'admin de music, que l'app appelle avec son jeton (`music_admin`)."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.time import utcnow
from src.ghosthands.core.auth import app_session, music_admin, require_app_admin
from src.ghosthands.feedback.models import GhFeedback
from src.ghosthands.social.models import GhReport, GhSanction
from src.ghosthands.social.moderation import reviews
from src.models.music import BETA_PENDING, MusicBetaSignup
from src.services import twofa_login as tl

router = APIRouter(prefix="/api/music/app/admin", tags=["ghosthands-admin"])


class UnlockIn(BaseModel):
    code: str = Field(..., max_length=40)
    kind: Literal["totp", "recovery"] = "totp"


@router.post("/unlock", status_code=204)
async def unlock(body: UnlockIn, request: Request, session=Depends(app_session), db: AsyncSession = Depends(get_db)):
    """Appareil ouvert sans second facteur : un code TOTP ou de secours le déverrouille pour le mode admin, tant qu'il
    reste connecté. Mêmes barrières que la connexion (limite par IP, essais comptés par appareil) ; trop d'échecs
    bloquent l'appareil le temps d'un challenge de connexion."""
    if session is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "sign_in_required")
    user, dev = session
    await require_app_admin(db, user, dev, mfa=False)
    if not user.totp_enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "twofa_setup_required")
    key = f"ghunlock:{dev.id}"
    try:
        await tl.enforce_verify(request, user.id, key)
    except HTTPException as e:
        raise HTTPException(e.status_code, "too_many_attempts" if e.status_code == 429 else "device_locked")
    if not tl.code_matches(user, body.code, body.kind):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "wrong_code")
    await tl.reset_counters(request, user.id, key)
    dev.mfa_at = utcnow()
    await db.commit()


def _count(model, *where):
    return select(func.count(model.id)).where(*where).scalar_subquery()


@router.get("/todo", dependencies=[Depends(music_admin)])
async def todo(db: AsyncSession = Depends(get_db)) -> dict:
    """Ce qui attend un admin, par onglet de l'app."""
    row = (await db.execute(select(
        _count(GhReport, GhReport.status == "open"), reviews.waiting_query().scalar_subquery(),
        _count(GhSanction, GhSanction.appeal_status == "pending"),
        _count(MusicBetaSignup, MusicBetaSignup.status == BETA_PENDING),
        _count(GhFeedback, GhFeedback.status == "new")))).one()
    return dict(zip(("reports", "checks", "appeals", "beta", "feedback"), (int(n or 0) for n in row)))
