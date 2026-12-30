"""Morceau du jour : la publication la plus likée des 7 derniers jours, jamais deux fois la même ni le même morceau
d'origine. Choisi par l'admin, ou automatiquement à l'heure réglée (heure de Paris)."""
import asyncio
import logging
from datetime import date, datetime, timedelta
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.ghosthands.notify import comeback, service as notify
from src.ghosthands.social.models import GhDailyPick, GhPostPiece, GhSettings
from src.ghosthands.social.posts import service as posts
from src.models.music import SUBMISSION_SELECTED, MusicCompositionSubmission as Sub, MusicCompositionVote as Vote
from src.services.rate_limit import SingleUseTokens

logger = logging.getLogger(__name__)
PARIS = ZoneInfo("Europe/Paris")
WINDOW = timedelta(days=7)
TICK_SECONDS = 600
_tick_lock = SingleUseTokens("rl:ghdailytick:", TICK_SECONDS - 5)
_task: Optional[asyncio.Task] = None


class SettingsIn(BaseModel):
    daily_auto: bool
    daily_hour: int = Field(18, ge=0, le=23)


class Video(BaseModel):
    platform: Literal["youtube", "instagram", "tiktok", "facebook", "other"]
    url: HttpUrl


class VideosIn(BaseModel):
    videos: list[Video] = Field(default_factory=list, max_length=8)


def today(now: Optional[datetime] = None) -> date:
    return (now or utcnow()).replace(tzinfo=ZoneInfo("UTC")).astimezone(PARIS).date()


async def settings_row(db: AsyncSession) -> GhSettings:
    s = await db.get(GhSettings, 1)
    if s is None:
        s = GhSettings(id=1)
        db.add(s)
        await db.flush()
    return s


async def candidates(db: AsyncSession, limit: int = 10) -> list[tuple[Sub, int]]:
    since = utcnow() - WINDOW
    recent = (select(Vote.submission_id, func.count(Vote.id).label("n")).where(Vote.created_at >= since)
              .group_by(Vote.submission_id).subquery())
    elected_pieces = select(GhDailyPick.piece_slug).where(GhDailyPick.piece_slug.is_not(None))
    stmt = (posts.visible(select(Sub, recent.c.n).join(recent, recent.c.submission_id == Sub.id), set())
            .outerjoin(GhPostPiece, GhPostPiece.submission_id == Sub.id)
            .where(Sub.id.notin_(select(GhDailyPick.submission_id)),
                   GhPostPiece.piece_slug.is_(None) | GhPostPiece.piece_slug.notin_(elected_pieces))
            .order_by(recent.c.n.desc(), Sub.created_at.asc()).limit(limit))
    return [(s, int(n)) for s, n in (await db.execute(stmt)).all()]


async def pick(db: AsyncSession, submission_id: int, auto: bool = False, day: Optional[date] = None) -> GhDailyPick:
    day = day or today()
    if await db.get(GhDailyPick, day) is not None:
        raise HTTPException(409, "already_picked")
    s = await db.get(Sub, submission_id)
    if s is None:
        raise HTTPException(404, "not_found")
    if await posts.private_ids(db, [s.id]):
        raise HTTPException(409, "friends_only")
    piece = await db.get(GhPostPiece, s.id)
    p = GhDailyPick(day=day, submission_id=s.id, piece_slug=piece.piece_slug if piece else None, auto=auto, videos=[])
    db.add(p)
    s.status = SUBMISSION_SELECTED
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "already_elected")
    title = notify.title_of(s.snapshot)
    await notify.notify(db, None, s.user_id, "daily", {"title": title}, f"/community/{s.id}")
    await notify.broadcast(db, "songday", {"title": title}, f"/community/{s.id}",
                           exclude={s.user_id} | await comeback.reserved(db))
    return p


async def tick(db: AsyncSession, now: Optional[datetime] = None) -> Optional[GhDailyPick]:
    conf = await settings_row(db)
    local = (now or utcnow()).replace(tzinfo=ZoneInfo("UTC")).astimezone(PARIS)
    if not conf.daily_auto or local.hour < conf.daily_hour or await db.get(GhDailyPick, local.date()) is not None:
        await db.commit()
        return None
    best = await candidates(db, 1)
    if not best:
        return None
    try:
        return await pick(db, best[0][0].id, auto=True, day=local.date())
    except HTTPException:
        return None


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
            logger.exception("ghost hands : morceau du jour en échec")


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


def pick_out(p: GhDailyPick) -> dict:
    return {"day": p.day.isoformat(), "submission_id": p.submission_id, "piece_slug": p.piece_slug, "auto": p.auto,
            "videos": p.videos or []}
