"""Numéro d'inscrit : donné une fois au compte, il ne change plus."""
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.members.models import GhMember

LOCK_CLASS = 0x6E13


async def _find(db: AsyncSession, user_id: int) -> GhMember | None:
    return await db.scalar(select(GhMember).where(GhMember.user_id == user_id))


async def _total(db: AsyncSession) -> int:
    return await db.scalar(select(func.max(GhMember.number))) or 0


async def _join(db: AsyncSession, user_id: int) -> GhMember:
    """Un verrou commun : deux premières connexions simultanées prennent deux numéros qui se suivent."""
    await db.execute(select(func.pg_advisory_xact_lock(LOCK_CLASS, 0)))
    member = await _find(db, user_id)
    if member is None:
        member = GhMember(number=await _total(db) + 1, user_id=user_id)
        db.add(member)
        await db.flush()
    return member


async def state(db: AsyncSession, user_id: int) -> dict:
    """Numéro du compte, donné au premier appel, total des inscrits et annonce déjà vue ou non. Ne valide pas la
    transaction."""
    member = await _find(db, user_id) or await _join(db, user_id)
    return {"number": member.number, "total": await _total(db), "seen": member.seen_at is not None}


async def seen(db: AsyncSession, user_id: int) -> None:
    await db.execute(update(GhMember).where(GhMember.user_id == user_id, GhMember.seen_at.is_(None))
                     .values(seen_at=utcnow()))
    await db.commit()
