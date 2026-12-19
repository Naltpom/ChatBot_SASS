from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.ghosthands.core.auth import app_user
from src.ghosthands.social.common import blocked_ids
from src.ghosthands.social.models import GhDailyPick
from src.ghosthands.social.posts import service as posts
from src.models.music import MusicCompositionSubmission as Sub
from src.models.user import User

router = APIRouter(prefix="/api/music/app", tags=["ghosthands-social"])
PAGE = 30


@router.get("/hall-of-fame")
async def hall_of_fame(offset: int = 0, user: Optional[User] = Depends(app_user), db: AsyncSession = Depends(get_db)):
    """Morceaux élus par la communauté, du plus récent au plus ancien."""
    offset = max(0, offset)
    votes = posts.votes_subquery()
    stmt = posts.visible(select(GhDailyPick, Sub, func.coalesce(votes.c.n, 0)).join(Sub, Sub.id == GhDailyPick.submission_id)
                         .outerjoin(votes, votes.c.submission_id == Sub.id), await blocked_ids(db, user.id if user else None))
    rows = (await db.execute(stmt.order_by(GhDailyPick.day.desc()).offset(offset).limit(PAGE + 1))).all()
    items = await posts.outs(db, [(s, n) for _, s, n in rows[:PAGE]], user)
    return {"items": items, "next_offset": offset + PAGE if len(rows) > PAGE else None}

