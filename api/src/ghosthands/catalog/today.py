"""Morceau offert du jour : un morceau du catalogue sous droits, différent chaque jour (heure de Paris), ouvert en
entier à tous pendant la journée. Le tour passe par tous les morceaux dans l'ordre."""
from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.music import MusicSheet

PARIS = ZoneInfo("Europe/Paris")


async def free_sheet_id(db: AsyncSession, now: Optional[datetime] = None) -> Optional[int]:
    day = (now or datetime.now(PARIS)).astimezone(PARIS).date()
    ids = (await db.execute(select(MusicSheet.id).where(
        MusicSheet.has_notes.is_(True), MusicSheet.published.is_(True), MusicSheet.public_domain.is_not(True))
        .order_by(MusicSheet.id))).scalars().all()
    return ids[day.toordinal() % len(ids)] if ids else None


async def is_open(db: AsyncSession, s: MusicSheet) -> bool:
    return bool(s.public_domain) or s.id == await free_sheet_id(db)
