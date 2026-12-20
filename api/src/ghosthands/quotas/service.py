"""Partages par mois selon le forfait : publier dans la communauté, proposer aux comptes ou partager par lien. Un
morceau compte une fois par mois, quel que soit le nombre de partages ; le retirer ne rend pas la place."""
from datetime import date
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.core.auth import entitlement
from src.ghosthands.quotas.models import GhShareUse
from src.models.user import User

LOCK_CLASS = 0x6E11
SHARES_PER_MONTH: dict[Optional[str], Optional[int]] = {None: 1, "player": 3, "creator": None}


def _month() -> date:
    return utcnow().date().replace(day=1)


async def shares(db: AsyncSession, user: User) -> dict:
    """Partages du mois : utilisés et limite (None = illimité)."""
    limit = SHARES_PER_MONTH[(await entitlement(db, user))["plan"]]
    used = (await db.execute(select(func.count()).select_from(GhShareUse).where(
        GhShareUse.user_id == user.id, GhShareUse.month == _month()))).scalar_one()
    return {"used": used, "limit": limit}


async def use_share(db: AsyncSession, user: User, composition_id: int) -> None:
    """Compte le partage du morceau ce mois-ci, ou lève 403 `share_limit` quand le forfait n'en a plus. Ne valide pas
    la transaction."""
    month = _month()
    await db.execute(select(func.pg_advisory_xact_lock(LOCK_CLASS, user.id)))
    if await db.get(GhShareUse, (user.id, month, composition_id)) is not None:
        return
    state = await shares(db, user)
    if state["limit"] is not None and state["used"] >= state["limit"]:
        raise HTTPException(403, {"code": "share_limit", "message": "Monthly share limit reached.", **state})
    await db.execute(insert(GhShareUse).values(user_id=user.id, month=month, composition_id=composition_id)
                     .on_conflict_do_nothing())
