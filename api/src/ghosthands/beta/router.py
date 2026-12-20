from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.beta import service
from src.models.music import MusicBetaSignup
from src.models.user import User
from src.services import memberships

admin_router = APIRouter(prefix="/api/admin/music/beta", tags=["admin-ghosthands-beta"],
                         dependencies=[Depends(memberships.require_admin("music"))])


class EmailIn(BaseModel):
    subject: str = Field(..., min_length=1, max_length=200)
    text: str = Field(..., min_length=1, max_length=5000)


async def _open(db: AsyncSession, signup_id: int) -> tuple[MusicBetaSignup, User]:
    row = (await db.execute(select(MusicBetaSignup, User).join(User, User.id == MusicBetaSignup.user_id)
                            .where(MusicBetaSignup.id == signup_id))).first()
    if row is None:
        raise HTTPException(404, "Inscription introuvable")
    b, u = row
    reason = service.blocker(b, b.id in await service.connected(db, [b]))
    if reason:
        raise HTTPException(409, reason)
    return b, u


@admin_router.get("/{signup_id}/email")
async def email_draft(signup_id: int, db: AsyncSession = Depends(get_db)):
    b, u = await _open(db, signup_id)
    return await service.draft(db, b, u)


@admin_router.post("/{signup_id}/email")
async def email_send(signup_id: int, body: EmailIn, db: AsyncSession = Depends(get_db)):
    b, u = await _open(db, signup_id)
    if not await service.notify(db, b, u, body.subject, body.text):
        raise HTTPException(502, "email_failed")
    return {"notified_at": b.notified_at.isoformat() + "Z"}
