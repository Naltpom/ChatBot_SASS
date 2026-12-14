"""cm.chapote.fr — KPI prédictifs des publications (services/cm_predictions.py ; docs/CM_ROUTINES.md §12).

Écriture réservée au jeton de service (routines) et à l'assistant MCP : une session du site ou de l'appli reçoit
403 `read_only`. Lecture : session ou jeton.

  POST /api/cm/predictions                  ajouter des prévisions en lot (≤ 200) ; jamais de réécriture
  GET  /api/cm/predictions                  publications qui ont une prévision, avec le réel (pages)
  GET  /api/cm/predictions/history          toutes les prévisions d'une publication ou d'une vidéo (lignes brutes)
  GET  /api/cm/videos/snapshots             relevés datés des vidéos (chiffres à un instant)
  GET  /api/cm/predictions/followers        abonnés jour par jour d'un compte (relevé quotidien), pour les modèles
"""
import logging
from datetime import datetime, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm import (
    POST_CANCELLED, POST_RECEIVING, T_CANCELLED, CmAccountStat, CmPost, CmPrediction, CmTarget, CmVideo,
)
from src.models.user import User
from src.services.cm_account_stats import _account_filter
from src.services.cm_paging import _decode_cursor, _page
from src.services.cm_posts import _account_by_slug
from src.services import cm_access
from src.services import cm_predictions as pred
from src.services import cm_service as cm
from src.services import platforms
from src.services.cm_launch import gate as cm_launch_gate
from src.services.cm_deps import bearer, capture_account_scope, get_cm_user, tenant_index
from src.services.cm_tenant import Tenant, tenant as _tenant

logger = logging.getLogger("cm.predictions")
router = APIRouter(prefix="/api/cm", tags=["cm-predictions"],
                   dependencies=[Depends(cm_launch_gate), Depends(capture_account_scope)])

MAX_BULK = 200


def source_of_service() -> str:
    return f"routine:{settings.CM_SERVICE_CLIENT or 'routine'}"[:48]


class Kpi(BaseModel):
    horizon_h: int
    metric: str
    low: float
    mid: float
    high: float
    observed: Optional[dict] = None


class PredictionIn(BaseModel):
    target_id: Optional[int] = None
    post_id: Optional[int] = None
    ref: Optional[str] = Field(None, min_length=1, max_length=200)
    platform: Optional[str] = Field(None, max_length=20)
    video_id: Optional[int] = None
    account: Optional[str] = Field(None, max_length=120)          # « instagram:@pseudo » ou « instagram:9 »
    external_id: Optional[str] = Field(None, min_length=1, max_length=100)
    stage: Literal["pre", "early", "backtest"]
    as_of: Optional[datetime] = None
    model: Optional[str] = Field(None, max_length=48)
    note: Optional[str] = Field(None, max_length=300)
    basis: Optional[dict] = None
    kpis: list[Kpi] = Field(min_length=1, max_length=pred.MAX_KPIS)


class PredictionsIn(BaseModel):
    org_id: Optional[int] = None
    items: list[PredictionIn] = Field(min_length=1, max_length=MAX_BULK)


async def _account_ref(db: AsyncSession, tenant: Tenant, raw: str) -> tuple[str, int]:
    platform, _, rest = (raw or "").strip().partition(":")
    if platform not in platforms.NAMES or not rest:
        raise LookupError
    if rest.isdigit():
        acc = await cm.get_account(db, tenant, platform, int(rest))
        return platform, acc.id
    return platform, await _account_by_slug(db, tenant, platform, raw)


async def resolve(db: AsyncSession, tenant: Tenant, allowed: set, it) -> list[tuple[Optional[CmTarget], Optional[CmVideo]]]:
    """Publications visées par un élément : [(cible, vidéo relevée)]. LookupError : introuvable."""
    given = sum(x is not None for x in (it.target_id, it.post_id, it.ref, it.video_id, it.external_id))
    if given != 1 or (it.external_id is not None and not it.account):
        raise ValueError("Donnez target_id, post_id, ref, video_id, ou account + external_id.")
    if it.video_id is not None or it.external_id is not None:
        if it.video_id is not None:
            v = await db.get(CmVideo, it.video_id)
        else:
            try:
                p, a = await _account_ref(db, tenant, it.account)
            except (LookupError, HTTPException):
                raise LookupError
            v = (await db.execute(select(CmVideo).where(CmVideo.platform == p, CmVideo.account_id == a,
                                                        CmVideo.external_id == it.external_id.strip()))).scalar_one_or_none()
        if v is None or (v.platform, v.account_id) not in allowed:
            raise LookupError
        t = await db.get(CmTarget, v.target_id) if v.target_id else None
        return [(t, v)]
    if it.target_id is not None:
        rows = (await db.execute(select(CmTarget).join(CmPost, CmPost.id == CmTarget.post_id).where(
            CmTarget.id == it.target_id, tenant.where(CmPost)))).scalars().all()
    else:
        q = select(CmTarget).join(CmPost, CmPost.id == CmTarget.post_id).where(
            tenant.where(CmPost), CmPost.status.not_in((POST_CANCELLED, POST_RECEIVING)),
            CmTarget.status != T_CANCELLED, CmTarget.removed_at.is_(None))
        q = q.where(CmPost.id == it.post_id) if it.post_id is not None else q.where(CmPost.ref == it.ref.strip())
        if it.platform:
            q = q.where(CmTarget.platform == it.platform)
        rows = (await db.execute(q.order_by(CmTarget.id))).scalars().all()
    rows = [t for t in rows if (t.platform, t.account_id) in allowed]
    if not rows:
        raise LookupError
    vids = {v.target_id: v for v in (await db.execute(select(CmVideo).where(
        CmVideo.target_id.in_([t.id for t in rows])))).scalars()}
    return [(t, vids.get(t.id)) for t in rows]


