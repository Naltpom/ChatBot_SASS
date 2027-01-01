"""Numéro d'inscrit : donné une fois au compte, il ne change plus."""
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.members.models import GhMember

LOCK_CLASS = 0x6E13


async def _find(db: AsyncSession, user_id: int) -> GhMember | None:
    return await db.scalar(select(GhMember).where(GhMember.user_id == user_id))


async def _last(db: AsyncSession, rank) -> int:
    return await db.scalar(select(func.max(rank))) or 0


async def _lock(db: AsyncSession) -> None:
    """Un verrou commun : deux premières connexions simultanées prennent deux numéros qui se suivent."""
    await db.execute(select(func.pg_advisory_xact_lock(LOCK_CLASS, 0)))


async def _join(db: AsyncSession, user_id: int) -> GhMember:
    await _lock(db)
    member = await _find(db, user_id)
    if member is None:
        member = GhMember(number=await _last(db, GhMember.number) + 1, user_id=user_id)
        db.add(member)
        await db.flush()
    return member


async def _platform(db: AsyncSession, member: GhMember, name: str) -> dict:
    rank = getattr(GhMember, name)
    if getattr(member, name) is None:
        await _lock(db)
        await db.refresh(member)
        if getattr(member, name) is None:
            setattr(member, name, await _last(db, rank) + 1)
            await db.flush()
    return {"name": name, "number": getattr(member, name), "total": await _last(db, rank)}


async def state(db: AsyncSession, user_id: int, platform: str | None) -> dict:
    """Numéro du compte, donné au premier appel, total des inscrits, rang sur la plateforme de l'appareil et annonce
    déjà vue ou non. Ne valide pas la transaction."""
    member = await _find(db, user_id) or await _join(db, user_id)
    return {"number": member.number, "total": await _last(db, GhMember.number), "seen": member.seen_at is not None,
            "platform": await _platform(db, member, platform) if platform else None}


async def seen(db: AsyncSession, user_id: int) -> None:
    await db.execute(update(GhMember).where(GhMember.user_id == user_id, GhMember.seen_at.is_(None))
                     .values(seen_at=utcnow()))
    await db.commit()
