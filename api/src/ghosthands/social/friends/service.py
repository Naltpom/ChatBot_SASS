"""Amitié mutuelle : une demande, acceptée par l'autre compte."""
from typing import Literal, Optional

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.social.common import is_blocked, pair
from src.ghosthands.social.models import GhFriendship, GhProfile
from src.ghosthands.social.profiles import service as profiles

Status = Literal["none", "friends", "incoming", "outgoing"]
MAX_FRIENDS = 1000


async def _row(db: AsyncSession, a: int, b: int) -> Optional[GhFriendship]:
    low, high = pair(a, b)
    return (await db.execute(select(GhFriendship).where(GhFriendship.low_id == low, GhFriendship.high_id == high))
            ).scalar_one_or_none()


def _status(f: Optional[GhFriendship], me: int) -> Status:
    if f is None:
        return "none"
    if f.status == "accepted":
        return "friends"
    return "outgoing" if f.requester_id == me else "incoming"


async def status(db: AsyncSession, me: int, other: int) -> Status:
    return _status(await _row(db, me, other), me)


async def are_friends(db: AsyncSession, a: int, b: int) -> bool:
    return await status(db, a, b) == "friends"


async def friend_ids(db: AsyncSession, user_id: Optional[int]) -> set[int]:
    if user_id is None:
        return set()
    rows = (await db.execute(select(GhFriendship.low_id, GhFriendship.high_id).where(
        or_(GhFriendship.low_id == user_id, GhFriendship.high_id == user_id), GhFriendship.status == "accepted"))).all()
    return {b if a == user_id else a for a, b in rows}


async def request_or_accept(db: AsyncSession, me: int, other: int) -> Status:
    if me == other:
        raise HTTPException(422, "self")
    if await is_blocked(db, me, other):
        raise HTTPException(404, "not_found")
    f = await _row(db, me, other)
    if f is None:
        low, high = pair(me, other)
        db.add(GhFriendship(low_id=low, high_id=high, requester_id=me, status="pending"))
        return "outgoing"
    if f.status == "pending" and f.requester_id != me:
        f.status, f.accepted_at = "accepted", utcnow()
    return _status(f, me)


async def remove(db: AsyncSession, me: int, other: int) -> None:
    f = await _row(db, me, other)
    if f is not None:
        await db.delete(f)


async def listing(db: AsyncSession, me: int) -> dict:
    rows = (await db.execute(select(GhFriendship).where(or_(GhFriendship.low_id == me, GhFriendship.high_id == me))
                             .order_by(GhFriendship.created_at.desc()).limit(MAX_FRIENDS))).scalars().all()
    others = {f.high_id if f.low_id == me else f.low_id: f for f in rows}
    names = await profiles.authors(db, set(others))
    out: dict[str, list] = {"friends": [], "incoming": [], "outgoing": []}
    for uid, f in others.items():
        if uid in names:
            out[_status(f, me)].append(names[uid])
    out["friends"].sort(key=lambda p: p["handle"])
    return out


async def other_of(db: AsyncSession, handle: str) -> GhProfile:
    return await profiles.by_handle(db, handle)
