from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import require_app_user
from src.ghosthands.notify import service as notify
from src.ghosthands.social.common import blocked_ids
from src.ghosthands.social.messages import service as messages
from src.ghosthands.social.profiles import service as profiles
from src.models.user import User
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/music/app/messages", tags=["ghosthands-social"])
message_limiter = RateLimiter("rl:ghmessage:", 120, 3600)


async def _thread(db: AsyncSession, user: User, handle: str):
    other = await profiles.by_handle(db, handle)
    if other.user_id in await blocked_ids(db, user.id):
        raise HTTPException(404, "not_found")
    return other, await messages.thread(db, user.id, other.user_id)


@router.get("")
async def inbox(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    return await messages.inbox(db, user.id)


@router.get("/{handle}")
async def conversation(handle: str, before: Optional[int] = None, user: User = Depends(require_app_user),
                       db: AsyncSession = Depends(get_db)):
    other, t = await _thread(db, user, handle)
    if t is None:
        return {"with": profiles.public_out(other), "state": "none", "messages": [], "next_before": None}
    out = await messages.history(db, t, user.id, before)
    messages.mark_read(t, user.id)
    await db.commit()
    return {"with": profiles.public_out(other), **out}


@router.post("/{handle}", status_code=201)
async def send(handle: str, body: messages.MessageIn, background: BackgroundTasks,
               user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    me = await profiles.require(db, user)
    if not await message_limiter.check(f"u:{user.id}"):
        raise HTTPException(429, "too_many_messages")
    other = await profiles.by_handle(db, handle)
    t = await messages.send(db, user.id, other, body)
    await db.commit()
    text = body.body.strip()
    event = "request" if t.status == "request" else "message" if text else "message_song"
    await notify.notify(db, background, other.user_id, event, {"handle": me.handle, "body": text},
                        f"/inbox/{me.handle}", sender_id=user.id)
    return {"state": messages.state(t, user.id)}


@router.put("/{handle}/accept")
async def accept(handle: str, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    _, t = await _thread(db, user, handle)
    if t is None or messages.state(t, user.id) != "incoming":
        raise HTTPException(404, "not_found")
    t.status = "open"
    await db.commit()
    return {"state": "open"}


@router.put("/{handle}/decline")
async def decline(handle: str, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    _, t = await _thread(db, user, handle)
    if t is None or messages.state(t, user.id) != "incoming":
        raise HTTPException(404, "not_found")
    t.status = "declined"
    await db.commit()
    return {"state": "declined"}
