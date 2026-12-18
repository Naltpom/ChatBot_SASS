"""Favoris : un cœur sur la fiche d'un morceau du catalogue ou d'une publication, et la liste du compte. Un favori
dont la cible n'est plus visible (morceau retiré, publication masquée ou d'un compte bloqué) est omis de la liste."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import require_app_user
from src.ghosthands.favorites.models import GhFavorite
from src.ghosthands.social.common import blocked_ids
from src.ghosthands.social.posts import service as posts
from src.models.music import MusicCompositionSubmission as Sub, MusicSheet
from src.models.user import User

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-favorites"])

Kind = Literal["sheet", "post"]
MAX = 500


def _playable_sheets():
    return select(MusicSheet.id).where(MusicSheet.has_notes.is_(True), MusicSheet.published.is_(True))


async def _check(db: AsyncSession, kind: str, target_id: int, user: User) -> None:
    if kind == "post":
        await posts.find(db, target_id, user)
    elif await db.scalar(_playable_sheets().where(MusicSheet.id == target_id)) is None:
        raise HTTPException(404, "not_found")


@router.get("/favorites")
async def favorites(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(GhFavorite.kind, GhFavorite.target_id).where(GhFavorite.user_id == user.id)
                             .order_by(GhFavorite.created_at.desc(), GhFavorite.id.desc()))).all()
    sheet_ids = [t for k, t in rows if k == "sheet"]
    post_ids = [t for k, t in rows if k == "post"]
    alive = set((await db.execute(_playable_sheets().where(MusicSheet.id.in_(sheet_ids)))).scalars()) if sheet_ids else set()
    posts_out: list[dict] = []
    if post_ids:
        votes = posts.votes_subquery()
        stmt = posts.visible(select(Sub, func.coalesce(votes.c.n, 0)).outerjoin(votes, votes.c.submission_id == Sub.id),
                             await blocked_ids(db, user.id)).where(Sub.id.in_(post_ids))
        found = {s.id: (s, n) for s, n in (await db.execute(stmt)).all()}
        posts_out = await posts.outs(db, [found[i] for i in post_ids if i in found], user)
    return {"sheets": [i for i in sheet_ids if i in alive], "posts": posts_out}


@router.put("/favorites/{kind}/{target_id}", status_code=204)
async def add(kind: Kind, target_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    await _check(db, kind, target_id, user)
    if await db.scalar(select(func.count(GhFavorite.id)).where(GhFavorite.user_id == user.id)) >= MAX:
        raise HTTPException(409, "too_many_favorites")
    await db.execute(insert(GhFavorite).values(user_id=user.id, kind=kind, target_id=target_id)
                     .on_conflict_do_nothing(constraint="uq_gh_favorite"))
    await db.commit()
    return Response(status_code=204)


@router.delete("/favorites/{kind}/{target_id}", status_code=204)
async def remove(kind: Kind, target_id: int, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(GhFavorite).where(GhFavorite.user_id == user.id, GhFavorite.kind == kind,
                                              GhFavorite.target_id == target_id))
    await db.commit()
    return Response(status_code=204)
