import re
from typing import Optional

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.ghosthands.social.models import GhProfile
from src.models.user import User

HANDLE_RE = re.compile(r"^[a-z0-9_.]{3,24}$")
RESERVED = {"ghosthands", "ghost_hands", "admin", "support", "chapote", "moderator", "official", "me"}
OFFICIAL = {"handle": "ghosthands", "display_name": "Ghost Hands", "official": True}


def clean_handle(value: str) -> str:
    return value.strip().lstrip("@").lower()


class ProfileIn(BaseModel):
    handle: str = Field(..., max_length=25)
    display_name: str = Field("", max_length=40)
    bio: str = Field("", max_length=160)
    allow_requests: bool = True
    free_submission_id: Optional[int] = None

    @field_validator("handle")
    @classmethod
    def _handle(cls, v: str) -> str:
        v = clean_handle(v)
        if not HANDLE_RE.match(v) or v in RESERVED:
            raise ValueError("invalid_handle")
        return v

    @field_validator("display_name", "bio")
    @classmethod
    def _spaces(cls, v: str) -> str:
        return " ".join(v.split())


def public_out(p: GhProfile) -> dict:
    return {"handle": p.handle, "display_name": p.display_name or p.handle, "ring": p.ring}


def own_out(p: GhProfile) -> dict:
    return {**public_out(p), "bio": p.bio, "allow_requests": p.allow_requests,
            "free_submission_id": p.free_submission_id, "onboarding_version": p.onboarding_version}


async def get(db: AsyncSession, user_id: int) -> Optional[GhProfile]:
    return await db.get(GhProfile, user_id)


async def by_handle(db: AsyncSession, handle: str) -> GhProfile:
    p = (await db.execute(select(GhProfile).where(GhProfile.handle == clean_handle(handle)[:24]))).scalar_one_or_none()
    if p is None or p.hidden_at is not None:
        raise HTTPException(404, "not_found")
    return p


async def require(db: AsyncSession, user: User) -> GhProfile:
    """Les actions sociales (commenter, ajouter un ami, écrire) demandent un @pseudo."""
    p = await get(db, user.id)
    if p is None:
        raise HTTPException(409, "profile_required")
    return p


async def authors(db: AsyncSession, user_ids: set[int]) -> dict[int, dict]:
    if not user_ids:
        return {}
    rows = (await db.execute(select(GhProfile).where(GhProfile.user_id.in_(user_ids),
                                                     GhProfile.hidden_at.is_(None)))).scalars()
    return {p.user_id: public_out(p) for p in rows}


async def search(db: AsyncSession, query: str, exclude: set[int], limit: int = 20) -> list[dict]:
    q = clean_handle(query)
    if len(q) < 2:
        return []
    like = q.replace("\\", "").replace("%", "").replace("_", r"\_") + "%"
    rows = (await db.execute(select(GhProfile).where(GhProfile.handle.like(like), GhProfile.hidden_at.is_(None))
                             .order_by(GhProfile.handle).limit(limit + len(exclude)))).scalars()
    return [public_out(p) for p in rows if p.user_id not in exclude][:limit]
