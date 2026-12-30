from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import app_session, require_app_user
from src.ghosthands.notify import service as notify
from src.models.user import User

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-notify"])


class PushIn(BaseModel):
    token: str = Field(..., pattern=r"^Expo(nent)?PushToken\[[^\]]{1,180}\]$")
    lang: str = Field("en", max_length=5)
    utc_offset: Optional[int] = Field(None, ge=-720, le=840)


class PrefsIn(BaseModel):
    likes: Optional[bool] = None
    comments: Optional[bool] = None
    friends: Optional[bool] = None
    messages: Optional[bool] = None
    requests: Optional[bool] = None
    daily: Optional[bool] = None
    offers: Optional[bool] = None
    streak: Optional[bool] = None
    songday: Optional[bool] = None
    scores: Optional[bool] = None
    comeback: Optional[bool] = None


async def _device(session=Depends(app_session)):
    if session is None:
        raise HTTPException(401, "sign_in_required")
    return session


@router.put("/push", status_code=204)
async def register_push(body: PushIn, session=Depends(_device), db: AsyncSession = Depends(get_db)):
    user, dev = session
    await notify.register(db, user.id, dev.id, body.token, body.lang, body.utc_offset)
    await db.commit()


@router.delete("/push", status_code=204)
async def unregister_push(session=Depends(_device), db: AsyncSession = Depends(get_db)):
    await notify.unregister(db, session[1].id)
    await db.commit()


@router.get("/notifications")
async def get_prefs(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    return {"kinds": await notify.prefs(db, user.id)}


@router.put("/notifications")
async def set_prefs(body: PrefsIn, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    out = await notify.save_prefs(db, user.id, body.model_dump(exclude_none=True))
    await db.commit()
    return {"kinds": out}
