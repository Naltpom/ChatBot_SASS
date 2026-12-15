"""Publication par la routine Claude (jeton de service) : cibles dues, réservation, résultat, chiffres."""
from datetime import datetime, timedelta
from typing import Optional

from fastapi import Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm import (
    IG_MODE_API,
    IG_MODE_ROUTINE,
    POST_READY,
    T_AWAITING_ROUTINE,
    T_PUBLISHED,
    T_ROUTINE_CLAIMED,
    T_SCHEDULED,
    CmPost,
    CmTarget,
    InstagramAccount,
)
from src.models.user import User
from src.services import cm_events, cm_jobs
from src.cm.core import access as cm_access
from src.cm.apps.content.posts import store as cm_post_store
from src.services import cm_service as cm
from src.cm.core.deps import cm_router, get_routine_user
from src.cm.apps.content.posts.access import _get_target
from src.cm.core.tenant import tenant as _tenant
from src.services.instagram_service import _clean_username

router = cm_router()


async def _routine_target(db: AsyncSession, user: User, target_id: int) -> tuple[CmTarget, CmPost, InstagramAccount]:
    t, post, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    # Routine Claude : mode propre aux comptes Instagram (InstagramAccount.mode), littéral gardé.
    acc = await db.get(InstagramAccount, t.account_id) if t.platform == "instagram" else None
    if acc is None or acc.mode != IG_MODE_ROUTINE:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    return t, post, acc


def _routine_out(t: CmTarget, post: CmPost, acc: InstagramAccount) -> dict:
    o = t.options or {}
    return {
        "id": t.id, "status": t.status, "username": acc.username, "account_id": acc.id,
        "scheduled_at": cm.iso(t.scheduled_at), "title": post.title, "caption": o.get("caption") or "",
        "share_to_feed": o.get("share_to_feed", True), "thumb_offset_ms": o.get("thumb_offset_ms"),
        "collaborators": o.get("collaborators") or [],
        "duration_sec": post.duration_sec, "video_size": post.video_size, "mime_type": post.mime_type,
        "video_url": f"/api/cm/routine/targets/{t.id}/video" if post.media_path else None,
    }


@router.get("/routine/due")
async def routine_due(org_id: Optional[int] = Query(None), ahead_minutes: int = Query(0, ge=0, le=1440),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_routine_user)):
    """Publications Instagram à faire par la routine : arrivées à leur heure (AWAITING_ROUTINE),
    prises en charge non confirmées, et celles prévues dans les `ahead_minutes` à venir."""
    tenant = await _tenant(db, user, org_id)
    accounts = {a.id: a for a in (await db.execute(select(InstagramAccount).where(
        tenant.where(InstagramAccount), InstagramAccount.mode == IG_MODE_ROUTINE,
        InstagramAccount.revoked_at.is_(None)))).scalars().all()
        if cm_access.account_allowed(tenant, "instagram", a.id)}
    if not accounts:
        return []
    # Les cibles arrivées à leur heure passent d'abord en AWAITING_ROUTINE (routine : Instagram seul).
    now = utcnow()
    due = (await db.execute(select(CmTarget.id).where(
        CmTarget.platform == "instagram", CmTarget.account_id.in_(list(accounts)),
        CmTarget.status == T_SCHEDULED, CmTarget.scheduled_at <= now))).scalars().all()
    for target_id in due:
        await cm_jobs.dispatch_target(db, target_id)
    rows = (await db.execute(select(CmTarget).where(
        CmTarget.platform == "instagram", CmTarget.account_id.in_(list(accounts)),
        (CmTarget.status.in_((T_AWAITING_ROUTINE, T_ROUTINE_CLAIMED)))
        | ((CmTarget.status == T_SCHEDULED) & (CmTarget.scheduled_at <= now + timedelta(minutes=ahead_minutes))))
        .order_by(CmTarget.scheduled_at))).scalars().all()
    out = []
    for t in rows:
        post = await db.get(CmPost, t.post_id)
        if post is not None and post.status == POST_READY:
            out.append(_routine_out(t, post, accounts[t.account_id]))
    return out


