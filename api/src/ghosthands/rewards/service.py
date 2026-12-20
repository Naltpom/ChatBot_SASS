"""Points, gels de série et anneaux d'avatar. Les points se gagnent en jouant et ne s'achètent jamais ; ils paient des
gels, des parties des modes abonnés pour un compte gratuit et des anneaux d'avatar, jamais un like, un commentaire ou
un vote."""
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.progress import service as progress
from src.ghosthands.progress.models import GhSongProgress
from src.ghosthands.rewards.models import GhFreeze, GhPoints
from src.ghosthands.social.models import GhProfile
from src.models.music import MusicSheet

DAILY_MINUTES = 30
FULL_PASS = 5
MASTERED = 50
DAILY_PASSES = 5
PASS_SECONDS = 20
MILESTONES = {3: 20, 7: 50, 14: 80, 30: 200, 60: 300, 100: 500, 365: 1000}
FREEZE_EVERY = 7
MAX_FREEZES = 2
COSTS = {"freeze": 200, "run": 30, "ring": 300}
RINGS = ("amber", "sky", "violet", "rose", "mint")
MOMENTS = ("milestone", "mastered", "freeze_used", "freeze_won")
LOCK_CLASS = 0x6E10


class NotEnough(Exception):
    pass


@dataclass
class Days:
    """Jours joués (au moins `STREAK_SECONDS`) et jours gelés d'un compte, après la pose des gels dus."""
    played: set[date]
    frozen: set[date]

    def streak(self, today: date) -> tuple[int, int]:
        return progress.streaks(list(self.played), today, self.frozen)


async def _lock(db: AsyncSession, user_id: int) -> None:
    """Un achat lit le solde puis écrit : deux achats du même compte passent l'un après l'autre."""
    await db.execute(select(func.pg_advisory_xact_lock(LOCK_CLASS, user_id)))


async def _add(db: AsyncSession, user_id: int, amount: int, reason: str, ref: str) -> bool:
    row = await db.execute(insert(GhPoints).values(user_id=user_id, amount=amount, reason=reason, ref=ref,
                                                   created_at=utcnow())
                           .on_conflict_do_nothing(constraint="uq_gh_points").returning(GhPoints.id))
    return row.first() is not None


async def balance(db: AsyncSession, user_id: int) -> int:
    return int(await db.scalar(select(func.coalesce(func.sum(GhPoints.amount), 0)).where(GhPoints.user_id == user_id)))


async def spend(db: AsyncSession, user_id: int, cost: int, reason: str, ref: str) -> None:
    """Débite `cost` points ou lève NotEnough ; ne valide pas la transaction."""
    await _lock(db, user_id)
    if await balance(db, user_id) < cost:
        raise NotEnough()
    await _add(db, user_id, -cost, reason, ref)


async def owned_freezes(db: AsyncSession, user_id: int) -> int:
    return int(await db.scalar(select(func.count()).select_from(GhFreeze).where(
        GhFreeze.user_id == user_id, GhFreeze.used_day.is_(None))))


async def _grant_freeze(db: AsyncSession, user_id: int, source: str, ref: str) -> bool:
    if await owned_freezes(db, user_id) >= MAX_FREEZES:
        return False
    row = await db.execute(insert(GhFreeze).values(user_id=user_id, source=source, ref=ref, earned_at=utcnow())
                           .on_conflict_do_nothing(constraint="uq_gh_freezes").returning(GhFreeze.id))
    return row.first() is not None


async def _frozen(db: AsyncSession, user_id: int) -> set[date]:
    return set((await db.execute(select(GhFreeze.used_day).where(
        GhFreeze.user_id == user_id, GhFreeze.used_day.is_not(None)))).scalars())


def _gap(days: Days, today: date) -> list[date]:
    before = [d for d in days.played | days.frozen if d < today]
    return [max(before) + timedelta(days=i) for i in range(1, (today - max(before)).days)] if before else []


async def settle(db: AsyncSession, user_id: int, today: date) -> Days:
    """Charge les jours du compte et pose les gels gardés sur les jours manqués entre le dernier jour couvert et
    aujourd'hui, s'il y en a assez pour tous ; sinon la série est perdue et les gels restent."""
    days = Days(set(await progress.active_days(db, user_id)), await _frozen(db, user_id))
    if not 0 < len(_gap(days, today)) <= MAX_FREEZES:
        return days
    await _lock(db, user_id)
    days.frozen = await _frozen(db, user_id)
    gap = _gap(days, today)
    free = list((await db.execute(select(GhFreeze).where(GhFreeze.user_id == user_id, GhFreeze.used_day.is_(None))
                                  .order_by(GhFreeze.earned_at).limit(MAX_FREEZES).with_for_update())).scalars())
    if not gap or len(free) < len(gap):
        await db.commit()
        return days
    for f, day in zip(free, gap):
        f.used_day = day
        days.frozen.add(day)
        await _add(db, user_id, 0, "freeze_used", day.isoformat())
    await db.commit()
    return days


async def weekly_freeze(db: AsyncSession, user_id: int, today: date) -> None:
    """Un gel offert par semaine aux abonnés Joueur et Créateur. Valide la transaction."""
    year, week, _ = today.isocalendar()
    if await _grant_freeze(db, user_id, "weekly", f"{year}-W{week:02d}"):
        await db.commit()


