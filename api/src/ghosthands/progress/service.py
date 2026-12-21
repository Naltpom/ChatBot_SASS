"""Enregistrement d'une séance et résumé de la progression. Un jour compte pour la série dès `STREAK_SECONDS` de
pratique ; un morceau est maîtrisé quand il a été joué en entier à 100 % du tempo ou plus."""
from datetime import date, datetime, timedelta
from typing import Iterable, Optional

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.progress.models import GhPracticeClock, GhPracticeDay, GhSongProgress
from src.models.music import MusicSheet

STREAK_SECONDS = 60
SLACK_S = 5
MASTER_TEMPO = 100
WEEK = 7
HISTORY_MAX = 365
RECENT = 20


class SessionIn(BaseModel):
    day: date
    seconds: int = Field(..., ge=1, le=3600)
    sheet_id: Optional[int] = None
    tempo: int = Field(100, ge=10, le=190)
    full_pass: bool = False


def server_day() -> date:
    return utcnow().date()


def plausible(day: date) -> bool:
    """La date du téléphone est à au plus un jour de celle du serveur (fuseaux de -12 h à +14 h)."""
    return abs((day - server_day()).days) <= 1


def streaks(days: list[date], today: date, frozen: Iterable[date] = ()) -> tuple[int, int]:
    """Série en cours (aujourd'hui, ou jusqu'à hier tant que la journée n'est pas finie) et plus longue série. Un jour
    gelé relie la série sans la faire monter."""
    have = set(days)
    covered = have | set(frozen)
    best = run = 0
    prev: Optional[date] = None
    for d in sorted(covered):
        run = (run if prev is not None and d - prev == timedelta(days=1) else 0) + (d in have)
        best = max(best, run)
        prev = d
    cur = 0
    d = today if today in covered else today - timedelta(days=1)
    while d in covered:
        cur += d in have
        d -= timedelta(days=1)
    return cur, best


async def credited(db: AsyncSession, user_id: int, declared: int, since: datetime) -> int:
    """Temps compté : le temps déclaré par l'app, borné par le temps écoulé entre le dernier envoi du compte (ou la
    connexion de l'appareil pour un premier envoi) et maintenant. Le parrainage et la série en dépendent."""
    now = utcnow()
    clock = await db.get(GhPracticeClock, user_id, with_for_update=True, populate_existing=True)
    last = max(clock.at, since) if clock is not None else since
    if clock is None:
        db.add(GhPracticeClock(user_id=user_id, at=now))
    else:
        clock.at = now
    return max(0, min(declared, int((now - last).total_seconds()) + SLACK_S))


async def record(db: AsyncSession, user_id: int, s: SessionIn) -> int:
    """Renvoie le temps total de la journée après la séance ; `s.seconds` est déjà le temps compté."""
    stmt = insert(GhPracticeDay).values(user_id=user_id, day=s.day, seconds=s.seconds)
    total = await db.scalar(stmt.on_conflict_do_update(
        index_elements=["user_id", "day"], set_={"seconds": func.least(GhPracticeDay.seconds + s.seconds, 86400)}
    ).returning(GhPracticeDay.seconds))
    if s.sheet_id is not None and await db.get(MusicSheet, s.sheet_id) is not None:
        now = utcnow()
        mastered = now if s.full_pass and s.tempo >= MASTER_TEMPO else None
        song = insert(GhSongProgress).values(user_id=user_id, sheet_id=s.sheet_id, seconds=s.seconds, best_tempo=s.tempo,
                                             mastered_at=mastered, last_at=now)
        await db.execute(song.on_conflict_do_update(index_elements=["user_id", "sheet_id"], set_={
            "seconds": GhSongProgress.seconds + s.seconds,
            "best_tempo": func.greatest(GhSongProgress.best_tempo, s.tempo),
            "mastered_at": func.coalesce(GhSongProgress.mastered_at, song.excluded.mastered_at),
            "last_at": now}))
    await db.commit()
    return int(total)


async def active_days(db: AsyncSession, user_id: int) -> list[date]:
    return list((await db.execute(select(GhPracticeDay.day).where(
        GhPracticeDay.user_id == user_id, GhPracticeDay.seconds >= STREAK_SECONDS))).scalars())


def _days(rows: dict, today: date, span: int) -> list[dict]:
    return [{"day": (today - timedelta(days=i)).isoformat(), "seconds": rows.get(today - timedelta(days=i), 0)}
            for i in range(span - 1, -1, -1)]


async def summary(db: AsyncSession, user_id: int, today: date, frozen: Iterable[date] = (),
                  full_history: bool = False) -> dict:
    """`history` couvre les 7 derniers jours sans abonnement, tout l'historique (un an au plus) avec."""
    rows = dict((await db.execute(select(GhPracticeDay.day, GhPracticeDay.seconds)
                                  .where(GhPracticeDay.user_id == user_id))).all())
    first = min(rows, default=today)
    span = min(max((today - first).days + 1, WEEK), HISTORY_MAX) if full_history else WEEK
    current, best = streaks([d for d, n in rows.items() if n >= STREAK_SECONDS], today, frozen)
    songs = (await db.execute(select(GhSongProgress, MusicSheet.piece_title)
                              .join(MusicSheet, MusicSheet.id == GhSongProgress.sheet_id)
                              .where(GhSongProgress.user_id == user_id)
                              .order_by(GhSongProgress.last_at.desc()).limit(RECENT))).all()
    mastered = await db.scalar(select(func.count()).select_from(GhSongProgress).where(
        GhSongProgress.user_id == user_id, GhSongProgress.mastered_at.is_not(None)))
    return {
        "streak": current, "best_streak": best, "streak_seconds": STREAK_SECONDS,
        "today_seconds": rows.get(today, 0), "total_seconds": sum(rows.values()),
        "week": _days(rows, today, WEEK),
        "history": _days(rows, today, span),
        "history_full": full_history,
        "mastered": mastered or 0,
        "songs": [{"sheet_id": p.sheet_id, "title": title, "seconds": p.seconds, "best_tempo": p.best_tempo,
                   "mastered": p.mastered_at is not None} for p, title in songs],
    }
