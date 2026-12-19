from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import app_user, require_app_user
from src.ghosthands.notify import service as notify
from src.ghosthands.social.comments import service as comments
from src.ghosthands.social.models import GhComment
from src.ghosthands.social.posts import service as posts
from src.ghosthands.social.profiles import service as profiles
from src.models.music import MusicCompositionSubmission as Sub
from src.models.user import User
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-social"])
comment_limiter = RateLimiter("rl:ghcomment:", 30, 3600)


@router.get("/community/{submission_id}/comments")
async def list_comments(submission_id: int, before: Optional[int] = None, user: Optional[User] = Depends(app_user),
                        db: AsyncSession = Depends(get_db)):
    s = await posts.find(db, submission_id, user)
    return await comments.page(db, s.id, s.user_id, user, before)


@router.post("/community/{submission_id}/comments", status_code=201)
async def add_comment(submission_id: int, body: comments.CommentIn, background: BackgroundTasks,
                      user: User = Depends(require_app_user),
                      db: AsyncSession = Depends(get_db)):
    me = await profiles.require(db, user)
    s = await posts.find(db, submission_id, user)
    if not await comment_limiter.check(f"u:{user.id}"):
        raise HTTPException(429, "too_many_comments")
    c = GhComment(submission_id=s.id, user_id=user.id, body=body.body)
    db.add(c)
    await db.commit()
    await db.refresh(c)
    await notify.notify(db, background, s.user_id, "comment",
                        {"handle": me.handle, "title": notify.title_of(s.snapshot), "body": c.body},
                        f"/community/{s.id}", sender_id=user.id)
    return comments.out(c, profiles.public_out(me), user, s.user_id)


@router.delete("/comments/{comment_id}", status_code=204)
async def delete_comment(comment_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    c = await db.get(GhComment, comment_id)
    post = await db.get(Sub, c.submission_id) if c is not None and c.submission_id is not None else None
    if c is None or user.id not in (c.user_id, post and post.user_id):
        raise HTTPException(404, "not_found")
    await db.delete(c)
    await db.commit()
