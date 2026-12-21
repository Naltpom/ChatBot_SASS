"""Saison du mois, un classement par mode : chaque compte cumule les étoiles de sa meilleure partie du mois sur chaque
morceau. Le top 10 du mois écoulé, dans un mode au moins, garde un badge sur son profil. À égalité, le premier à avoir
atteint son total passe devant."""
from datetime import date, datetime
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.game.models import GhSeasonScore
from src.ghosthands.social.models import GhProfile
from src.models.user import User

PARIS = ZoneInfo("Europe/Paris")
TOP = 10


def month_of(now: Optional[datetime] = None) -> date:
    return (now or datetime.now(PARIS)).astimezone(PARIS).date().replace(day=1)


def previous(month: date) -> date:
    return month.replace(year=month.year - 1, month=12) if month.month == 1 else month.replace(month=month.month - 1)


async def record(db: AsyncSession, user_id: int, song: str, level: str, stars: int) -> None:
    """À appeler avant le commit du score : ne garde que mieux que la meilleure partie du mois."""
    if stars <= 0:
        return
    stmt = insert(GhSeasonScore).values(user_id=user_id, month=month_of(), song=song, level=level, stars=stars,
                                        updated_at=utcnow())
    await db.execute(stmt.on_conflict_do_update(
        index_elements=["user_id", "month", "song", "level"],
        set_={"stars": stmt.excluded.stars, "updated_at": stmt.excluded.updated_at},
        where=GhSeasonScore.stars < stmt.excluded.stars))


def _ranked(month: date):
    totals = (select(GhSeasonScore.user_id, GhSeasonScore.level, func.sum(GhSeasonScore.stars).label("stars"),
                     func.max(GhSeasonScore.updated_at).label("reached"))
              .where(GhSeasonScore.month == month).group_by(GhSeasonScore.user_id, GhSeasonScore.level).subquery())
    return (select(totals.c.user_id, totals.c.level, totals.c.stars, GhProfile.handle,
                   func.row_number().over(partition_by=totals.c.level,
                                          order_by=(totals.c.stars.desc(), totals.c.reached)).label("rank"),
                   func.count().over(partition_by=totals.c.level).label("total"))
            .join(GhProfile, GhProfile.user_id == totals.c.user_id)
            .where(GhProfile.hidden_at.is_(None)).subquery())


async def board(db: AsyncSession, level: str, user: Optional[User]) -> dict:
    month = month_of()
    ranked = _ranked(month)
    mode = select(ranked).where(ranked.c.level == level)
    rows = (await db.execute(mode.where(ranked.c.rank <= TOP).order_by(ranked.c.rank))).all()

    def entry(r) -> dict:
        return {"rank": r.rank, "handle": r.handle, "stars": int(r.stars), "mine": user is not None and r.user_id == user.id}

    me = None
    if user is not None:
        mine = (await db.execute(mode.where(ranked.c.user_id == user.id))).first()
        me = entry(mine) if mine is not None else None
    return {"month": month.isoformat()[:7], "level": level, "total": rows[0].total if rows else 0,
            "top": [entry(r) for r in rows], "me": me}


async def badge(db: AsyncSession, user_id: int) -> Optional[dict]:
    """Meilleure place du compte dans un top 10 du mois écoulé, avec son mode, sinon None."""
    month = previous(month_of())
    ranked = _ranked(month)
    best = (await db.execute(select(ranked.c.rank, ranked.c.level)
                             .where(ranked.c.user_id == user_id, ranked.c.rank <= TOP)
                             .order_by(ranked.c.rank, ranked.c.level).limit(1))).first()
    return {"month": month.isoformat()[:7], "rank": best.rank, "level": best.level} if best is not None else None
