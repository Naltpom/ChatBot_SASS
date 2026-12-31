"""Morceau du jour des widgets : l'élu de la communauté s'il date d'aujourd'hui ou d'hier, sinon le morceau offert du
jour, sinon un morceau libre du catalogue tiré au sort. Toujours jouable en entier, sans compte."""
from datetime import date, timedelta
from typing import Optional

from sqlalchemy import String, cast, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.ghosthands.catalog import today as catalog_today
from src.ghosthands.catalog.access import is_listed
from src.ghosthands.images import service as images
from src.ghosthands.notify.service import title_of
from src.ghosthands.social.daily.service import today
from src.ghosthands.social.models import GhDailyPick
from src.ghosthands.social.posts import service as posts
from src.models.music import MusicCompositionSubmission as Sub, MusicSheet
from src.services import music_service as ms


async def _elected(db: AsyncSession, day: date) -> Optional[dict]:
    stmt = posts.visible(select(Sub).join(GhDailyPick, GhDailyPick.submission_id == Sub.id)
                         .where(GhDailyPick.day >= day - timedelta(days=1)), set())
    s = await db.scalar(stmt.order_by(GhDailyPick.day.desc()).limit(1))
    if s is None:
        return None
    return {"title": title_of(s.snapshot), "subtitle": s.credit_name, "image": images.url_of(s.snapshot.get("image")),
            "play": f"/play/{s.id}?source=community"}


async def _random_sheet(db: AsyncSession, day: date) -> Optional[MusicSheet]:
    """Tirage par empreinte du jour et du morceau : stable toute la journée, sans table."""
    draw = func.md5(func.concat(literal(day.isoformat()), "-", cast(MusicSheet.id, String)))
    return await db.scalar(select(MusicSheet).where(
        MusicSheet.has_notes.is_(True), MusicSheet.published.is_(True), MusicSheet.public_domain.is_(True),
        MusicSheet.has_cover.is_(True)).order_by(draw).limit(1))


async def song_of_the_day(db: AsyncSession) -> Optional[dict]:
    day = today()
    song = await _elected(db, day)
    if song is None:
        free = await catalog_today.free_sheet_id(db)
        s = await db.get(MusicSheet, free) if free is not None else None
        if s is None or not is_listed(s):
            s = await _random_sheet(db, day)
        if s is None:
            return None
        song = {"title": s.piece_title, "subtitle": s.composer or s.instrument_label, "image": ms.app_cover_url(s),
                "play": f"/play/{s.id}"}
    return {"day": day.isoformat(), **song}
