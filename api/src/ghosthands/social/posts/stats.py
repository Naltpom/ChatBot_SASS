"""Statistiques d'une publication pour son auteur, sur les 90 jours d'événements gardés : écoutes et likes pour tous,
fins d'écoute, joueurs du jeu et courbe des écoutes par jour en plus pour le Créateur."""
from datetime import timedelta

from sqlalchemy import cast, Date, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.feed.models import GhFeedEvent
from src.ghosthands.game.models import GhGameScore
from src.models.music import MusicCompositionSubmission as Sub, MusicCompositionVote as Vote

CURVE_DAYS = 30


async def of(db: AsyncSession, s: Sub, full: bool) -> dict:
    key = f"p{s.id}"
    views = await db.scalar(select(func.count()).where(GhFeedEvent.item == key, GhFeedEvent.action == "view"))
    likes = await db.scalar(select(func.count()).select_from(Vote).where(Vote.submission_id == s.id))
    out = {"views": int(views or 0), "likes": int(likes or 0), "full": full}
    if not full:
        return out
    done = await db.scalar(select(func.count()).where(GhFeedEvent.item == key, GhFeedEvent.action == "done"))
    players = await db.scalar(select(func.count(func.distinct(GhGameScore.user_id))).where(GhGameScore.post_id == s.id))
    today = utcnow().date()
    since = today - timedelta(days=CURVE_DAYS - 1)
    day = cast(GhFeedEvent.at, Date)
    per_day = dict((await db.execute(select(day, func.count()).where(
        GhFeedEvent.item == key, GhFeedEvent.action == "view", day >= since).group_by(day))).all())
    curve = [{"day": (since + timedelta(days=i)).isoformat(), "views": int(per_day.get(since + timedelta(days=i), 0))}
             for i in range(CURVE_DAYS)]
    return {**out, "completes": int(done or 0), "players": int(players or 0), "curve": curve}
