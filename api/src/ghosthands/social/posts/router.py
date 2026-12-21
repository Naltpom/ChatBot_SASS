from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import app_user, entitlement, require_app_user
from src.ghosthands.notify import service as notify
from src.ghosthands.social.posts import service as posts, stats
from src.models.music import MusicCompositionVote as Vote
from src.models.user import User
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-social"])
vote_limiter = RateLimiter("rl:ghvote:", 300, 3600)


class PieceIn(BaseModel):
    piece_slug: Optional[str] = Field(None, max_length=160)


@router.get("/community")
async def community(sort: str = "top", offset: int = 0, limit: int = 30, piece: Optional[str] = None,
                    author: Optional[str] = None, instrument: Optional[str] = None,
                    level: Optional[int] = Query(None, ge=1, le=5),
                    user: Optional[User] = Depends(app_user), db: AsyncSession = Depends(get_db)):
    return await posts.listing(db, user, sort, offset, limit, piece=piece, author=author, instrument=instrument,
                               level=level)


@router.get("/community/{submission_id}")
async def community_item(submission_id: int, user: Optional[User] = Depends(app_user), db: AsyncSession = Depends(get_db)):
    return await posts.detail(db, await posts.find(db, submission_id, user), user)


@router.get("/community/{submission_id}/stats")
async def post_stats(submission_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    s = await posts.find(db, submission_id, user)
    if s.user_id != user.id:
        raise HTTPException(404, "not_found")
    return await stats.of(db, s, (await entitlement(db, user))["plan"] == "creator")


@router.put("/community/{submission_id}/vote")
async def vote(submission_id: int, background: BackgroundTasks, user: User = Depends(require_app_user),
               db: AsyncSession = Depends(get_db)):
    s = await posts.find(db, submission_id, user)
    if s.user_id == user.id:
        raise HTTPException(409, "own_submission")
    if not await vote_limiter.check(f"u:{user.id}"):
        raise HTTPException(429, "too_many_votes")
    exists = (await db.execute(select(Vote.id).where(Vote.submission_id == s.id, Vote.user_id == user.id))).scalar_one_or_none()
    if exists is None:
        db.add(Vote(submission_id=s.id, user_id=user.id))
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
        else:
            handle = await notify.handle_of(db, user.id)
            await notify.notify(db, background, s.user_id, "like" if handle else "like_anon",
                                {"handle": handle or "", "title": notify.title_of(s.snapshot)}, f"/community/{s.id}",
                                sender_id=user.id, once=f"like:{s.id}:{user.id}")
    return await posts.detail(db, s, user)


@router.delete("/community/{submission_id}/vote")
async def unvote(submission_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    s = await posts.find(db, submission_id, user)
    await db.execute(delete(Vote).where(Vote.submission_id == s.id, Vote.user_id == user.id))
    await db.commit()
    return await posts.detail(db, s, user)


@router.put("/community/{submission_id}/piece")
async def set_piece(submission_id: int, body: PieceIn, user: User = Depends(require_app_user),
                    db: AsyncSession = Depends(get_db)):
    """Morceau d'origine d'une reprise (fiche du catalogue), ou aucun pour une composition originale."""
    s = await posts.find(db, submission_id, user)
    if s.user_id != user.id:
        raise HTTPException(404, "not_found")
    await posts.set_piece(db, s, body.piece_slug)
    await db.commit()
    return await posts.detail(db, s, user)
