from typing import Optional

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.ghosthands.social.common import blocked_ids, iso
from src.ghosthands.social.models import GhComment
from src.ghosthands.social.profiles import service as profiles
from src.models.user import User

PAGE = 30


class CommentIn(BaseModel):
    body: str = Field(..., max_length=500)

    @field_validator("body")
    @classmethod
    def _text(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("empty")
        return v


def out(c: GhComment, author: Optional[dict], viewer: Optional[User], post_author_id: Optional[int]) -> dict:
    mine = viewer is not None and viewer.id == c.user_id
    return {"id": c.id, "body": c.body, "author": author, "created_at": iso(c.created_at), "mine": mine,
            "can_delete": mine or (viewer is not None and viewer.id == post_author_id)}


async def page(db: AsyncSession, submission_id: Optional[int], post_author_id: Optional[int], viewer: Optional[User],
               before: Optional[int], sheet_id: Optional[int] = None) -> dict:
    """Commentaires d'une publication, ou d'un morceau du catalogue avec `sheet_id`."""
    target = GhComment.sheet_id == sheet_id if sheet_id is not None else GhComment.submission_id == submission_id
    stmt = select(GhComment).where(target, GhComment.hidden_at.is_(None))
    hidden = await blocked_ids(db, viewer and viewer.id)
    if hidden:
        stmt = stmt.where(GhComment.user_id.notin_(hidden))
    if before:
        stmt = stmt.where(GhComment.id < before)
    rows = (await db.execute(stmt.order_by(GhComment.id.desc()).limit(PAGE + 1))).scalars().all()
    more = len(rows) > PAGE
    rows = rows[:PAGE]
    names = await profiles.authors(db, {c.user_id for c in rows})
    items = [out(c, names.get(c.user_id), viewer, post_author_id) for c in rows if c.user_id in names]
    return {"items": items, "next_before": rows[-1].id if more else None}
