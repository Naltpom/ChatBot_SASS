"""Sanctions : un contenu masqué par la modération est notifié à son auteur, qui le voit dans l'app et peut le
contester une fois, avec un commentaire ; l'admin accepte (le contenu revient) ou refuse."""
from typing import Literal, Optional

from fastapi import BackgroundTasks, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.notify import service as notify
from src.ghosthands.social.common import iso
from src.ghosthands.social.models import GhProfile, GhSanction

APPEAL_STATUSES = ("pending", "upheld", "reversed")


class AppealIn(BaseModel):
    body: str = Field(..., min_length=3, max_length=500)


class DecideIn(BaseModel):
    action: Literal["uphold", "reverse"]


async def create(db: AsyncSession, user_id: int, kind: str, target_id: int, motive: str, shown: dict,
                 background: Optional[BackgroundTasks]) -> GhSanction:
    s = GhSanction(user_id=user_id, kind=kind, target_id=target_id, motive=motive, preview=shown)
    db.add(s)
    await db.flush()
    await notify.notify(db, background, user_id, "sanction", {}, "/settings/moderation")
    return s


def out(s: GhSanction) -> dict:
    return {"id": s.id, "kind": s.kind, "target_id": s.target_id, "motive": s.motive, "preview": s.preview or {},
            "created_at": iso(s.created_at), "seen": s.seen_at is not None, "appeal": s.appeal,
            "appeal_at": iso(s.appeal_at), "appeal_status": s.appeal_status, "decided_at": iso(s.decided_at)}


async def mine(db: AsyncSession, user_id: int) -> dict:
    rows = (await db.execute(select(GhSanction).where(GhSanction.user_id == user_id)
                             .order_by(GhSanction.id.desc()).limit(50))).scalars().all()
    return {"items": [out(s) for s in rows], "unseen": sum(1 for s in rows if s.seen_at is None)}


async def unseen(db: AsyncSession, user_id: int) -> int:
    return int(await db.scalar(select(func.count(GhSanction.id)).where(GhSanction.user_id == user_id,
                                                                        GhSanction.seen_at.is_(None))) or 0)


async def mark_seen(db: AsyncSession, user_id: int) -> None:
    for s in (await db.execute(select(GhSanction).where(GhSanction.user_id == user_id,
                                                        GhSanction.seen_at.is_(None)))).scalars():
        s.seen_at = utcnow()


async def appeal(db: AsyncSession, user_id: int, sanction_id: int, body: AppealIn) -> GhSanction:
    s = await db.get(GhSanction, sanction_id)
    if s is None or s.user_id != user_id:
        raise HTTPException(404, "not_found")
    if s.appeal_status is not None:
        raise HTTPException(409, "already_appealed")
    s.appeal, s.appeal_at, s.appeal_status = body.body.strip(), utcnow(), "pending"
    return s


def decide(s: GhSanction, action: str) -> None:
    s.appeal_status = "reversed" if action == "reverse" else "upheld"
    s.decided_at = utcnow()


async def admin_out(db: AsyncSession, s: GhSanction) -> dict:
    p = await db.get(GhProfile, s.user_id)
    return {**out(s), "user_id": s.user_id, "author": p.handle if p else None}


async def appeals(db: AsyncSession, status: str, offset: int) -> dict:
    st = status if status in APPEAL_STATUSES else "pending"
    rows = (await db.execute(select(GhSanction).where(GhSanction.appeal_status == st)
                             .order_by(GhSanction.appeal_at.asc() if st == "pending" else GhSanction.decided_at.desc())
                             .offset(max(0, offset)).limit(51))).scalars().all()
    counts = dict((await db.execute(select(GhSanction.appeal_status, func.count(GhSanction.id))
                                    .where(GhSanction.appeal_status.is_not(None))
                                    .group_by(GhSanction.appeal_status))).all())
    return {"items": [await admin_out(db, s) for s in rows[:50]], "counts": counts,
            "next_offset": offset + 50 if len(rows) > 50 else None}


async def moderated(db: AsyncSession, submission_id: int) -> bool:
    """Publication retirée par la modération (sans contestation acceptée) : son auteur ne la repartage pas."""
    return await db.scalar(select(GhSanction.id).where(
        GhSanction.kind == "post", GhSanction.target_id == submission_id,
        func.coalesce(GhSanction.appeal_status, "") != "reversed").limit(1)) is not None
