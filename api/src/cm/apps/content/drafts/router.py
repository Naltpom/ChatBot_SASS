"""Brouillons de cm : liste, mise en attente, programmation, renvoi."""
from datetime import datetime
from typing import Optional

from fastapi import Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm import (
    POST_READY,
    T_DRAFT,
    T_INBOX,
    T_SCHEDULED,
    CmPost,
    CmTarget,
)
from src.models.user import User
from src.services import cm_events, cm_jobs, cm_journeys
from src.cm.core import access as cm_access
from src.cm.apps.content.posts import service as cm_posts
from src.services import cm_service as cm
from src.services.cm_account_stats import _account_filter
from src.cm.core.deps import cm_router, get_cm_user, tenant_index
from src.cm.apps.content.posts.access import _get_post, _get_target, _only_targets, _post_out, _target_out, _targets_of, _with_files, _with_refs
from src.cm.core.tenant import Tenant
from src.cm.core.tenant import tenant as _tenant

router = cm_router()


async def _draft_scope(db: AsyncSession, user: User, org_id: Optional[int], group_id: Optional[int]):
    tenant = await _tenant(db, user, org_id)
    accounts, names = await tenant_index(db, tenant, group_id)
    return tenant, accounts, names


def _draft_conds(tenant: Tenant, accounts) -> list:
    return [tenant.where(CmPost), CmPost.draft_at.is_not(None), CmPost.status == POST_READY,
            CmTarget.status == T_DRAFT, _account_filter(CmTarget, accounts)]


@router.get("/drafts")
async def list_drafts(org_id: Optional[int] = Query(None), group_id: Optional[int] = Query(None),
                      limit: int = Query(100, ge=1, le=200),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Brouillons du périmètre (le plus récent d'abord) : publications mises de côté, avec leurs cibles DRAFT visibles."""
    tenant, accounts, names = await _draft_scope(db, user, org_id, group_id)
    if not accounts:
        return {"items": []}
    ids = [r[0] for r in (await db.execute(
        select(CmPost.id).join(CmTarget, CmTarget.post_id == CmPost.id).where(*_draft_conds(tenant, accounts))
        .group_by(CmPost.id, CmPost.draft_at).order_by(CmPost.draft_at.desc(), CmPost.id.desc()).limit(limit))).all()]
    if not ids:
        return {"items": []}
    posts = {p.id: p for p in (await db.execute(select(CmPost).where(CmPost.id.in_(ids)))).scalars()}
    targets = await _targets_of(db, ids)
    keep = {(p, a.id) for p, a in accounts}
    out = [_post_out(posts[i], [t for t in targets.get(i, []) if (t.platform, t.account_id) in keep and t.status == T_DRAFT],
                     names, user.id) for i in ids if i in posts]
    return {"items": await _with_files(db, await _with_refs(db, out), list(posts.values()))}


@router.get("/drafts/count")
async def count_drafts(org_id: Optional[int] = Query(None), group_id: Optional[int] = Query(None),
                       db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    tenant, accounts, _ = await _draft_scope(db, user, org_id, group_id)
    if not accounts:
        return {"n": 0}
    n = (await db.execute(select(func.count(func.distinct(CmPost.id))).select_from(CmPost)
                          .join(CmTarget, CmTarget.post_id == CmPost.id).where(*_draft_conds(tenant, accounts)))).scalar() or 0
    return {"n": n}


@router.post("/posts/{post_id}/hold")
async def hold_post(post_id: int, only_targets: Optional[str] = Query(None, max_length=2000),
                    db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Met une publication programmée en brouillon : ses cibles SCHEDULED (que la personne peut modifier ;
    `only_targets` : seulement celles-ci) repassent DRAFT, rien ne part. 409 : plus rien à mettre de côté (déjà
    parti, en cours d'envoi) ou vidéo pas encore reçue."""
    only = _only_targets(only_targets)
    post, tenant = await _get_post(db, user, post_id, lock=True)
    cm_access.require(tenant, "edit")
    if post.status != POST_READY:
        raise HTTPException(status.HTTP_409_CONFLICT, "La vidéo n'est pas encore prête : réessayez dans un instant.")
    targets = (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id).with_for_update())).scalars().all()
    held = 0
    for t in targets:
        if t.status == T_SCHEDULED and cm_access.can_edit_account(tenant, t.platform, t.account_id) \
                and (only is None or t.id in only):
            t.status = T_DRAFT
            held += 1
    if not held:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication est déjà partie ou en cours d'envoi : rien à mettre en brouillon.")
    post.draft_at = utcnow()
    await db.commit()
    _, names = await tenant_index(db, tenant)
    visible = [t for t in targets if cm_access.account_allowed(tenant, t.platform, t.account_id)]
    return (await _with_files(db, await _with_refs(db, [_post_out(post, visible, names, user.id)]), [post]))[0]


class ScheduleIn(BaseModel):
    scheduled_at: Optional[datetime] = None
    now: bool = False


@router.post("/posts/{post_id}/schedule")
async def schedule_draft(post_id: int, body: ScheduleIn, db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_cm_user)):
    """Programme un brouillon : ses cibles DRAFT (que la personne peut modifier) passent SCHEDULED, à `scheduled_at`,
    tout de suite (`now`), ou sinon chacune à son heure si elle est encore à venir (400 sinon : choisir une heure)."""
    post, tenant = await _get_post(db, user, post_id, lock=True)
    targets = await cm_posts.schedule_draft(db, tenant, post, immediate=body.now, scheduled_at=body.scheduled_at)
    await cm_journeys.milestone(db, user, cm_journeys.POST_SCHEDULED)
    _, names = await tenant_index(db, tenant)
    visible = [t for t in targets if cm_access.account_allowed(tenant, t.platform, t.account_id)]
    return (await _with_files(db, await _with_refs(db, [_post_out(post, visible, names, user.id)]), [post]))[0]


@router.post("/targets/{target_id}/resend-draft")
async def resend_draft(target_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Brouillon TikTok supprimé dans l'app : renvoyé tout de suite (même vidéo, même légende, en brouillon)."""
    t, post, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    if t.status != T_INBOX:
        raise HTTPException(status.HTTP_409_CONFLICT, "Seul un brouillon envoyé dans l'app TikTok peut être renvoyé.")
    if post.status != POST_READY or not (post.media_path or post.asset_id or (post.archive or {}).get("video_id")):
        raise HTTPException(status.HTTP_409_CONFLICT, "La vidéo n'est plus disponible : recréez la publication.")
    acc = await cm.get_account(db, tenant, t.platform, t.account_id)
    if not cm.can_publish(t.platform, acc):
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce compte doit d'abord être reconnecté.")
    t.options = {**(t.options or {}), "mode": "draft"}
    t.status, t.scheduled_at = T_SCHEDULED, utcnow()
    t.fail_reason = t.error_message = t.notice = None
    t.tiktok_post_id, t.attempts = None, 0
    cm_events.emit_target(t, "scheduled")
    await db.commit()
    cm_jobs.launch(t.id)
    _, names = await tenant_index(db, tenant)
    return _target_out(t, names)
