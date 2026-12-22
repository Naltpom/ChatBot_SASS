from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.ads import service as ads
from src.ghosthands.core.auth import app_user, music_admin, require_app_user
from src.ghosthands.feed import service
from src.ghosthands.feed.models import STYLES, GhSheetLike, GhSheetTraits
from src.ghosthands.social.comments import service as comments
from src.ghosthands.social.models import GhComment
from src.ghosthands.social.posts import service as posts
from src.ghosthands.social.profiles import service as profiles
from src.models.music import MusicSheet
from src.models.user import User
from src.services.rate_limit import RateLimiter
from src.services.user_apps import client_ip

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-feed"])
admin_router = APIRouter(prefix="/api/admin/music/feed", tags=["admin-ghosthands-feed"],
                         dependencies=[Depends(music_admin)])
events_limiter = RateLimiter("rl:ghfeedev:", 240, 3600)
# `install_id` est choisi par le téléphone : l'adresse borne aussi, large pour un réseau partagé.
events_ip_limiter = RateLimiter("rl:ghfeedevip:", 2400, 3600)
like_limiter = RateLimiter("rl:ghvote:", 300, 3600)
comment_limiter = RateLimiter("rl:ghcomment:", 30, 3600)


class StyleIn(BaseModel):
    style: Optional[str] = Field(None, max_length=24)


@router.get("/feed")
async def feed(tab: service.Tab = "foryou", skip: Optional[str] = Query(None, max_length=4000),
               install_id: Optional[str] = Query(None, max_length=40), instrument: Optional[str] = Query(None, max_length=200),
               level: Optional[int] = Query(None, ge=1, le=5),
               user: Optional[User] = Depends(app_user), db: AsyncSession = Depends(get_db)):
    seen = service.parse_skip(skip)
    if tab == "friends":
        page = await service.friends_tab(db, user, seen)
    elif tab == "top":
        page = await service.top_tab(db, user, seen)
    else:
        page = await service.for_you(db, user, install_id, seen, service.parse_instruments(instrument), level)
    return {**page, "ads": await ads.feed_plan(db, user)}


@router.post("/feed/events", status_code=204)
async def events(body: service.EventsIn, request: Request, user: Optional[User] = Depends(app_user), db: AsyncSession = Depends(get_db)):
    if not (await events_ip_limiter.check(client_ip(request)) and await events_limiter.check(body.install_id)):
        raise HTTPException(429, "too_many_requests")
    await service.record(db, body, user.id if user else None)
    return Response(status_code=204)


@router.get("/feed/{item}/likers")
async def likers(item: str, user: Optional[User] = Depends(app_user), db: AsyncSession = Depends(get_db)):
    kind, item_id = service.parse_key(item)
    if kind == "s":
        await service.sheet_or_404(db, item_id)
    else:
        await posts.find(db, item_id, user)
    return await service.likers(db, user, kind, item_id)


async def _like_state(db: AsyncSession, user: User, sheet_id: int) -> dict:
    n = await service.like_counts(db, [sheet_id], [])
    mine = await service.liked_keys(db, user, [sheet_id], [])
    key = service.key_of("s", sheet_id)
    return {"likes": n.get(key, 0), "liked": key in mine}


@router.put("/sheets/{sheet_id}/like")
async def like_sheet(sheet_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    s = await service.sheet_or_404(db, sheet_id)
    if not await like_limiter.check(f"u:{user.id}"):
        raise HTTPException(429, "too_many_votes")
    await db.execute(insert(GhSheetLike).values(sheet_id=s.id, user_id=user.id).on_conflict_do_nothing())
    await db.commit()
    return await _like_state(db, user, s.id)


@router.delete("/sheets/{sheet_id}/like")
async def unlike_sheet(sheet_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    s = await service.sheet_or_404(db, sheet_id)
    await db.execute(delete(GhSheetLike).where(GhSheetLike.sheet_id == s.id, GhSheetLike.user_id == user.id))
    await db.commit()
    return await _like_state(db, user, s.id)


@router.get("/sheets/{sheet_id}/comments")
async def sheet_comments(sheet_id: int, before: Optional[int] = None, user: Optional[User] = Depends(app_user),
                         db: AsyncSession = Depends(get_db)):
    s = await service.sheet_or_404(db, sheet_id)
    return await comments.page(db, None, None, user, before, sheet_id=s.id)


@router.post("/sheets/{sheet_id}/comments", status_code=201)
async def add_sheet_comment(sheet_id: int, body: comments.CommentIn, user: User = Depends(require_app_user),
                            db: AsyncSession = Depends(get_db)):
    me = await profiles.require(db, user)
    s = await service.sheet_or_404(db, sheet_id)
    if not await comment_limiter.check(f"u:{user.id}"):
        raise HTTPException(429, "too_many_comments")
    c = GhComment(sheet_id=s.id, user_id=user.id, body=body.body)
    db.add(c)
    await db.commit()
    await db.refresh(c)
    return comments.out(c, profiles.public_out(me), user, None)


@admin_router.get("/styles")
async def styles(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(MusicSheet.id, MusicSheet.piece_title, MusicSheet.composer, GhSheetTraits.style)
                             .outerjoin(GhSheetTraits, GhSheetTraits.sheet_id == MusicSheet.id)
                             .where(MusicSheet.has_notes.is_(True)).order_by(MusicSheet.piece_title))).all()
    return {"styles": list(STYLES), "sheets": [{"id": i, "title": t, "composer": c, "style": st} for i, t, c, st in rows]}


@admin_router.put("/styles/{sheet_id}", status_code=204)
async def put_style(sheet_id: int, body: StyleIn, db: AsyncSession = Depends(get_db)):
    if body.style is not None and body.style not in STYLES:
        raise HTTPException(422, "unknown_style")
    s = await db.get(MusicSheet, sheet_id)
    if s is None:
        raise HTTPException(404, "not_found")
    await service.set_style(db, s, body.style)
    return Response(status_code=204)
