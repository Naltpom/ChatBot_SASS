"""« Supprimer » d'une carte du planning, sur une publication DÉJÀ EN LIGNE (cm.chapote.fr et l'app).

Une personne supprime une publication publiée (cible PUBLISHED, ou vidéo relevée sur le compte) :
1. chez la plateforme quand son API le permet et que la permission est donnée (adaptateur `can_delete_published` /
   `delete_published` : Threads, Pages Facebook, YouTube avec youtube.force-ssl) ;
2. dans le planning dans tous les cas : la carte (CmVideo) est effacée et une pierre tombale (CmRemovedVideo)
   empêche le relevé de la recréer ; la cible passe CANCELLED avec `removed_at` (la routine ne la recrée pas).

Une plateforme sans API de suppression (Instagram, TikTok), ou une suppression refusée (jeton expiré…), n'empêche
pas le retrait du planning : la réponse dit de la supprimer dans l'app (`on_platform: false`, `reason`).
"""
from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import T_CANCELLED, CmRemovedVideo, CmTarget, CmVideo
from src.services import platforms

logger = logging.getLogger(__name__)

# Raisons renvoyées quand la publication reste en ligne (le front les traduit en phrase).
NO_API = "no_api"              # la plateforme ne permet pas de supprimer par API (Instagram, TikTok)
NO_PERMISSION = "no_permission"  # permission pas donnée (YouTube sans force-ssl, Threads sans threads_delete…)
FAILED = "failed"              # la plateforme a refusé (jeton expiré, réseau…)
UNKNOWN = "unknown"            # pas d'identifiant chez la plateforme


async def _delete_remote(db: AsyncSession, platform: str, account_id: int, external_id: Optional[str]) -> Optional[str]:
    """Supprime chez la plateforme ; None si c'est fait, sinon la raison (la publication reste en ligne)."""
    a = platforms.find(platform)
    if a is None or not external_id:
        return UNKNOWN
    if not a.deletes_published:
        return NO_API
    acc = await db.get(a.model, account_id)
    if acc is None or not a.can_delete_published(acc):
        return NO_PERMISSION
    try:
        await a.delete_published(db, acc, external_id)
    except Exception as e:      # erreur du client : jamais de jeton dans le log
        code = getattr(e, "code", None) or type(e).__name__
        if getattr(e, "http_status", None) == 404 or code in ("not_found", "videoNotFound"):
            return None          # déjà supprimée chez la plateforme
        logger.warning("cm : suppression %s %s refusée (%s)", platform, account_id, code)
        return FAILED
    return None


async def remove_online(db: AsyncSession, user_id: Optional[int], platform: str, account_id: int,
                        external_id: Optional[str], target: Optional[CmTarget] = None) -> dict:
    """Supprime la publication en ligne (plateforme si possible) et la retire du planning, définitivement. Commit
    à la charge de l'appelant. Rend {platform, on_platform, reason}."""
    reason = await _delete_remote(db, platform, account_id, external_id)
    now = utcnow()
    if external_id:
        exists = (await db.execute(select(CmRemovedVideo).where(
            CmRemovedVideo.platform == platform, CmRemovedVideo.account_id == account_id,
            CmRemovedVideo.external_id == external_id))).scalar_one_or_none()
        if exists is None:
            db.add(CmRemovedVideo(platform=platform, account_id=account_id, external_id=external_id,
                                  on_platform=reason is None, removed_by=user_id, removed_at=now))
        else:
            exists.on_platform = exists.on_platform or reason is None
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
    return {"platform": platform, "on_platform": reason is None, "reason": reason}
