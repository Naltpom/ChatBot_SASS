"""Morceau offert du jour : un morceau du catalogue sous droits, différent chaque jour (heure de Paris), ouvert en
entier à tous pendant la journée. Le tour passe par tous les morceaux dans l'ordre. Le choix du jour est gardé en base :
publier ou retirer un morceau ne change pas celui de la journée en cours."""
from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import Column, Date, ForeignKey, Integer, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import Base
from src.ghosthands.catalog.access import is_free
from src.models.music import MusicSheet

PARIS = ZoneInfo("Europe/Paris")


class GhDailySong(Base):
    __tablename__ = "gh_daily_songs"

    day = Column(Date, primary_key=True)
    sheet_id = Column(Integer, ForeignKey("music_sheets.id", ondelete="CASCADE"), nullable=False)


async def free_sheet_id(db: AsyncSession, now: Optional[datetime] = None) -> Optional[int]:
    day = (now or datetime.now(PARIS)).astimezone(PARIS).date()
    chosen = await db.scalar(select(GhDailySong.sheet_id).where(GhDailySong.day == day))
    if chosen is not None:
        return chosen
    ids = (await db.execute(select(MusicSheet.id).where(
        MusicSheet.has_notes.is_(True), MusicSheet.published.is_(True), MusicSheet.public_domain.is_not(True),
        MusicSheet.ride_decor.is_(None))
        .order_by(MusicSheet.id))).scalars().all()
    if not ids:
        return None
    last = await db.scalar(select(GhDailySong.sheet_id).where(GhDailySong.day < day)
                           .order_by(GhDailySong.day.desc()).limit(1))
    pick = next((i for i in ids if last is not None and i > last), ids[0])
    await db.execute(insert(GhDailySong).values(day=day, sheet_id=pick).on_conflict_do_nothing())
    await db.commit()
    return await db.scalar(select(GhDailySong.sheet_id).where(GhDailySong.day == day))


async def is_open(db: AsyncSession, s: MusicSheet) -> bool:
    return is_free(s) or s.id == await free_sheet_id(db)
