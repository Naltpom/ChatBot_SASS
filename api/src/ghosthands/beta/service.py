"""E-mails de la bêta de l'app, tous automatiques : accès dès l'inscription, relance unique 7 jours après si la personne
ne s'est toujours pas connectée à l'app sur sa plateforme, passage au test fermé pour les testeurs du test interne.
Passage au démarrage puis toutes les heures pile."""
import asyncio
import logging
import re
import time
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.ghosthands.beta import testers, texts
from src.ghosthands.beta.models import GhBetaLeaver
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
    """Forfait Créateur offert à la première inscription, sans date de fin (retirable dans l'admin)."""
    gift = await db.get(MusicProGift, user_id)
    if gift is None:
        db.add(MusicProGift(user_id=user_id, plan="creator", ends_at=None))
    else:
        gift.plan, gift.ends_at = "creator", None


async def leave(db: AsyncSession, signup: MusicBetaSignup) -> None:
    """Retire l'inscription et garde ce qui a déjà été donné : revenir ne rend ni le forfait offert, ni l'e-mail."""
    await db.merge(GhBetaLeaver(user_id=signup.user_id, notified_at=signup.notified_at))
    await db.delete(signup)


async def join(db: AsyncSession, user_id: int) -> MusicBetaSignup:
    past = await db.get(GhBetaLeaver, user_id)
    if past is None:
        await offer_creator(db, user_id)
    signup = MusicBetaSignup(user_id=user_id)
    if past is not None and past.notified_at is not None:
        signup.notified_at = signup.moved_at = past.notified_at
        signup.status = BETA_INVITED
    db.add(signup)
    return signup


def recipient(u: User) -> str:
    """L'adresse du compte, jamais `play_email` : saisie sans preuve, elle ferait écrire à n'importe qui."""
    return u.email or ""


