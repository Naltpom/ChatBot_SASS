"""Rappel de série : à 19 h, heure du téléphone, un compte qui a pratiqué hier mais pas encore aujourd'hui est
prévenu (une fois par jour)."""
import asyncio
import logging
from datetime import date, datetime, timedelta
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.ghosthands.notify import service as notify
from src.ghosthands.notify.models import GhPushToken
from src.ghosthands.progress import service as progress
from src.ghosthands.progress.models import GhPracticeDay
from src.services.rate_limit import SingleUseTokens

logger = logging.getLogger(__name__)
HOUR = 19
DEFAULT_OFFSET = 60
TICK_SECONDS = 900
_tick_lock = SingleUseTokens("rl:ghstreaktick:", TICK_SECONDS - 5)
_task: Optional[asyncio.Task] = None


async def due(db: AsyncSession, now: datetime) -> list[tuple[int, int, date]]:
    """(compte, série, jour local) des comptes dont il est 19 h, qui ont pratiqué hier et pas encore aujourd'hui."""
    offsets = (await db.execute(select(GhPushToken.user_id, func.max(GhPushToken.utc_offset))
                                .group_by(GhPushToken.user_id))).all()
    by_day: dict = {}
    for user_id, offset in offsets:
        local = now + timedelta(minutes=DEFAULT_OFFSET if offset is None else offset)
        if local.hour == HOUR:
            by_day.setdefault(local.date(), []).append(user_id)
    out = []
    for day, users in by_day.items():
        rows = dict(((u, d), n) for u, d, n in (await db.execute(
            select(GhPracticeDay.user_id, GhPracticeDay.day, GhPracticeDay.seconds).where(
                GhPracticeDay.user_id.in_(users), GhPracticeDay.day.in_([day, day - timedelta(days=1)])))).all())
        for u in users:
            if rows.get((u, day - timedelta(days=1)), 0) >= progress.STREAK_SECONDS and rows.get((u, day), 0) < progress.STREAK_SECONDS:
                streak, _ = progress.streaks(await progress.active_days(db, u), day)
                out.append((u, streak, day))
    return out


async def tick(db: AsyncSession, now: Optional[datetime] = None) -> int:
    sent = 0
    for user_id, streak, day in await due(db, now or utcnow()):
        await notify.notify(db, None, user_id, "streak", {"n": streak}, "/me", once=f"streak:{user_id}:{day.isoformat()}")
        sent += 1
    return sent


async def _loop() -> None:
    while True:
        await asyncio.sleep(TICK_SECONDS)
        try:
            if await _tick_lock.claim(str(int(utcnow().timestamp() // TICK_SECONDS))):
                async with AsyncSessionLocal() as db:
                    await tick(db)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("ghost hands : rappels de série en échec")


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