async def write_items(db: AsyncSession, tenant: Tenant, items: list, source: str) -> list[dict]:
    """Ajoute les prévisions ; résultat par élément, dans l'ordre : {index, ok, error?, message?, targets?, videos?,
    rows}. Droits : « Peut publier » sur le compte de chaque publication."""
    accounts = await cm.tenant_accounts(db, tenant)
    allowed = {(p, a.id) for p, a in accounts}
    out = []
    for i, it in enumerate(items):
        res: dict = {"index": i, "ok": False, "rows": 0}
        try:
            found = await resolve(db, tenant, allowed, it)
        except ValueError as e:
            out.append({**res, "error": "invalid", "message": str(e)})
            continue
        except LookupError:
            out.append({**res, "error": "not_found", "message": "Publication introuvable."})
            continue
        if any(cm_access.LEVEL.get(cm_access.role_for(tenant, (t or v).platform, (t or v).account_id), 0) < 1
               for t, v in found):
            out.append({**res, "error": "forbidden"})
            continue
        try:
            n = 0
            for t, v in found:
                rows = await pred.add(db, target=t, video=v, stage=it.stage,
                                      as_of=cm.to_utc_naive(it.as_of) if it.as_of else None, source=source,
                                      model=it.model, note=it.note, basis=it.basis,
                                      kpis=[k.model_dump() for k in it.kpis])
                n += len(rows)
            await db.commit()
        except pred.PredictionError as e:
            await db.rollback()
            out.append({**res, "error": e.code, "message": e.message})
            continue
        out.append({**res, "ok": True, "rows": n, "targets": [t.id for t, _ in found if t is not None],
                    "videos": [v.id for t, v in found if t is None and v is not None]})
    return out


