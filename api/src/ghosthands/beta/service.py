"""E-mails de la bêta de l'app : brouillon personnalisé relu par un admin, envoi unique, relance automatique 7 jours
après si la personne ne s'est toujours pas connectée à l'app sur sa plateforme."""
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.ghosthands.beta import testers, texts
from src.ghosthands.social.models import GhProfile
from src.models.music import BETA_INVITED, MusicAppDevice, MusicBetaSignup, MusicProGift
from src.models.user import User
from src.services.email_service import send_email
from src.services.rate_limit import SingleUseTokens

logger = logging.getLogger(__name__)
REMIND_AFTER = timedelta(days=7)
TICK_SECONDS = 3600
_tick_lock = SingleUseTokens("rl:ghbetatick:", TICK_SECONDS - 5)
_task: Optional[asyncio.Task] = None


async def connected(db: AsyncSession, signups: list[MusicBetaSignup]) -> set[int]:
    """Inscriptions dont le compte a déjà relié un téléphone de leur plateforme à l'app. Un appareil sans plateforme
    connue compte comme connecté : mieux vaut ne pas relancer à tort."""
    if not signups:
        return set()
    rows = (await db.execute(select(MusicAppDevice.user_id, MusicAppDevice.platform)
                             .where(MusicAppDevice.user_id.in_({b.user_id for b in signups})))).all()
    seen = {(u, p) for u, p in rows}
    return {b.id for b in signups if (b.user_id, b.platform) in seen or (b.user_id, None) in seen}


async def offer_creator(db: AsyncSession, user_id: int) -> None:
    """Chaque inscrit de la bêta a le forfait Créateur offert, sans date de fin (retirable dans l'admin)."""
    gift = await db.get(MusicProGift, user_id)
    if gift is None:
        db.add(MusicProGift(user_id=user_id, plan="creator", ends_at=None))
    else:
        gift.plan, gift.ends_at = "creator", None


def blocker(b: MusicBetaSignup, is_connected: bool) -> Optional[str]:
    if b.notified_at is not None:
        return "already_sent"
    if is_connected:
        return "connected"
    if b.platform == "android" and b.status != BETA_INVITED:
        return "not_invited"
    return None


def recipient(b: MusicBetaSignup, u: User) -> str:
    return (b.play_email if b.platform == "android" and b.play_email else u.email) or ""


async def _name(db: AsyncSession, u: User) -> str:
    handle = (await db.execute(select(GhProfile.handle).where(GhProfile.user_id == u.id))).scalar_one_or_none()
    return f"@{handle}" if handle else (u.name or "").split(" ")[0]


async def draft(db: AsyncSession, b: MusicBetaSignup, u: User, kind: str = "notify") -> dict:
    subject, text = texts.build(kind, b.platform, b.lang, await _name(db, u), recipient(b, u))
    return {"to": recipient(b, u), "subject": subject, "text": text}


async def _send(to: str, subject: str, text: str) -> bool:
    return await send_email([to], subject, text, reply_to=settings.MUSIC_REPLY_TO, from_addr=settings.MUSIC_EMAIL_FROM)


async def notify(db: AsyncSession, b: MusicBetaSignup, u: User, subject: str, text: str) -> bool:
    if not await _send(recipient(b, u), subject, text):
        return False
    b.notified_at = utcnow()
    await db.commit()
    return True


async def welcome(db: AsyncSession, only: Optional[int] = None) -> int:
    """Test fermé ouvert : un inscrit Android a accès dès qu'il est dans le groupe public (lui-même, ou par le groupe
    rempli par l'API), il est donc invité et reçoit tout de suite l'e-mail, sans passer par l'admin. Rattrape aussi les
    inscrits d'avant la bascule."""
    if settings.GH_PLAY_TRACK != "alpha":
        return 0
    q = select(MusicBetaSignup, User).join(User, User.id == MusicBetaSignup.user_id).where(
        MusicBetaSignup.platform == "android", MusicBetaSignup.notified_at.is_(None))
    if only is not None:
        q = q.where(MusicBetaSignup.id == only)
    rows = (await db.execute(q.order_by(MusicBetaSignup.id).limit(100))).all()
    done = await connected(db, [b for b, _ in rows])
    sent = 0
    for b, u in rows:
        b.status = BETA_INVITED
        if b.id in done:
            await db.commit()
            continue
        d = await draft(db, b, u)
        sent += await notify(db, b, u, d["subject"], d["text"])
    return sent


async def welcome_soon(signup_id: int) -> None:
    async with AsyncSessionLocal() as db:
        await welcome(db, signup_id)


async def tick(db: AsyncSession, now: Optional[datetime] = None) -> int:
    now = now or utcnow()
    rows = (await db.execute(
        select(MusicBetaSignup, User).join(User, User.id == MusicBetaSignup.user_id).where(
            MusicBetaSignup.notified_at <= now - REMIND_AFTER, MusicBetaSignup.reminded_at.is_(None),
            or_(MusicBetaSignup.platform == "ios", MusicBetaSignup.status == BETA_INVITED)))).all()
    done = await connected(db, [b for b, _ in rows])
    sent = 0
    for b, u in rows:
        if b.id in done:
            continue
        d = await draft(db, b, u, "remind")
        if await _send(d["to"], d["subject"], d["text"]):
            b.reminded_at = now
            await db.commit()
            sent += 1
    return sent


async def _loop() -> None:
    while True:
        await asyncio.sleep(TICK_SECONDS)
        try:
            if await _tick_lock.claim(str(int(utcnow().timestamp() // TICK_SECONDS))):
                async with AsyncSessionLocal() as db:
                    await testers.sync(db)
                    await welcome(db)
                    await tick(db)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("ghost hands : relances de la bêta en échec")


def start_scheduler() -> None:
    global _task
    if _task is None:
        _task = asyncio.create_task(_loop())


async def stop_scheduler() -> None:
    global _task
    if _task is not None:
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
        _task = None
