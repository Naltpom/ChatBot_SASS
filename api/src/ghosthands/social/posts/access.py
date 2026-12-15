"""Qui peut jouer une publication : tout le monde tant que l'offre joueur n'existe pas ; ensuite un abonné, l'auteur,
et pour chaque créateur un morceau ouvert à tous (choisi sur son profil, sinon le plus ancien) et ses morceaux élus."""
from typing import Iterable, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.ghosthands.core.auth import plan_of
from src.ghosthands.social.models import GhDailyPick, GhProfile
from src.models.music import SUBMISSION_DECLINED, MusicCompositionSubmission as Sub
from src.models.user import User


async def free_ids(db: AsyncSession, author_ids: set[int]) -> set[int]:
    if not author_ids:
        return set()
    chosen = dict((await db.execute(select(GhProfile.user_id, GhProfile.free_submission_id).where(
        GhProfile.user_id.in_(author_ids), GhProfile.free_submission_id.is_not(None)))).all())
    rest = author_ids - chosen.keys()
    oldest = (await db.execute(select(func.min(Sub.id)).where(Sub.user_id.in_(rest), Sub.status != SUBMISSION_DECLINED)
                               .group_by(Sub.user_id))).scalars().all() if rest else []
    return set(chosen.values()) | set(oldest)


async def playable_ids(db: AsyncSession, viewer: Optional[User], subs: Iterable[Sub]) -> set[int]:
    subs = list(subs)
    if not settings.GHOSTHANDS_PLAYER_PRODUCT or await plan_of(db, viewer) is not None:
        return {s.id for s in subs}
    ids = {s.id for s in subs}
    elected = set((await db.execute(select(GhDailyPick.submission_id).where(GhDailyPick.submission_id.in_(ids))))
                  .scalars()) if ids else set()
    free = await free_ids(db, {s.user_id for s in subs})
    mine = {s.id for s in subs if viewer is not None and s.user_id == viewer.id}
    return ids & (elected | free | mine)
