"""Réception des plantages et des événements, résumé pour l'admin et purge des données de plus de 90 jours."""
import asyncio
import hashlib
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.ghosthands.feed.models import GhFeedEvent
from src.ghosthands.telemetry.models import GhCrash, GhEvent
from src.services.rate_limit import SingleUseTokens

logger = logging.getLogger(__name__)
KEEP = timedelta(days=90)
PURGE_SECONDS = 6 * 3600
_purge_lock = SingleUseTokens("rl:ghtelemetrypurge:", PURGE_SECONDS - 5)
_task: Optional[asyncio.Task] = None

Name = Literal["app_open", "signup", "onboarding_done", "offer_view", "purchase", "play_start", "play_end", "game_start",
               "game_end", "share", "challenge_sent", "referral_sent", "calibrated", "screen"]
FUNNEL: tuple[str, ...] = ("app_open", "onboarding_done", "signup", "play_start", "game_start", "offer_view",
                           "purchase")
_ADDR = re.compile(r"0x[0-9a-f]+|:\d+:\d+|\d{3,}", re.I)


class EventIn(BaseModel):
    name: Name
    at: Optional[datetime] = None
    song: Optional[str] = Field(None, pattern=r"^[sp]\d{1,12}$")
    detail: Optional[str] = Field(None, max_length=48, pattern=r"^[A-Za-z0-9_/:\[\]().-]*$")
    value: Optional[int] = Field(None, ge=0, le=2_000_000_000)


class CrashIn(BaseModel):
    message: str = Field(..., max_length=2000)
    stack: str = Field("", max_length=20000)
    fatal: bool = False


class BatchIn(BaseModel):
    install_id: str = Field(..., min_length=8, max_length=40, pattern=r"^[A-Za-z0-9-]+$")
    platform: Literal["android", "ios"]
    version: str = Field(..., max_length=32)
    events: list[EventIn] = Field(default_factory=list, max_length=50)
    crashes: list[CrashIn] = Field(default_factory=list, max_length=5)


def fingerprint(message: str, stack: str) -> str:
    """Même plantage malgré des adresses, numéros de ligne ou identifiants différents d'un téléphone à l'autre."""
    head = "\n".join(stack.strip().splitlines()[:4])
    return hashlib.sha1(_ADDR.sub("#", f"{message}\n{head}").encode()).hexdigest()


def _when(at: Optional[datetime], now: datetime) -> datetime:
    if at is None:
        return now
    if at.tzinfo is not None:
        at = at.astimezone(timezone.utc).replace(tzinfo=None)
    return at if now - KEEP < at <= now else now


async def record(db: AsyncSession, batch: BatchIn, user_id: Optional[int]) -> None:
    now = utcnow()
    if batch.events:
        await db.execute(insert(GhEvent), [
            {"install_id": batch.install_id, "user_id": user_id, "name": e.name, "platform": batch.platform,
             "app_version": batch.version, "at": _when(e.at, now), "song": e.song, "detail": e.detail, "value": e.value}
            for e in batch.events])
    for c in batch.crashes:
        values = {"fingerprint": fingerprint(c.message, c.stack), "app_version": batch.version,
                  "platform": batch.platform, "fatal": int(c.fatal), "message": c.message[:300],
                  "stack": c.stack, "count": 1, "first_at": now, "last_at": now}
        stmt = insert(GhCrash).values(**values)
        await db.execute(stmt.on_conflict_do_update(constraint="uq_gh_crash", set_={
            "count": GhCrash.count + 1, "last_at": now, "fatal": func.greatest(GhCrash.fatal, stmt.excluded.fatal)}))
    await db.commit()


async def summary(db: AsyncSession, days: int) -> dict:
    since = utcnow() - timedelta(days=days)
    rows = (await db.execute(select(GhEvent.name, func.count(func.distinct(GhEvent.install_id)))
                             .where(GhEvent.at >= since).group_by(GhEvent.name))).all()
    by_name = dict(rows)
    day = func.date_trunc("day", GhEvent.at)
    active = (await db.execute(select(day, func.count(func.distinct(GhEvent.install_id)))
                               .where(GhEvent.at >= since).group_by(day).order_by(day))).all()
    crashes = (await db.execute(select(GhCrash).where(GhCrash.last_at >= since)
                                .order_by(GhCrash.fatal.desc(), GhCrash.count.desc()).limit(50))).scalars().all()
    return {
        "days": days,
        "funnel": [{"name": n, "installs": by_name.get(n, 0)} for n in FUNNEL],
        "events": by_name,
        "active": [{"day": d.date().isoformat(), "installs": n} for d, n in active],
        "crashes": [{"id": c.id, "message": c.message, "stack": c.stack, "fatal": bool(c.fatal), "count": c.count,
                     "version": c.app_version, "platform": c.platform, "first_at": c.first_at.isoformat() + "Z",
                     "last_at": c.last_at.isoformat() + "Z"} for c in crashes],
    }


async def purge(db: AsyncSession) -> None:
    edge = utcnow() - KEEP
    await db.execute(delete(GhEvent).where(GhEvent.at < edge))
    await db.execute(delete(GhCrash).where(GhCrash.last_at < edge))
    await db.execute(delete(GhFeedEvent).where(GhFeedEvent.at < edge))
    await db.commit()


async def _loop() -> None:
    while True:
        await asyncio.sleep(PURGE_SECONDS)
        try:
            if await _purge_lock.claim(str(int(utcnow().timestamp() // PURGE_SECONDS))):
                async with AsyncSessionLocal() as db:
                    await purge(db)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("ghost hands : purge des événements en échec")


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


async def last_versions(db: AsyncSession, user_ids: list[int]) -> dict[int, dict[str, str]]:
    """Version de l'app (« 0.2.0+31 ») à la dernière ouverture de chaque compte, par plateforme."""
    if not user_ids:
        return {}
    rows = (await db.execute(
        select(GhEvent.user_id, GhEvent.platform, GhEvent.app_version).where(GhEvent.user_id.in_(user_ids))
        .distinct(GhEvent.user_id, GhEvent.platform)
        .order_by(GhEvent.user_id, GhEvent.platform, GhEvent.at.desc()))).all()
    out: dict[int, dict[str, str]] = {}
    for uid, platform, version in rows:
        out.setdefault(uid, {})[platform] = version
    return out