async def _passes(db: AsyncSession, user_id: int, day: date) -> int:
    return int(await db.scalar(select(func.count()).select_from(GhPoints).where(
        GhPoints.user_id == user_id, GhPoints.reason == "full_pass", GhPoints.ref.like(f"%:{day.isoformat()}"))))


async def after_practice(db: AsyncSession, user_id: int, days: Days, s: progress.SessionIn, day_seconds: int) -> None:
    """Points du jour (une minute = un point, plafonné), passage complet, morceau maîtrisé, paliers de série et gel
    gagné tous les 7 jours. Rejouable : chaque gain a sa référence. `full_pass` vient du téléphone : il ne paie que
    sur une séance réellement jouée (`s.seconds` est le temps compté) d'un morceau du catalogue suivi par
    `progress.record`, `DAILY_PASSES` fois par jour au plus ; la maîtrise paie une fois, quand `record` l'a posée.
    Valide la transaction."""
    day = s.day.isoformat()
    if minutes := min(DAILY_MINUTES, day_seconds // 60):
        stmt = insert(GhPoints).values(user_id=user_id, amount=minutes, reason="practice", ref=day, created_at=utcnow())
        await db.execute(stmt.on_conflict_do_update(constraint="uq_gh_points",
                                                    set_={"amount": func.greatest(GhPoints.amount, stmt.excluded.amount)}))
    song = s.sheet_id is not None and await db.scalar(select(GhSongProgress.mastered_at.is_not(None)).where(
        GhSongProgress.user_id == user_id, GhSongProgress.sheet_id == s.sheet_id))
    if s.full_pass and song is not None and s.seconds >= PASS_SECONDS:
        if await _passes(db, user_id, s.day) < DAILY_PASSES:
            await _add(db, user_id, FULL_PASS, "full_pass", f"{s.sheet_id}:{day}")
        if song:
            await _add(db, user_id, MASTERED, "mastered", str(s.sheet_id))
    if day_seconds >= progress.STREAK_SECONDS:
        days.played.add(s.day)
        run, _ = days.streak(s.day)
        if run in MILESTONES:
            await _add(db, user_id, MILESTONES[run], "milestone", f"{run}:{day}")
        if run and run % FREEZE_EVERY == 0 and await _grant_freeze(db, user_id, "streak", day) and run not in MILESTONES:
            await _add(db, user_id, 0, "freeze_won", f"{run}:{day}")
    await db.commit()


async def moment(db: AsyncSession, user_id: int) -> Optional[dict]:
    """Le dernier moment fort pas encore montré : palier de série, morceau maîtrisé, gel gagné ou posé."""
    row = await db.scalar(select(GhPoints).where(GhPoints.user_id == user_id, GhPoints.reason.in_(MOMENTS),
                                                 GhPoints.seen_at.is_(None)).order_by(GhPoints.id.desc()).limit(1))
    if row is None:
        return None
    out = {"id": row.id, "kind": row.reason, "points": row.amount, "n": None, "title": None}
    if row.reason in ("milestone", "freeze_won"):
        out["n"] = int(row.ref.split(":")[0])
    elif row.reason == "mastered":
        out["title"] = await db.scalar(select(MusicSheet.piece_title).where(MusicSheet.id == int(row.ref)))
    return out


async def seen(db: AsyncSession, user_id: int, moment_id: int) -> None:
    await db.execute(update(GhPoints).where(GhPoints.user_id == user_id, GhPoints.id <= moment_id,
                                            GhPoints.reason.in_(MOMENTS), GhPoints.seen_at.is_(None))
                     .values(seen_at=utcnow()))
    await db.commit()


async def bought_rings(db: AsyncSession, user_id: int) -> list[str]:
    bought = set((await db.execute(select(GhPoints.ref).where(GhPoints.user_id == user_id,
                                                              GhPoints.reason == "ring"))).scalars())
    return [r for r in RINGS if r in bought]


async def set_ring(db: AsyncSession, profile: GhProfile, ring: Optional[str]) -> None:
    """Choisit un anneau, l'achète au premier choix, ou l'enlève avec None. Lève NotEnough. Valide la transaction."""
    if ring is not None and ring not in await bought_rings(db, profile.user_id):
        await spend(db, profile.user_id, COSTS["ring"], "ring", ring)
    profile.ring = ring
    await db.commit()


async def buy_freeze(db: AsyncSession, user_id: int) -> None:
    """Lève NotEnough, ou ValueError quand les gels sont déjà au maximum. Valide la transaction."""
    ref = utcnow().strftime("%Y%m%d%H%M%S%f")
    await spend(db, user_id, COSTS["freeze"], "freeze", ref)
    if not await _grant_freeze(db, user_id, "points", ref):
        await db.rollback()
        raise ValueError("freezes_full")
    await db.commit()


async def state(db: AsyncSession, user_id: int, days: Days, today: date) -> dict:
    week = [today - timedelta(days=i) for i in range(progress.WEEK - 1, -1, -1)]
    profile = await db.get(GhProfile, user_id)
    return {"ring": profile.ring if profile else None, "points": await balance(db, user_id), "freezes": await owned_freezes(db, user_id),
            "max_freezes": MAX_FREEZES, "frozen": [d.isoformat() for d in week if d in days.frozen],
            "moment": await moment(db, user_id), "rings": await bought_rings(db, user_id), "all_rings": list(RINGS),
            "costs": COSTS}
