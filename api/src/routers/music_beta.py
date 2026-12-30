"""Demande d'accès à la bêta de l'app Ghost Hands (music.chapote.fr/beta), pour un compte connecté."""
from typing import Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import get_current_user
from src.ghosthands.beta import service as beta, testers, texts
from src.ghosthands.notify import service as gh_notify
from src.models.music import BETA_PENDING, MusicBetaSignup
from src.models.user import User
from src.services.rate_limit import RateLimiter
from src.services.user_apps import client_ip, record_app

router = APIRouter(prefix="/api/music/beta", tags=["music-beta"])

GOOGLE_DOMAINS = ("gmail.com", "googlemail.com")
join_limiter = RateLimiter("rl:ghbeta:", 10, 3600)
ip_limiter = RateLimiter("rl:ghbetaip:", 30, 3600)
LANGS = ("en", "fr", "es", "ru")


class BetaIn(BaseModel):
    platform: Literal["android", "ios"]
    play_email: Optional[EmailStr] = None
    lang: str = "en"


def _suggested_play_email(user: User) -> Optional[str]:
    """Un compte Google (connexion Google ou adresse Gmail) est très probablement celui du Play Store du téléphone."""
    email = (user.email or "").lower()
    if user.auth_source == "google" or email.rsplit("@", 1)[-1] in GOOGLE_DOMAINS:
        return email
    return None


def _out(user: User, s: Optional[MusicBetaSignup]) -> dict:
    return {
        "signup": None if s is None else {
            "platform": s.platform, "play_email": s.play_email, "status": s.status,
            "created_at": s.created_at.isoformat() + "Z",
        },
        "suggested_play_email": _suggested_play_email(user),
        "play_url": texts.play_link(),
        "group_url": texts.group_link(),
    }


async def _mine(db: AsyncSession, user: User) -> Optional[MusicBetaSignup]:
    return (await db.execute(select(MusicBetaSignup).where(MusicBetaSignup.user_id == user.id))).scalar_one_or_none()


@router.get("")
async def get_beta(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    return _out(user, await _mine(db, user))


@router.post("")
async def join_beta(body: BetaIn, request: Request, background: BackgroundTasks, db: AsyncSession = Depends(get_db),
                    user: User = Depends(get_current_user)):
    play_email = str(body.play_email).strip().lower() if body.platform == "android" and body.play_email else None
    if body.platform == "android" and not play_email:
        raise HTTPException(422, {"code": "play_email_required", "message": "Google Play e-mail required."})
    if not (await join_limiter.check(f"u:{user.id}") and await ip_limiter.check(client_ip(request))):
        raise HTTPException(429, "Too many attempts: try again in an hour.")
    s = await _mine(db, user)
    new = s is None
    if new:
        s = await beta.join(db, user.id)
    elif (s.platform, s.play_email) != (body.platform, play_email):
        s.tester_added_at = None
        if body.platform == "android" and texts.group_link() is None:
            s.status = BETA_PENDING   # accès donné adresse par adresse : la nouvelle n'est pas encore testeuse
    s.platform = body.platform
    s.play_email = play_email
    s.lang = body.lang if body.lang in LANGS else "en"
    await record_app(db, user, "music")
    await db.commit()
    await db.refresh(s)
    if new:
        await gh_notify.plan_changed(db, background, user.id)
    if s.platform == "android" and s.tester_added_at is None:
        background.add_task(testers.add_soon, s.id)
    if s.notified_at is None and (s.platform == "ios" or settings.GH_PLAY_TRACK == "alpha"):
        background.add_task(beta.welcome_soon, s.id)
    return _out(user, s)


@router.delete("")
async def leave_beta(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    signup = await _mine(db, user)
    if signup is not None:
        await beta.leave(db, signup)
        await db.commit()
    return _out(user, None)
