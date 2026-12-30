"""Rappel de série : à 19 h, heure du téléphone, un compte dont la série d'au moins `MIN_STREAK` jours tient jusqu'à
hier (jour joué ou gelé) et qui n'a pas encore joué aujourd'hui est prévenu, une fois par jour.
La même boucle lance les relances des comptes inactifs (`comeback`)."""
import asyncio
import logging
from datetime import date, datetime, timedelta
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.ghosthands.notify import comeback, service as notify
from src.ghosthands.notify.models import GhPushToken
from src.ghosthands.progress import service as progress
from src.ghosthands.progress.models import GhPracticeDay
from src.ghosthands.rewards import service as rewards
from src.ghosthands.rewards.models import GhFreeze
from src.services.rate_limit import SingleUseTokens

logger = logging.getLogger(__name__)
HOUR = 19
MIN_STREAK = 2
TICK_SECONDS = 900
_tick_lock = SingleUseTokens("rl:ghstreaktick:", TICK_SECONDS - 5)
_task: Optional[asyncio.Task] = None


async def due(db: AsyncSession, now: datetime) -> list[tuple[int, int, date]]:
    """(compte, série, jour local) des comptes dont il est 19 h, à prévenir ; pose au passage les gels dus."""
    offsets = (await db.execute(select(GhPushToken.user_id, func.max(GhPushToken.utc_offset))
                                .group_by(GhPushToken.user_id))).all()
    by_day: dict = {}
    for user_id, offset in offsets:
        local = notify.local_time(now, offset)
        if local.hour == HOUR:
            by_day.setdefault(local.date(), []).append(user_id)
    out = []
    for day, users in by_day.items():
        played = {(u, d) for u, d in (await db.execute(select(GhPracticeDay.user_id, GhPracticeDay.day).where(
            GhPracticeDay.user_id.in_(users), GhPracticeDay.day.in_([day, day - timedelta(days=1)]),
            GhPracticeDay.seconds >= progress.STREAK_SECONDS))).all()}
        frozen = set((await db.execute(select(GhFreeze.user_id).where(
            GhFreeze.user_id.in_(users), GhFreeze.used_day.is_(None) | (GhFreeze.used_day == day - timedelta(days=1)))
        )).scalars())
        for u in users:
            if (u, day) in played or ((u, day - timedelta(days=1)) not in played and u not in frozen):
                continue
            streak, _ = (await rewards.settle(db, u, day)).streak(day)
            if streak >= MIN_STREAK:
                out.append((u, streak, day))
    return out


async def tick(db: AsyncSession, now: Optional[datetime] = None) -> int:
    now = now or utcnow()
    rows = await due(db, now)
    calm = await notify.relaunched(db, now) if rows else set()
    sent = 0
    for user_id, streak, day in rows:
        if user_id in calm:
            continue
        await notify.notify(db, None, user_id, "streak", {"n": streak}, "/", once=f"streak:{user_id}:{day.isoformat()}")
        sent += 1
    return sent


async def _loop() -> None:
    while True:
        await asyncio.sleep(TICK_SECONDS)
        if not await _tick_lock.claim(str(int(utcnow().timestamp() // TICK_SECONDS))):
            continue
        for job in (tick, comeback.tick):
            try:
                async with AsyncSessionLocal() as db:
                    await job(db)
            except Exception:
                logger.exception("ghost hands : %s en échec", job.__module__)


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
