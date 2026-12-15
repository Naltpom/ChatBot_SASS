"""Messages privés. Entre amis : conversation ouverte. Sinon une demande, comme sur Instagram : un seul message texte,
que le destinataire accepte, refuse, bloque ou signale ; le profil peut refuser toute demande."""
from typing import Optional

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.social.common import blocked_ids, iso, pair
from src.ghosthands.social.friends import service as friends
from src.ghosthands.social.models import GhMessage, GhProfile, GhThread
from src.ghosthands.social.profiles import service as profiles
from src.models.music import SUBMISSION_DECLINED, MusicCompositionSubmission as Sub

PAGE = 40


class MessageIn(BaseModel):
    body: str = Field("", max_length=1000)
    submission_id: Optional[int] = None


def other_id(t: GhThread, me: int) -> int:
    return t.high_id if t.low_id == me else t.low_id


def _read_at(t: GhThread, me: int):
    return t.low_read_at if t.low_id == me else t.high_read_at


def mark_read(t: GhThread, me: int) -> None:
    if t.low_id == me:
        t.low_read_at = utcnow()
    else:
        t.high_read_at = utcnow()


def state(t: GhThread, me: int) -> str:
    """open, incoming (demande reçue), outgoing (demande envoyée) ou declined ; une demande refusée reste « envoyée »
    pour son auteur, comme sur Instagram."""
    if t.status in ("request", "declined") and t.requested_by == me:
        return "outgoing"
    return "incoming" if t.status == "request" else t.status


async def thread(db: AsyncSession, a: int, b: int) -> Optional[GhThread]:
    low, high = pair(a, b)
    return (await db.execute(select(GhThread).where(GhThread.low_id == low, GhThread.high_id == high))).scalar_one_or_none()


def message_out(m: GhMessage, me: int) -> dict:
    return {"id": m.id, "body": "" if m.hidden_at else m.body, "hidden": m.hidden_at is not None,
            "submission_id": None if m.hidden_at else m.submission_id, "mine": m.sender_id == me,
            "created_at": iso(m.created_at)}


async def send(db: AsyncSession, me: int, to: GhProfile, body: MessageIn) -> GhThread:
    text = body.body.strip()
    if not text and body.submission_id is None:
        raise HTTPException(422, "empty")
    if to.user_id == me:
        raise HTTPException(422, "self")
    if to.user_id in await blocked_ids(db, me):
        raise HTTPException(404, "not_found")
    if body.submission_id is not None:
        s = await db.get(Sub, body.submission_id)
        if s is None or s.status == SUBMISSION_DECLINED:
            raise HTTPException(404, "submission_not_found")
    t = await thread(db, me, to.user_id)
    if await friends.are_friends(db, me, to.user_id):
        if t is None:
            low, high = pair(me, to.user_id)
            t = GhThread(low_id=low, high_id=high, status="open")
            db.add(t)
        t.status = "open"
    elif t is None:
        if not to.allow_requests:
            raise HTTPException(403, "requests_off")
        if body.submission_id is not None:
            raise HTTPException(422, "request_text_only")
        low, high = pair(me, to.user_id)
        t = GhThread(low_id=low, high_id=high, status="request", requested_by=me)
        db.add(t)
    elif state(t, me) == "outgoing":
        raise HTTPException(409, "request_pending")
    elif t.status in ("request", "declined"):
        t.status = "open"
    await db.flush()
    db.add(GhMessage(thread_id=t.id, sender_id=me, body=text, submission_id=body.submission_id))
    t.last_message_at = utcnow()
    mark_read(t, me)
    return t


async def inbox(db: AsyncSession, me: int) -> dict:
    hidden = await blocked_ids(db, me)
    rows = (await db.execute(select(GhThread).where(or_(GhThread.low_id == me, GhThread.high_id == me))
                             .order_by(GhThread.last_message_at.desc()).limit(200))).scalars().all()
    rows = [t for t in rows if other_id(t, me) not in hidden and state(t, me) != "declined"]
    names = await profiles.authors(db, {other_id(t, me) for t in rows})
    last = {}
    if rows:
        ids = [t.id for t in rows]
        latest = (select(GhMessage.thread_id, GhMessage.id).distinct(GhMessage.thread_id)
                  .where(GhMessage.thread_id.in_(ids)).order_by(GhMessage.thread_id, GhMessage.id.desc()).subquery())
        msgs = (await db.execute(select(GhMessage).join(latest, latest.c.id == GhMessage.id))).scalars()
        last = {m.thread_id: m for m in msgs}
    out = []
    for t in rows:
        who = names.get(other_id(t, me))
        if who is None:
            continue
        m = last.get(t.id)
        seen = _read_at(t, me)
        out.append({"with": who, "state": state(t, me), "last": message_out(m, me) if m else None,
                    "unread": bool(m and m.sender_id != me and (seen is None or m.created_at > seen))})
    return {"threads": out, "unread": sum(1 for x in out if x["unread"] and x["state"] == "open"),
            "requests": sum(1 for x in out if x["state"] == "incoming")}


async def history(db: AsyncSession, t: GhThread, me: int, before: Optional[int]) -> dict:
    stmt = select(GhMessage).where(GhMessage.thread_id == t.id)
    if before:
        stmt = stmt.where(GhMessage.id < before)
    rows = (await db.execute(stmt.order_by(GhMessage.id.desc()).limit(PAGE + 1))).scalars().all()
    more = len(rows) > PAGE
    return {"state": state(t, me), "messages": [message_out(m, me) for m in rows[:PAGE]],
            "next_before": rows[PAGE - 1].id if more else None}
