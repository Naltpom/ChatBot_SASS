"""« Supprimer » d'une carte du planning, sur une publication DÉJÀ EN LIGNE (cm.chapote.fr et l'app).

Supprimer = retirer du calendrier SEULEMENT : rien n'est supprimé chez la plateforme (la publication reste en ligne
sur Instagram, TikTok, YouTube, Threads, Facebook). Dans Chapote, c'est définitif :
- la carte (CmVideo) est effacée et une pierre tombale (CmRemovedVideo) empêche le relevé de la recréer ;
- la cible passe CANCELLED avec `removed_at` : la routine ne la recrée pas.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import T_CANCELLED, CmRemovedVideo, CmTarget, CmVideo
from src.services import cm_events


async def remove_online(db: AsyncSession, user_id: Optional[int], platform: str, account_id: int,
                        external_id: Optional[str], target: Optional[CmTarget] = None) -> dict:
    """Retire la publication en ligne du calendrier, définitivement (rien chez la plateforme). Commit à la charge
    de l'appelant. Rend {platform}."""
    now = utcnow()
    if external_id:
        exists = (await db.execute(select(CmRemovedVideo.id).where(
            CmRemovedVideo.platform == platform, CmRemovedVideo.account_id == account_id,
            CmRemovedVideo.external_id == external_id))).scalar_one_or_none()
        if exists is None:
            db.add(CmRemovedVideo(platform=platform, account_id=account_id, external_id=external_id,
                                  removed_by=user_id, removed_at=now))
        await db.execute(delete(CmVideo).where(CmVideo.platform == platform, CmVideo.account_id == account_id,
                                               CmVideo.external_id == external_id))
    targets = [target] if target is not None else []
    if external_id:
        targets += [t for t in (await db.execute(select(CmTarget).where(
            CmTarget.platform == platform, CmTarget.account_id == account_id,
            CmTarget.external_id == external_id))).scalars().all() if target is None or t.id != target.id]
    for t in targets:
        t.status = T_CANCELLED
        t.removed_at = t.removed_at or now
        cm_events.emit_target(t, "removed")
    return {"platform": platform}