def _display(handle: Optional[str], u: User) -> str:
    """Un nom de compte qui n'est pas fait de lettres (lien, adresse) n'entre pas dans l'e-mail."""
    if handle:
        return f"@{handle}"
    first = (u.name or "").split(" ")[0]
    return first if len(first) <= 40 and re.fullmatch(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", first) else ""


async def _handles(db: AsyncSession, user_ids: set[int]) -> dict[int, str]:
    if not user_ids:
        return {}
    return dict((await db.execute(select(GhProfile.user_id, GhProfile.handle)
                                  .where(GhProfile.user_id.in_(user_ids)))).all())


def _compose(b: MusicBetaSignup, u: User, name: str, kind: str, track: Optional[str] = None) -> dict:
    subject, text = texts.build(kind, b.platform, b.lang, name, b.play_email or u.email or "", track)
    return {"to": recipient(u), "subject": subject, "text": text}


async def draft(db: AsyncSession, b: MusicBetaSignup, u: User, kind: str = "notify") -> dict:
    return _compose(b, u, _display((await _handles(db, {u.id})).get(u.id), u), kind)


def _moved_later(b: MusicBetaSignup) -> bool:
    """Prévenu du test fermé après coup : son premier e-mail donnait le lien du test interne."""
    return bool(b.moved_at and b.notified_at and b.moved_at - b.notified_at > timedelta(minutes=1))


async def history(db: AsyncSession, rows: list[tuple[MusicBetaSignup, User]]) -> dict[int, list[dict]]:
    """E-mails partis, du plus ancien au plus récent, recomposés à partir des textes : l'envoi est automatique, l'admin
    ne fait que les lire."""
    handles = await _handles(db, {u.id for _, u in rows})
    out: dict[int, list[dict]] = {}
    for b, u in rows:
        name = _display(handles.get(u.id), u)
        sent = [("notify", b.notified_at, "internal" if _moved_later(b) else None)]
        if _moved_later(b):
            sent.append(("move", b.moved_at, None))
        sent.append(("remind", b.reminded_at, "internal" if _moved_later(b) and b.reminded_at < b.moved_at else None)
                    if b.reminded_at else ("remind", None, None))
        out[b.id] = [{"kind": k, "at": at.isoformat() + "Z", **_compose(b, u, name, k, track)}
                     for k, at, track in sorted((x for x in sent if x[1]), key=lambda x: x[1])]
    return out


async def _deliver(db: AsyncSession, b: MusicBetaSignup, u: User, d: dict) -> bool:
    """Un échec est noté pour l'admin et réessayé au passage suivant ; un succès efface l'échec."""
    ok = await _send(d["to"], d["subject"], d["text"])
    b.email_failed_at = None if ok else utcnow()
    await db.commit()
    return ok


async def _send(to: str, subject: str, text: str) -> bool:
    return await send_email([to], subject, text, reply_to=settings.MUSIC_REPLY_TO, from_addr=settings.MUSIC_EMAIL_FROM)


async def welcome(db: AsyncSession, only: Optional[int] = None) -> int:
    """E-mail d'accès dès l'inscription, et rattrapage des inscrits qui ne l'ont pas eu : l'inscrit a accès tout de
    suite (lien TestFlight public ; groupe public du test fermé, qu'il rejoint lui-même ou que l'API remplit), il est
    donc invité. Pas d'e-mail à qui a déjà relié l'app sur sa plateforme."""
    platforms = ("android", "ios") if settings.GH_PLAY_TRACK == "alpha" else ("ios",)
    q = select(MusicBetaSignup, User).join(User, User.id == MusicBetaSignup.user_id).where(
        MusicBetaSignup.platform.in_(platforms), MusicBetaSignup.notified_at.is_(None))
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
        if await _deliver(db, b, u, await draft(db, b, u)):
            b.notified_at = b.moved_at = utcnow()
            await db.commit()
            sent += 1
    return sent


def _movable():
    """Testeurs Android prévenus avec le lien du test interne, pas encore du passage au test fermé."""
    return select(MusicBetaSignup, User).join(User, User.id == MusicBetaSignup.user_id).where(
        MusicBetaSignup.platform == "android", MusicBetaSignup.notified_at.is_not(None),
        MusicBetaSignup.moved_at.is_(None))


async def move_plan(db: AsyncSession) -> dict:
    rows = (await db.execute(_movable().order_by(MusicBetaSignup.id))).all()
    return {"count": len(rows), "sample": await draft(db, *rows[0], "move") if rows else None}


async def move_all(db: AsyncSession) -> int:
    """Une seule fois par personne : `moved_at` posé à chaque e-mail parti."""
    if settings.GH_PLAY_TRACK != "alpha":
        return 0
    sent = 0
    for b, u in (await db.execute(_movable().order_by(MusicBetaSignup.id).limit(200))).all():
        if await _deliver(db, b, u, await draft(db, b, u, "move")):
            b.moved_at = utcnow()
            await db.commit()
            sent += 1
    return sent


async def welcome_soon(signup_id: int) -> None:
    async with AsyncSessionLocal() as db:
        await welcome(db, signup_id)


async def tick(db: AsyncSession, now: Optional[datetime] = None) -> int:
    now = now or utcnow()
    rows = (await db.execute(
        select(MusicBetaSignup, User).join(User, User.id == MusicBetaSignup.user_id).where(
            MusicBetaSignup.notified_at <= now - REMIND_AFTER, MusicBetaSignup.reminded_at.is_(None)))).all()
    done = await connected(db, [b for b, _ in rows])
    sent = 0
    for b, u in rows:
        if b.id in done:
            continue
        if await _deliver(db, b, u, await draft(db, b, u, "remind")):
            b.reminded_at = now
            await db.commit()
            sent += 1
    return sent


async def _loop() -> None:
    """Un passage au démarrage, puis à chaque heure pile ; le verrou garde un seul passage par heure."""
    while True:
        try:
            if await _tick_lock.claim(str(int(utcnow().timestamp() // TICK_SECONDS))):
                async with AsyncSessionLocal() as db:
                    await testers.sync(db)
                    await welcome(db)
                    await move_all(db)
                    await tick(db)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("ghost hands : relances de la bêta en échec")
        await asyncio.sleep(TICK_SECONDS - time.time() % TICK_SECONDS + 5)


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