@router.post("/predictions")
async def add_predictions(body: PredictionsIn, request: Request, org_id: Optional[int] = Query(None),
                          db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Ajoute des prévisions en lot. Jeton de service seulement (les pages du site et de l'appli ne les écrivent
    jamais) ; l'assistant MCP passe par l'action add_prediction (services/cm_assistant.py)."""
    if bearer(request) is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "read_only", "message":
                            "Les prévisions s'écrivent seulement par l'API des routines ou le MCP."})
    tenant = await _tenant(db, user, body.org_id if body.org_id is not None else org_id)
    return await write_items(db, tenant, body.items, source_of_service())


@router.get("/predictions")
async def list_predictions(response: Response, org_id: Optional[int] = Query(None),
                           platform: Optional[str] = Query(None, max_length=20), account_id: Optional[int] = None,
                           ref_prefix: Optional[str] = Query(None, min_length=1, max_length=200),
                           days: int = Query(60, ge=1, le=365),
                           limit: int = Query(200, ge=1, le=500), cursor: Optional[str] = Query(None, max_length=300),
                           db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Publications du périmètre qui ont une prévision faite dans les `days` derniers jours, les plus récentes
    d'abord : {target_id, video_id, platform, account_id, published_at, scheduled_at, ref, title, forecast}.
    `forecast` : étape principale, fourchettes, révision « early », réel (relevés de cm) et `hit` (réel dans la
    fourchette). Page suivante : en-tête X-Next-Cursor."""
    tenant = await _tenant(db, user, org_id)
    accounts, _ = await tenant_index(db, tenant)
    offset = _decode_cursor(cursor)
    since = utcnow() - timedelta(days=days)
    q = (select(CmPrediction.target_id, CmPrediction.video_id, func.max(CmPrediction.made_at).label("last"))
         .where(_account_filter(CmPrediction, accounts, platform, account_id), CmPrediction.made_at >= since)
         .group_by(CmPrediction.target_id, CmPrediction.video_id))
    if ref_prefix:
        like = ref_prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        q = q.where(CmPrediction.target_id.in_(select(CmTarget.id).join(CmPost, CmPost.id == CmTarget.post_id)
                                               .where(tenant.where(CmPost), CmPost.ref.like(like, escape="\\"))))
    rows = (await db.execute(q.order_by(func.max(CmPrediction.made_at).desc()).offset(offset).limit(limit + 1))).all()
    rows = _page(response, rows, offset, limit)
    tids = [r.target_id for r in rows if r.target_id]
    vids = [r.video_id for r in rows if r.video_id]
    targets = {t.id: t for t in (await db.execute(select(CmTarget).where(CmTarget.id.in_(tids)))).scalars()} if tids else {}
    posts = {p.id: p for p in (await db.execute(select(CmPost).where(
        CmPost.id.in_({t.post_id for t in targets.values()}), tenant.where(CmPost)))).scalars()} if targets else {}
    videos = {v.id: v for v in (await db.execute(select(CmVideo).where(CmVideo.id.in_(vids)))).scalars()} if vids else {}
    subjects = await pred.subjects_for_targets(db, list(targets.values()))
    subjects += [pred.subject_for_video(v) for v in videos.values()]
    fc = await pred.forecasts(db, subjects)
    out = []
    for s in subjects:
        if s.key not in fc:
            continue
        t = targets.get(s.target_id) if s.key.startswith("t") else None
        post = posts.get(t.post_id) if t is not None else None
        v = videos.get(s.video_id) if s.key.startswith("v") else None
        out.append({"target_id": s.target_id, "video_id": s.video_id, "platform": s.platform,
                    "account_id": s.account_id, "published_at": cm.iso(s.published_at),
                    "scheduled_at": cm.iso(t.scheduled_at) if t is not None else None,
                    "ref": post.ref if post is not None else None,
                    "title": post.title if post is not None else (v.title[:200] if v is not None and v.title else None),
                    "forecast": fc[s.key]})
    out.sort(key=lambda x: x["forecast"]["made_at"] or "", reverse=True)
    return out


@router.get("/predictions/history")
async def prediction_history(org_id: Optional[int] = Query(None), target_id: Optional[int] = None,
                             video_id: Optional[int] = None, db: AsyncSession = Depends(get_db),
                             user: User = Depends(get_cm_user)):
    """Toutes les prévisions d'une publication (target_id) ou d'une vidéo relevée (video_id), dans l'ordre."""
    if (target_id is None) == (video_id is None):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Donnez target_id ou video_id.")
    tenant = await _tenant(db, user, org_id)
    accounts, _ = await tenant_index(db, tenant)
    allowed = {(p, a.id) for p, a in accounts}
    obj = await db.get(CmTarget, target_id) if target_id else await db.get(CmVideo, video_id)
    if obj is None or (obj.platform, obj.account_id) not in allowed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    tids, vids = ([target_id], []) if target_id else ([obj.target_id] if obj.target_id else [], [video_id])
    return [pred.row_out(r) for r in await pred.load(db, tids, vids)]


@router.get("/predictions/followers")
async def account_followers(platform: str = Query(..., max_length=20), account_id: int = Query(...),
                            org_id: Optional[int] = Query(None), days: int = Query(365, ge=1, le=730),
                            db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Abonnés d'un compte du périmètre, jour par jour (relevé quotidien de cm) : [{day, followers}], du plus ancien
    au plus récent. Sert aux modèles de prévision : un jour J n'est connu qu'à la fin de J (point-in-time)."""
    tenant = await _tenant(db, user, org_id)
    accounts, _ = await tenant_index(db, tenant)
    if not any(p == platform and a.id == account_id for p, a in accounts):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable.")
    rows = (await db.execute(select(CmAccountStat.day, CmAccountStat.followers).where(
        CmAccountStat.platform == platform, CmAccountStat.account_id == account_id,
        CmAccountStat.followers.is_not(None), CmAccountStat.day >= utcnow().date() - timedelta(days=days))
        .order_by(CmAccountStat.day))).all()
    return [{"day": d.isoformat(), "followers": f} for d, f in rows]


@router.get("/videos/snapshots")
async def video_snapshots(org_id: Optional[int] = Query(None), platform: Optional[str] = Query(None, max_length=20),
                          account_id: Optional[int] = None, video_id: Optional[list[int]] = Query(None),
                          external_id: Optional[list[str]] = Query(None), days: int = Query(10, ge=1, le=180),
                          db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Relevés datés des vidéos du périmètre publiées dans les `days` derniers jours (ou des vidéos données) :
    [{video_id, platform, account_id, external_id, published_at, snapshots: [{at, views, likes, comments, shares,
    saves, reach}]}]. 300 vidéos au plus."""
    tenant = await _tenant(db, user, org_id)
    accounts, _ = await tenant_index(db, tenant)
    q = select(CmVideo).where(_account_filter(CmVideo, accounts, platform, account_id))
    ext = [e.strip() for x in (external_id or []) for e in x.split(",") if e.strip()][:300]
    if video_id:
        q = q.where(CmVideo.id.in_(video_id[:300]))
    elif ext:
        q = q.where(CmVideo.external_id.in_(ext))
    else:
        q = q.where(CmVideo.published_at >= utcnow() - timedelta(days=days))
    videos = (await db.execute(q.order_by(CmVideo.published_at.desc()).limit(300))).scalars().all()
    pts = await pred.video_points(db, [v.id for v in videos])
    return [{"video_id": v.id, "platform": v.platform, "account_id": v.account_id, "external_id": v.external_id,
             "published_at": cm.iso(v.published_at),
             "snapshots": [{"at": cm.iso(p.at), **p.values} for p in pts.get(v.id, [])]} for v in videos]


__all__ = ["router", "write_items", "resolve", "source_of_service"]
