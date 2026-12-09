"""Comparaison des versions d'essai d'un Reel Instagram : la publication principale et ses versions (`variant_of`),
une colonne par cible Instagram en essai, avec les derniers chiffres relevés de sa carte `cm_videos`.

Contrat de la réponse : `shared/cm-core/trial-compare.ts` ; route et droits : docs/CM_ROUTINES.md §11. L'accès à la
publication demandée est vérifié par l'appelant.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.cm import POST_CANCELLED, T_CANCELLED, CmPost, CmTarget, CmVideo
from src.services import cm_access
from src.services import cm_clients
from src.services import cm_service as cm

# Reel d'essai : fonction d'Instagram seule (option `trial` de ses cibles), littéral gardé.
TRIAL_PLATFORM = "instagram"
STAT_FIELDS = ("views", "reach", "avg_watch_ms", "likes", "shares", "saves", "comments")


def main_id_of(post: CmPost) -> int:
    return post.variant_of or post.id


async def _versions(db: AsyncSession, tenant, main_id: int) -> list[tuple[CmPost, CmTarget]]:
    """(publication, cible) en essai visibles, V1 (principale) d'abord, puis par id de publication et de cible."""
    posts = (await db.execute(select(CmPost).where(
        or_(CmPost.id == main_id, CmPost.variant_of == main_id), tenant.where(CmPost),
        CmPost.status != POST_CANCELLED))).scalars().all()
    by_id = {p.id: p for p in posts}
    if not by_id:
        return []
    targets = (await db.execute(select(CmTarget).where(
        CmTarget.post_id.in_(by_id), CmTarget.platform == TRIAL_PLATFORM,
        CmTarget.status != T_CANCELLED))).scalars().all()
    out = [(by_id[t.post_id], t) for t in targets
           if (t.options or {}).get("trial") and cm_access.account_allowed(tenant, t.platform, t.account_id)]
    return sorted(out, key=lambda pt: (pt[0].id != main_id, pt[0].id, pt[1].id))


async def _videos(db: AsyncSession, targets: list[CmTarget], connected: set) -> dict[int, CmVideo]:
    """Carte de chaque cible : par `target_id`, sinon par (plateforme, compte, id Instagram). Seulement pour les
    comptes `connected` du tiroir : ceux d'un compte déconnecté restent masqués jusqu'à la reconnexion."""
    targets = [t for t in targets if (t.platform, t.account_id) in connected]
    if not targets:
        return {}
    keys = [(t.platform, t.account_id, t.external_id) for t in targets if t.external_id]
    conds = [CmVideo.target_id.in_([t.id for t in targets])]
    if keys:
        conds.append(tuple_(CmVideo.platform, CmVideo.account_id, CmVideo.external_id).in_(keys))
    rows = (await db.execute(select(CmVideo).where(or_(*conds)))).scalars().all()
    by_target = {v.target_id: v for v in rows if v.target_id is not None}
    by_key = {(v.platform, v.account_id, v.external_id): v for v in rows}
    out = {}
    for t in targets:
        v = by_target.get(t.id) or (by_key.get((t.platform, t.account_id, t.external_id)) if t.external_id else None)
        if v is not None:
            out[t.id] = v
    return out


def _stats(video: Optional[CmVideo]) -> Optional[dict]:
    """`None` sans carte relevée ; sinon les chiffres tels qu'en base (`None` : pas donné par Instagram, 0 : zéro)."""
    if video is None or video.stats_updated_at is None:
        return None
    return {k: getattr(video, k) for k in STAT_FIELDS}


async def comparison(db: AsyncSession, tenant, post: CmPost) -> dict:
    """Réponse de GET /posts/{id}/variants/stats pour la principale ou l'une de ses versions."""
    main_id = main_id_of(post)
    pairs = await _versions(db, tenant, main_id)
    names = {(p, a.id): cm.account_name(p, a) for p, a in await cm.tenant_accounts(db, tenant)} if pairs else {}
    videos = await _videos(db, [t for _, t in pairs], set(names))
    versions = []
    for n, (p, t) in enumerate(pairs, start=1):
        v = videos.get(t.id)
        versions.append({
            "n": n, "post_id": p.id, "target_id": t.id, "is_main": p.id == main_id,
            "account_id": t.account_id, "account_name": names.get((t.platform, t.account_id)),
            "status": cm_clients.status_out(t.status), "scheduled_at": cm.iso(t.scheduled_at),
            "published_at": cm.iso(t.published_at or (v.published_at if v else None)),
            "url": t.url or (v.url if v else None), "external_id": t.external_id or (v.external_id if v else None),
            "video_id": v.id if v else None, "thumbnail_url": v.thumbnail_url if v else None,
            "stats_updated_at": cm.iso(v.stats_updated_at) if v else None, "stats": _stats(v),
        })
    return {"main_id": main_id, "versions": versions}