@router.get("/routine/targets/{target_id}/video")
async def routine_video(target_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_routine_user)):
    t, post, acc = await _routine_target(db, user, target_id)
    if t.status not in (T_SCHEDULED, T_AWAITING_ROUTINE, T_ROUTINE_CLAIMED) or not cm.has_file(post.media_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vidéo indisponible")
    await db.commit()
    return await cm_post_store.file_response(post.media_path, post.mime_type or "video/mp4",
                                             f"cm-{t.id}.{'mov' if post.mime_type == 'video/quicktime' else 'mp4'}")


@router.get("/routine/targets/{target_id}/cover")
async def routine_cover(target_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_routine_user)):
    t, post, acc = await _routine_target(db, user, target_id)
    if not cm.has_file(post.cover_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pas de couverture")
    await db.commit()
    return await cm_post_store.file_response(post.cover_path, cm.image_mime(post.cover_path),
                                             f"cm-{t.id}-couverture.{post.cover_path.rsplit('.', 1)[-1]}")


@router.post("/routine/targets/{target_id}/claim")
async def routine_claim(target_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_routine_user)):
    t, post, acc = await _routine_target(db, user, target_id)
    if t.status == T_ROUTINE_CLAIMED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Publication déjà prise en charge.")
    if t.status != T_AWAITING_ROUTINE:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication n'est pas à faire maintenant.")
    t.status, t.claimed_at = T_ROUTINE_CLAIMED, utcnow()
    await db.commit()
    return _routine_out(t, post, acc)


class RoutineDoneIn(BaseModel):
    url: Optional[str] = Field(default=None, max_length=500)
    external_id: Optional[str] = Field(default=None, max_length=100)
    published_at: Optional[datetime] = None


@router.post("/routine/targets/{target_id}/done")
async def routine_done(target_id: int, body: RoutineDoneIn, db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_routine_user)):
    t, post, acc = await _routine_target(db, user, target_id)
    if t.status not in (T_AWAITING_ROUTINE, T_ROUTINE_CLAIMED):
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication n'est pas en cours.")
    if body.url and not body.url.startswith("https://"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Lien de la publication invalide.")
    t.url = body.url
    t.external_id = body.external_id or (body.url.rstrip("/").rsplit("/", 1)[-1] if body.url else None)
    t.published_at = cm.to_utc_naive(body.published_at) or utcnow()
    t.status = T_PUBLISHED
    cm_events.emit_target(t, "published", url=t.url, external_id=t.external_id)
    if t.external_id:
        await cm.upsert_video(db, "instagram", acc.id, t.external_id, target_id=t.id, url=t.url,
                              title=(t.options or {}).get("caption") or post.title, published_at=t.published_at,
                              duration_sec=post.duration_sec)
    await db.commit()
    return _routine_out(t, post, acc)


class RoutineFailedIn(BaseModel):
    message: str = Field(min_length=1, max_length=500)


@router.post("/routine/targets/{target_id}/failed")
async def routine_failed(target_id: int, body: RoutineFailedIn, db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_routine_user)):
    t, post, acc = await _routine_target(db, user, target_id)
    if t.status not in (T_AWAITING_ROUTINE, T_ROUTINE_CLAIMED):
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication n'est pas en cours.")
    cm_jobs.fail_target(t, "routine_failed", f"Routine : {body.message}")
    await db.commit()
    return _routine_out(t, post, acc)


class RoutineVideoIn(BaseModel):
    external_id: Optional[str] = Field(default=None, max_length=255)
    url: Optional[str] = Field(default=None, max_length=500)
    caption: Optional[str] = Field(default=None, max_length=5000)
    thumbnail_url: Optional[str] = Field(default=None, max_length=1000)
    published_at: Optional[datetime] = None
    duration_sec: Optional[float] = None
    views: Optional[int] = Field(default=None, ge=0)
    likes: Optional[int] = Field(default=None, ge=0)
    comments: Optional[int] = Field(default=None, ge=0)
    shares: Optional[int] = Field(default=None, ge=0)
    saves: Optional[int] = Field(default=None, ge=0)


