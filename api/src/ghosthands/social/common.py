from datetime import datetime
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.ghosthands.social.models import GhBlock


def iso(d: Optional[datetime]) -> Optional[str]:
    return d.isoformat() + "Z" if d else None


def pair(a: int, b: int) -> tuple[int, int]:
    return (a, b) if a < b else (b, a)


async def blocked_ids(db: AsyncSession, user_id: Optional[int]) -> set[int]:
    """Comptes que `user_id` a bloqués ou qui l'ont bloqué : ils ne se voient plus."""
    if user_id is None:
        return set()
    rows = (await db.execute(select(GhBlock.blocker_id, GhBlock.blocked_id).where(
        or_(GhBlock.blocker_id == user_id, GhBlock.blocked_id == user_id)))).all()
    return {b if a == user_id else a for a, b in rows}


async def is_blocked(db: AsyncSession, a: int, b: int) -> bool:
    return b in await blocked_ids(db, a)
