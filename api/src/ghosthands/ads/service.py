"""Pubs récompensées d'un compte gratuit : 3 par jour (heure de Paris), chacune ouvre un morceau du catalogue en entier
pendant 24 h ou une partie d'un mode abonné. Seuls les rappels signés par Google comptent ; le téléphone ne fait que
lire l'état."""
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.ghosthands.ads.models import GhAdReward
from src.ghosthands.catalog.today import PARIS
from src.ghosthands.core.auth import entitlement
from src.models.music import MusicSheet
from src.models.user import User

DAILY = 3
SONG_FOR = timedelta(hours=24)
RUN_FOR = timedelta(hours=24)
LOCK_CLASS = 0x6E12


def _day():
    return datetime.now(PARIS).date()


async def _used_today(db: AsyncSession, user_id: int) -> int:
    return int(await db.scalar(select(func.count()).select_from(GhAdReward).where(
        GhAdReward.user_id == user_id, GhAdReward.day == _day())))


def _reward(custom_data: str) -> Optional[tuple[str, Optional[int]]]:
    if custom_data == "run":
        return "run", None
    kind, _, sheet = custom_data.partition(":")
    return ("song", int(sheet)) if kind == "song" and sheet.isdigit() else None


async def grant(db: AsyncSession, params: dict[str, str]) -> None:
    """Enregistre un rappel signé. Un rappel rejoué, au-delà du quota du jour, d'un compte ou d'un morceau inconnu ne
    donne rien. Valide la transaction."""
    reward = _reward(params.get("custom_data", ""))
    user_id = params.get("user_id", "")
    txid = params.get("transaction_id", "")[:64]
    if reward is None or not user_id.isdigit() or not txid or await db.get(User, int(user_id)) is None:
        return
    kind, sheet_id = reward
    if sheet_id is not None and await db.scalar(select(MusicSheet.id).where(
            MusicSheet.id == sheet_id, MusicSheet.has_notes.is_(True), MusicSheet.published.is_(True))) is None:
        return
    uid = int(user_id)
    await db.execute(select(func.pg_advisory_xact_lock(LOCK_CLASS, uid)))
    if await _used_today(db, uid) < DAILY:
        await db.execute(insert(GhAdReward).values(transaction_id=txid, user_id=uid, kind=kind, sheet_id=sheet_id,
                                                   day=_day(), created_at=utcnow()).on_conflict_do_nothing())
    await db.commit()


async def song_until(db: AsyncSession, user: Optional[User], sheet_id: int) -> Optional[datetime]:
    """Fin de l'accès au morceau entier ouvert par une pub, s'il court encore."""
    if user is None:
        return None
    since = await db.scalar(select(func.max(GhAdReward.created_at)).where(
        GhAdReward.user_id == user.id, GhAdReward.kind == "song", GhAdReward.sheet_id == sheet_id,
        GhAdReward.created_at > utcnow() - SONG_FOR))
    return since + SONG_FOR if since else None


def _open_runs(user_id: int):
    return (GhAdReward.user_id == user_id, GhAdReward.kind == "run", GhAdReward.used_at.is_(None),
            GhAdReward.created_at > utcnow() - RUN_FOR)


async def take_run(db: AsyncSession, user_id: int) -> bool:
    """Prend une partie offerte par une pub, la plus ancienne. Ne valide pas la transaction."""
    row = await db.scalar(select(GhAdReward).where(*_open_runs(user_id)).order_by(GhAdReward.id).limit(1)
                          .with_for_update(skip_locked=True))
    if row is None:
        return False
    row.used_at = utcnow()
    return True


async def state(db: AsyncSession, user_id: int) -> dict:
    runs = await db.scalar(select(func.count()).select_from(GhAdReward).where(*_open_runs(user_id)))
    return {"left": max(0, DAILY - await _used_today(db, user_id)), "daily": DAILY, "runs": int(runs),
            "test": not settings.GHOSTHANDS_ADS_LIVE}


async def feed_plan(db: AsyncSession, user: Optional[User]) -> Optional[dict]:
    """Place des pubs natives dans le fil : aucune pour un abonné Joueur ou Créateur."""
    if not settings.GHOSTHANDS_FEED_AD_EVERY or (await entitlement(db, user))["plan"] is not None:
        return None
    return {"first": settings.GHOSTHANDS_FEED_AD_FIRST, "every": settings.GHOSTHANDS_FEED_AD_EVERY,
            "test": not settings.GHOSTHANDS_ADS_LIVE, "android": settings.GHOSTHANDS_FEED_AD_UNIT_ANDROID or None,
            "ios": settings.GHOSTHANDS_FEED_AD_UNIT_IOS or None}