class RoutineStatsIn(BaseModel):
    org_id: Optional[int] = None
    username: str = Field(min_length=1, max_length=60)
    followers: Optional[int] = Field(default=None, ge=0)
    media_count: Optional[int] = Field(default=None, ge=0)
    views: Optional[int] = Field(default=None, ge=0)
    likes: Optional[int] = Field(default=None, ge=0)
    videos: list[RoutineVideoIn] = Field(default_factory=list, max_length=500)


class RoutineDayIn(BaseModel):
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    views: Optional[int] = Field(default=None, ge=0)              # vues de ce jour-là
    followers_gained: Optional[int] = Field(default=None, ge=0)   # nouveaux abonnés ce jour-là


class RoutineHistoryIn(BaseModel):
    org_id: Optional[int] = None
    username: str = Field(min_length=1, max_length=60)
    days: list[RoutineDayIn] = Field(default_factory=list, max_length=800)


@router.post("/routine/stats/history")
async def routine_stats_history(body: RoutineHistoryIn, db: AsyncSession = Depends(get_db),
                                user: User = Depends(get_routine_user)):
    """Historique d'un compte Instagram « géré par la routine » d'avant le premier relevé de Chapote
    (chiffres jour par jour d'Instagram) : les courbes de la page Stats remontent jusque-là."""
    tenant = await _tenant(db, user, body.org_id)
    username = _clean_username(body.username)
    acc = (await db.execute(select(InstagramAccount).where(
        tenant.where(InstagramAccount), InstagramAccount.revoked_at.is_(None),
        func.lower(InstagramAccount.username) == username.lower(), InstagramAccount.mode == IG_MODE_ROUTINE)
    )).scalars().first()
    if acc is None or not cm_access.account_allowed(tenant, "instagram", acc.id):    # tiroir partagé : ses groupes
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte Instagram introuvable")
    cm_access.require_account(tenant, "instagram", acc.id, "edit")
    added = await cm.backfill_history(db, "instagram", acc.id, [d.model_dump() for d in body.days])
    return {"added": added}


@router.post("/routine/stats")
async def routine_stats(body: RoutineStatsIn, db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_routine_user)):
    """Chiffres d'un compte Instagram (et de ses vidéos) relevés par la routine. Le compte
    « géré par la routine » est créé s'il n'existe pas. Un compte connecté officiellement
    garde ses propres relevés : refusé."""
    tenant = await _tenant(db, user, body.org_id)
    username = _clean_username(body.username)
    acc = (await db.execute(select(InstagramAccount).where(
        tenant.where(InstagramAccount), InstagramAccount.revoked_at.is_(None),
        func.lower(InstagramAccount.username) == username.lower()).order_by(InstagramAccount.mode)
    )).scalars().first()
    if acc is not None and not cm_access.account_allowed(tenant, "instagram", acc.id):
        # Tiroir partagé : un compte hors des groupes partagés n'existe pas pour cette personne (ni créé en double).
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte Instagram introuvable")
    if acc is not None:
        cm_access.require_account(tenant, "instagram", acc.id, "edit")
    else:
        cm_access.require(tenant, "admin")      # créer un compte « routine » : administrateur du tiroir seulement
    if acc is not None and acc.mode == IG_MODE_API:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Ce compte est connecté à l'API Instagram : ses chiffres sont relevés directement.")
    if acc is None:
        taken = await cm_access.taken_elsewhere(db, "instagram", None, tenant, username=username)
        if taken is not None:
            await cm_access.refuse_taken(db, "instagram", taken, user)
        acc = InstagramAccount(organization_id=tenant.org_id, owner_user_id=tenant.owner_user_id,
                               mode=IG_MODE_ROUTINE, username=username, connected_by_user_id=user.id)
        db.add(acc)
        await db.flush()
    payload = body.model_dump()
    payload["videos"] = [v.model_dump() for v in body.videos]
    stat = await cm.ingest_routine_stats(db, acc, payload)
    return cm.account_view("instagram", acc, stat)
