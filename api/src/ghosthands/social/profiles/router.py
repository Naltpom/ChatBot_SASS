from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import app_user, require_app_user
from src.ghosthands.social.common import blocked_ids
from src.ghosthands.social.friends import service as friends
from src.ghosthands.social.models import GhProfile
from src.ghosthands.social.posts import service as posts
from src.ghosthands.social.profiles import service as profiles
from src.models.music import SUBMISSION_DECLINED, MusicCompositionSubmission as Sub
from src.models.user import User

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-social"])


@router.get("/profile")
async def my_profile(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    p = await profiles.get(db, user.id)
    return {"profile": profiles.own_out(p) if p else None}


@router.put("/profile")
async def save_profile(body: profiles.ProfileIn, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    if body.free_submission_id is not None:
        s = await db.get(Sub, body.free_submission_id)
        if s is None or s.user_id != user.id or s.status == SUBMISSION_DECLINED:
            raise HTTPException(422, "invalid_free_submission")
    p = await profiles.get(db, user.id)
    if p is None:
        p = GhProfile(user_id=user.id)
        db.add(p)
    p.handle, p.display_name, p.bio = body.handle, body.display_name, body.bio
    p.allow_requests, p.free_submission_id = body.allow_requests, body.free_submission_id
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "handle_taken")
    return {"profile": profiles.own_out(p)}


class OnboardingIn(BaseModel):
    version: int = Field(..., ge=1, le=1000)


@router.put("/profile/onboarding")
async def onboarding_seen(body: OnboardingIn, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    p = await profiles.get(db, user.id)
    if p is None:
        raise HTTPException(409, "no_profile")
    p.onboarding_version = max(p.onboarding_version, body.version)
    await db.commit()
    return {"profile": profiles.own_out(p)}


@router.get("/handles/{handle}")
async def handle_free(handle: str, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    h = profiles.clean_handle(handle)
    if not profiles.HANDLE_RE.match(h) or h in profiles.RESERVED:
        return {"handle": h, "available": False}
    owner = (await db.execute(select(GhProfile.user_id).where(GhProfile.handle == h))).scalar_one_or_none()
    return {"handle": h, "available": owner in (None, user.id)}


@router.get("/users")
async def search_users(q: str = "", user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    return {"users": await profiles.search(db, q, await blocked_ids(db, user.id) | {user.id})}


@router.get("/users/{handle}")
async def user_profile(handle: str, user: User | None = Depends(app_user), db: AsyncSession = Depends(get_db)):
    p = await profiles.by_handle(db, handle)
    if user is not None and p.user_id in await blocked_ids(db, user.id):
        raise HTTPException(404, "not_found")
    count = (await db.execute(select(func.count(Sub.id)).where(Sub.user_id == p.user_id,
                                                               Sub.status != SUBMISSION_DECLINED))).scalar_one()
    out = {**profiles.public_out(p), "bio": p.bio, "posts": int(count),
           "relation": "self" if user and user.id == p.user_id else None}
    if user is not None and out["relation"] is None:
        out["relation"] = await friends.status(db, user.id, p.user_id)
        out["can_message"] = out["relation"] == "friends" or p.allow_requests
    out["latest"] = (await posts.listing(db, user, "new", 0, 20, author=p.handle))["items"]
    return out
