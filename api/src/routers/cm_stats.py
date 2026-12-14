"""Chiffres de cm : vidéos, vue d'ensemble, calendrier et statistiques détaillées."""
import logging
import re
from datetime import date, datetime, timedelta
from typing import Literal, Optional

from fastapi import Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm import (
    POST_KIND_VIDEO,
    POST_RECEIVING,
    STATS_EXPORT,
    T_AWAITING_ROUTINE,
    T_CANCELLED,
    T_DRAFT,
    T_FAILED,
    T_PUBLISHED,
    T_SCHEDULED,
    CmAccountStat,
    CmAsset,
    CmComment,
    CmExportDay,
    CmGroupAccount,
    CmPost,
    CmSource,
    CmTarget,
    CmVideo,
)
from src.models.user import User
from src.models.youtube import YouTubeAccount
from src.services import cm_access, cm_posts, cm_remove, platforms
from src.services import cm_library as lib
from src.services import cm_paging as paging
from src.services import cm_predictions as pred
from src.services import cm_service as cm
from src.services import youtube_service as yt
from src.services.cm_account_stats import METRICS, _account_filter, _latest_stats_bulk, _metrics, _sort_rows
from src.services.cm_deps import cm_router, get_cm_user, tenant_index
from src.services.cm_post_access import _target_out
from src.services.cm_share import _visible_groups
from src.services.cm_tenant import Tenant
from src.services.cm_tenant import tenant as _tenant
from src.services.platforms import PlatformName

logger = logging.getLogger(__name__)
_IG = platforms.get("instagram")
router = cm_router()


def _video_out(v: CmVideo, names: dict) -> dict:
    return {
        "id": v.id, "platform": v.platform, "account_id": v.account_id,
        "account_name": names.get((v.platform, v.account_id)), "external_id": v.external_id,
        "title": v.title, "url": v.url, "thumbnail_url": v.thumbnail_url,
        "published_at": cm.iso(v.published_at), "duration_sec": v.duration_sec,
        "views": v.views, "likes": v.likes, "comments": v.comments, "shares": v.shares, "saves": v.saves,
        # Instagram (Reels) : portée, temps moyen regardé en ms, total des interactions ; null ailleurs ou pas relevé.
        "reach": v.reach, "avg_watch_ms": v.avg_watch_ms, "interactions": v.interactions,
        "via_chapote": v.target_id is not None, "stats_updated_at": cm.iso(v.stats_updated_at),
    }


async def _video_refs(db: AsyncSession, tenant: Tenant, videos) -> dict:
    """{id de la cible: ref du post} des vidéos publiées par cm, seulement pour les posts du périmètre (`ref` d'un post
    d'un autre tiroir jamais montré)."""
    tids = {v.target_id for v in videos if v.target_id}
    if not tids:
        return {}
    rows = (await db.execute(select(CmTarget.id, CmPost.ref).join(CmPost, CmPost.id == CmTarget.post_id)
                             .where(CmTarget.id.in_(tids), tenant.where(CmPost), CmPost.ref.is_not(None)))).all()
    return {tid: ref for tid, ref in rows}


VIDEO_SORTS = {"recent": "dt", "views": "int", "likes": "int", "comments": "int", "shares": "int",
               "engagement": "int", "title": "str"}


def _video_sort_key(sort: str, order: str):
    engagement = (func.coalesce(CmVideo.likes, 0) + func.coalesce(CmVideo.comments, 0)
                  + func.coalesce(CmVideo.shares, 0) + func.coalesce(CmVideo.saves, 0))
    col = {"recent": CmVideo.published_at, "views": CmVideo.views, "likes": CmVideo.likes,
           "comments": CmVideo.comments, "shares": CmVideo.shares, "engagement": engagement,
           "title": func.lower(CmVideo.title)}[sort]
    return paging.nulls_last(col, VIDEO_SORTS[sort], order)


@router.get("/videos")
async def list_videos(org_id: Optional[int] = Query(None), platform: Optional[PlatformName] = None,
                      account_id: Optional[int] = None,
                      sort: Literal["recent", "views", "likes", "comments", "shares", "engagement", "title"] = "recent",
                      order: Literal["asc", "desc"] = Query(None),
                      q: Optional[str] = Query(None, max_length=100),
                      group_id: Optional[int] = Query(None), days: Optional[int] = Query(None, ge=1, le=365),
                      external_id: Optional[list[str]] = Query(None),
                      limit: int = Query(50, ge=1, le=200), cursor: Optional[str] = Query(None, max_length=300),
                      response: Response = None, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user)):
    """Vidéos relevées : recherche (titre), tri dans les deux sens, pages par curseur (X-Next-Cursor).
    Tout est fait en SQL (index d'expression par tri) : tient sur des millions de vidéos.
    `external_id` : id(s) de la vidéo chez la plateforme (répété ou séparé par des virgules, 200 au plus), pour relire
    les chiffres de vidéos précises sans tout parcourir. Chaque vidéo porte `ref` (référence du post cm qui l'a
    publiée, null sinon)."""
    order = order or ("asc" if sort == "title" else "desc")
    tenant = await _tenant(db, user, org_id)
    accounts, names = await tenant_index(db, tenant, group_id)
    key = _video_sort_key(sort, order).label("_k")
    conds = [_account_filter(CmVideo, accounts, platform, account_id)]
    if external_id:
        ids = list(dict.fromkeys(x.strip() for raw in external_id for x in raw.split(",") if x.strip()))
        if len(ids) > 200 or any(len(x) > 200 for x in ids):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "external_id : 200 identifiants au plus.")
        if ids:
            conds.append(CmVideo.external_id.in_(ids))
    if days:
        conds.append(CmVideo.published_at >= utcnow() - timedelta(days=days))
    pattern = paging.like(q)
    if pattern:
        conds.append(CmVideo.title.ilike(pattern, escape="\\"))
    stmt = paging.apply(select(CmVideo, key).where(*conds), key, VIDEO_SORTS[sort], CmVideo.id, order, cursor, limit)
    rows = list((await db.execute(stmt)).all())
    rows = paging.page(response, rows, limit, lambda r: r[1], lambda r: r[0].id, cursor)
    refs = await _video_refs(db, tenant, [v for v, _ in rows])
    return [{**_video_out(v, names), "ref": refs.get(v.target_id)} for v, _ in rows]


def _embed(v: CmVideo) -> Optional[str]:
    """Lecteur officiel de la plateforme (aucune API, aucune donnée envoyée par cm). Plateforme inconnue : lien
    Instagram reconnu dans l'URL (défaut de l'interface, comme Threads et Facebook)."""
    return (platforms.find(v.platform) or _IG).embed_url(v)


@router.get("/videos/{video_id}/sheet")
async def video_sheet(video_id: int, org_id: Optional[int] = Query(None),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Fiche d'une vidéo : la même vidéo sur chaque plateforme (publiée ensemble depuis Chapote),
    chiffres par plateforme et au total, lecteurs intégrés, vidéo source et dossier Drive."""
    tenant = await _tenant(db, user, org_id)
    accounts, names = await tenant_index(db, tenant)
    allowed = {(p, a.id) for p, a in accounts}
    v = await db.get(CmVideo, video_id)
    if v is None or (v.platform, v.account_id) not in allowed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vidéo introuvable")
    post, siblings = None, [v]
    if v.target_id:
        t = await db.get(CmTarget, v.target_id)
        post = await db.get(CmPost, t.post_id) if t else None
        if post:
            tids = select(CmTarget.id).where(CmTarget.post_id == post.id)
            siblings = [x for x in (await db.execute(select(CmVideo).where(CmVideo.target_id.in_(tids))
                                                     .order_by(CmVideo.platform))).scalars()
                        if (x.platform, x.account_id) in allowed] or [v]
    keys = [(x.platform, x.account_id, x.external_id) for x in siblings]
    counts = {(p, a, m): n for p, a, m, n in (await db.execute(
        select(CmComment.platform, CmComment.account_id, CmComment.media_id, func.count())
        .where(tuple_(CmComment.platform, CmComment.account_id, CmComment.media_id).in_(keys))
        .group_by(CmComment.platform, CmComment.account_id, CmComment.media_id))).all()}
    refs = await _video_refs(db, tenant, siblings)
    rows = [{**_video_out(x, names), "ref": refs.get(x.target_id), "embed": _embed(x),
             "comments_stored": counts.get((x.platform, x.account_id, x.external_id), 0)} for x in siblings]
    total = {f: (sum(getattr(x, f) or 0 for x in siblings) if any(getattr(x, f) is not None for x in siblings) else None)
             for f in ("views", "likes", "comments", "shares", "saves", "reach", "interactions")}
    asset = None
    if post and post.asset_id:
        a = await db.get(CmAsset, post.asset_id)
        src = await db.get(CmSource, a.source_id) if a else None
        if a and src and src.revoked_at is None and cm_access.group_allowed(tenant, src.group_id):
            asset = lib.asset_out(a, src)
    return {"id": v.id, "title": (post.title if post else None) or v.title, "caption": post.caption if post else None,
            "post_id": post.id if post else None, "videos": rows, "totals": total, "asset": asset}


# Analytics YouTube d'une vidéo (yt-analytics.readonly) : gardés 30 min en mémoire (chiffres consolidés avec
# ~2 jours de retard, inutile de les relire à chaque ouverture de la fiche).
_YT_ANALYTICS_CACHE: dict[int, tuple[datetime, dict]] = {}
_YT_ANALYTICS_TTL = timedelta(minutes=30)


@router.get("/videos/{video_id}/analytics")
async def video_analytics(video_id: int, org_id: Optional[int] = Query(None), refresh: bool = False,
                          db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Chiffres privés d'une vidéo YouTube de nos chaînes : durée moyenne regardée, part regardée, minutes vues,
    abonnés gagnés, courbe de rétention (et comparée aux vidéos de même durée), sources de trafic.
    `available: false` + `reason` : `not_youtube`, `disabled` (permission pas encore demandée par cm), `scope`
    (chaîne à reconnecter pour donner la permission), `reconnect`, `error`."""
    tenant = await _tenant(db, user, org_id)
    accounts, _ = await tenant_index(db, tenant)
    v = await db.get(CmVideo, video_id)
    if v is None or (v.platform, v.account_id) not in {(p, a.id) for p, a in accounts}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vidéo introuvable")
    if v.platform != "youtube":
        return {"available": False, "reason": "not_youtube"}
    acc = await db.get(YouTubeAccount, v.account_id)
    if acc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chaîne introuvable")
    if not yt.has_scope(acc, yt.SCOPE_ANALYTICS):
        return {"available": False, "reason": "scope" if yt.analytics_requested() else "disabled"}
    now = utcnow()
    hit = _YT_ANALYTICS_CACHE.get(v.id)
    if hit and not refresh and now - hit[0] < _YT_ANALYTICS_TTL:
        return hit[1]
    start = (v.published_at or now - timedelta(days=365)).date().isoformat()
    try:
        token = await yt.valid_access_token(db, acc)
        data = await yt.video_analytics(token, v.external_id, start, now.date().isoformat())
    except yt.ReconnectRequired:
        return {"available": False, "reason": "reconnect"}
    except yt.YouTubeError as e:
        if e.code in ("insufficientPermissions", "forbidden", "ACCESS_TOKEN_SCOPE_INSUFFICIENT"):
            return {"available": False, "reason": "scope"}
        logger.info("Analytics YouTube indisponibles pour la vidéo %s : %s %s", v.id, e.code, e)
        return {"available": False, "reason": "error", "message": e.describe()}
    out = {"available": True, "video_id": v.external_id, "period": {"start": start, "end": now.date().isoformat()},
           "duration_sec": v.duration_sec, "updated_at": cm.iso(now), **data}
    _YT_ANALYTICS_CACHE[v.id] = (now, out)
    if len(_YT_ANALYTICS_CACHE) > 500:
        _YT_ANALYTICS_CACHE.pop(next(iter(_YT_ANALYTICS_CACHE)))
    return out


async def _daily_series(db: AsyncSession, accounts, since, until) -> list[dict]:
    """Série jour par jour (du `since` au `until` inclus) : dernière valeur connue de
    chaque compte (report des jours sans relevé), totalisée et par plateforme.
    `views_gained` / `followers_gained` : gain du jour, calculé compte par compte.
    - Jour couvert par un export TikTok Studio importé (CmExportDay) : le chiffre DU JOUR de l'export (vues du jour,
      écart d'abonnés), le plus juste, même si le relevé de l'API de ce jour-là a échoué.
    - Sinon : valeur du jour moins celle de la veille ; un compte qui apparaît ce jour-là (pas de valeur la veille),
      ou qui passe des chiffres d'un export à ceux de l'API (base différente), n'y compte pas, sinon tout son
      historique passerait pour un pic.
    Un jour sans vrai relevé (aucune ligne, relevé en échec, ou chiffre d'un export simplement repris d'un jour
    précédent) n'a pas de gain : inconnu, pas zéro ; le relevé suivant porte tout l'écart. Vues jamais négatives
    (vidéo supprimée) ; abonnés oui (désabonnements)."""
    lo = since - timedelta(days=7)
    stats = (await db.execute(
        select(CmAccountStat).where(_account_filter(CmAccountStat, accounts), CmAccountStat.day <= until)
        .where(CmAccountStat.day >= lo)
        .order_by(CmAccountStat.day)
    )).scalars().all()
    exported = (await db.execute(
        select(CmExportDay).where(_account_filter(CmExportDay, accounts), CmExportDay.day <= until,
                                  CmExportDay.day >= lo)
    )).scalars().all()
    by_account: dict = {}
    for s in stats:
        by_account.setdefault((s.platform, s.account_id), {})[s.day] = s
    # Un export couvre un an : les jours d'avant la création du compte (tout à zéro) ne comptent pas
    # (même règle que cm_exports._fill_snapshots).
    started = dict(((p, a), d) for p, a, d in (await db.execute(
        select(CmExportDay.platform, CmExportDay.account_id, func.min(CmExportDay.day))
        .where(_account_filter(CmExportDay, accounts), CmExportDay.day <= until,
               or_(CmExportDay.views > 0, CmExportDay.likes > 0, CmExportDay.profile_views > 0,
                   CmExportDay.followers.is_not(None)))
        .group_by(CmExportDay.platform, CmExportDay.account_id)
    )).all())
    export_days: dict = {}
    for e in exported:
        first = started.get((e.platform, e.account_id))
        if first is not None and e.day >= first:
            export_days.setdefault((e.platform, e.account_id), {})[e.day] = e
    # Chiffre du jour de l'export, par champ de la série.
    export_gain = {"views": "views", "followers": "followers_gained"}
    series = []
    last_known: dict = {}
    # Report des valeurs relevées juste avant `since` (jusqu'à 7 jours).
    for key, per_day in by_account.items():
        before = [d for d in per_day if d < since and (per_day[d].views is not None or per_day[d].followers is not None)]
        if before:
            last_known[key] = per_day[max(before)]
    fields = ("views", "followers")
    keys = set(by_account) | set(export_days)
    day = since
    while day <= until:
        point = {"day": day.isoformat(), **{f: None for f in fields}, **{f"{f}_gained": None for f in fields},
                 "by_platform": {}}
        for key in keys:
            per_day = by_account.get(key, {})
            prev = last_known.get(key)
            row = per_day.get(day)
            exp = export_days.get(key, {}).get(day)
            has_values = row is not None and (row.views is not None or row.followers is not None)
            # Relevé en échec sans export de ce jour : chiffres repris, pas mesurés.
            fresh = has_values and (exp is not None or not (row.source == STATS_EXPORT and row.error))
            if fresh:
                last_known[key] = row
            s = last_known.get(key)
            if s is None and exp is None:
                continue
            bp = point["by_platform"].setdefault(
                key[0], {**{f: None for f in fields}, **{f"{f}_gained": None for f in fields}})
            for field in fields:
                v = getattr(s, field) if s is not None else None
                if v is not None:
                    point[field] = (point[field] or 0) + v
                    bp[field] = (bp[field] or 0) + v
                gain = getattr(exp, export_gain[field]) if exp is not None else None
                if gain is not None:
                    gain = gain if field == "followers" else max(0, gain)
                elif fresh and exp is None and v is not None:
                    before = getattr(prev, field) if prev is not None else None
                    if before is None:
                        continue                                  # le compte apparaît : pas un gain
                    if row.source != STATS_EXPORT and prev.source == STATS_EXPORT:
                        continue                                  # export → API : pas la même base
                    if row.source == STATS_EXPORT and v == before:
                        continue                                  # chiffre d'un export repris tel quel
                    gain = v - before if field == "followers" else max(0, v - before)
                if gain is not None:
                    point[f"{field}_gained"] = (point[f"{field}_gained"] or 0) + gain
                    bp[f"{field}_gained"] = (bp[f"{field}_gained"] or 0) + gain
        series.append(point)
        day += timedelta(days=1)
    await _add_posts(db, accounts, since, until, series)
    return series


async def _add_posts(db: AsyncSession, accounts, since, until, series: list[dict]) -> None:
    """Vidéos publiées : `posts_gained` = vidéos mises en ligne ce jour-là (jour UTC de `published_at`, toutes les
    vidéos relevées du compte, passées par Chapote ou non), `posts` = cumul depuis le début de la série. Une
    plateforme sans aucune vidéo sur la période n'apparaît pas (pas de ligne plate à zéro)."""
    day_col = func.date(CmVideo.published_at)
    rows = (await db.execute(
        select(CmVideo.platform, day_col, func.count(CmVideo.id))
        .where(_account_filter(CmVideo, accounts), CmVideo.published_at.is_not(None),
               CmVideo.published_at >= datetime.combine(since, datetime.min.time()),
               CmVideo.published_at < datetime.combine(until + timedelta(days=1), datetime.min.time()))
        .group_by(CmVideo.platform, day_col)
    )).all()
    counts: dict = {}
    for platform, d, n in rows:
        counts.setdefault(platform, {})[d if isinstance(d, date) else date.fromisoformat(str(d))] = int(n)
    running = {p: 0 for p in counts}
    for point in series:
        d = date.fromisoformat(point["day"])
        point["posts"] = point["posts_gained"] = None
        for platform, per_day in counts.items():
            n = per_day.get(d, 0)
            running[platform] += n
            bp = point["by_platform"].setdefault(platform, {
                **{f: None for f in ("views", "followers")}, **{f"{f}_gained": None for f in ("views", "followers")}})
            bp["posts_gained"], bp["posts"] = n, running[platform]
            point["posts_gained"] = (point["posts_gained"] or 0) + n
            point["posts"] = (point["posts"] or 0) + running[platform]


def _gained(series: list[dict], field: str) -> Optional[int]:
    """Gain sur la période : gains des jours après le premier (celui du 1er jour se rapporte à la veille)."""
    gains = [pt[f"{field}_gained"] for pt in series[1:] if pt[f"{field}_gained"] is not None]
    return sum(gains) if gains else None


@router.get("/overview")
async def overview(org_id: Optional[int] = Query(None), days: int = Query(30, ge=7, le=365),
                   group_id: Optional[int] = Query(None),
                   db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Tableau de bord : totaux, évolution jour par jour, comptes, vidéos phares, à venir."""
    tenant = await _tenant(db, user, org_id)
    accounts, names = await tenant_index(db, tenant, group_id)
    since = utcnow().date() - timedelta(days=days)
    series = await _daily_series(db, accounts, since, utcnow().date())

    account_rows = []
    bulk = await _latest_stats_bulk(db, accounts, min(days, 90))
    for p, a in accounts:
        stat, previous = bulk.get((p, a.id), (None, None))
        account_rows.append(cm.account_view(p, a, stat, previous if previous is not stat else None))

    def total(field):
        vals = [r["stats"][field] for r in account_rows if r["stats"] and r["stats"][field] is not None]
        return sum(vals) if vals else None

    top = (await db.execute(
        select(CmVideo).where(_account_filter(CmVideo, accounts),
                              CmVideo.published_at >= datetime.combine(since, datetime.min.time()))
        .order_by(CmVideo.views.desc().nulls_last()).limit(6)
    )).scalars().all()
    upcoming = (await db.execute(
        select(func.count()).select_from(CmTarget).join(CmPost, CmPost.id == CmTarget.post_id)
        .where(tenant.where(CmPost), _account_filter(CmTarget, accounts), CmTarget.status.in_((T_SCHEDULED, T_AWAITING_ROUTINE)))
    )).scalar() or 0
    published = (await db.execute(
        select(func.count()).select_from(CmTarget).join(CmPost, CmPost.id == CmTarget.post_id)
        .where(tenant.where(CmPost), _account_filter(CmTarget, accounts), CmTarget.status == T_PUBLISHED,
               CmTarget.published_at >= datetime.combine(since, datetime.min.time()))
    )).scalar() or 0
    failed = (await db.execute(
        select(func.count()).select_from(CmTarget).join(CmPost, CmPost.id == CmTarget.post_id)
        .where(tenant.where(CmPost), _account_filter(CmTarget, accounts), CmTarget.status == T_FAILED,
               CmTarget.updated_at >= utcnow() - timedelta(days=7))
    )).scalar() or 0
    total_views = total("views")
    return {
        "days": days,
        "totals": {
            "views": total_views, "followers": total("followers"), "likes": total("likes"),
            # Somme des gains du jour (compte par compte) sur la période : un compte ajouté en cours de route
            # n'y apporte pas tout son historique.
            "views_gained": _gained(series, "views"),
            "followers_gained": _gained(series, "followers"),
            "accounts": len(accounts), "upcoming": upcoming, "published": published, "failed_recent": failed,
        },
        "series": series,
        "accounts": account_rows,
        "top_videos": [_video_out(v, names) for v in top],
    }


CALENDAR_MAX_DAYS = 120
CALENDAR_SEARCH_DAYS = 550             # recherche : environ un an en arrière et quelques mois devant


@router.get("/calendar")
async def calendar(org_id: Optional[int] = Query(None), group_id: Optional[int] = Query(None),
                   start: Optional[datetime] = None, end: Optional[datetime] = None,
                   q: Optional[str] = Query(None, max_length=100), predictions: bool = False,
                   db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Calendrier : vidéos réellement publiées sur les comptes (relevées chez TikTok,
    YouTube et Instagram, publiées ou non depuis Chapote, avec leurs chiffres),
    publications Chapote programmées, et évolution des abonnés jour par jour.
    `q` : recherche dans les titres et légendes (en SQL), sur une période jusqu'à CALENDAR_SEARCH_DAYS.
    `predictions=1` : chaque élément qui a une prévision porte `forecast` (KPI prédictifs et réel,
    services/cm_predictions.py ; lecture seule, écrite par les routines ou le MCP)."""
    tenant = await _tenant(db, user, org_id)
    now = utcnow()
    start = cm.to_utc_naive(start) or now - timedelta(days=30)
    end = cm.to_utc_naive(end) or now + timedelta(days=30)
    pattern = paging.like(q)
    if end <= start:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Période invalide.")
    if end - start > timedelta(days=CALENDAR_SEARCH_DAYS if pattern else CALENDAR_MAX_DAYS):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Période de {CALENDAR_MAX_DAYS} jours au plus.")
    accounts, names = await tenant_index(db, tenant, group_id)

    videos = (await db.execute(
        select(CmVideo).where(_account_filter(CmVideo, accounts), CmVideo.published_at >= start,
                              CmVideo.published_at < end,
                              *([CmVideo.title.ilike(pattern, escape="\\")] if pattern else []))
        .order_by(CmVideo.published_at).limit(1000)
    )).scalars().all()
    seen = {(v.platform, v.account_id, v.external_id) for v in videos}
    # Regroupement : la même vidéo sur plusieurs plateformes = une ligne (même publication cm, sinon
    # même titre le même jour pour les vidéos publiées ailleurs).
    tids = [v.target_id for v in videos if v.target_id]
    post_of = dict((await db.execute(select(CmTarget.id, CmTarget.post_id).where(CmTarget.id.in_(tids)))).all()) if tids else {}
    # Versions d'essai Instagram : sur la ligne de leur publication principale.
    main_of = dict((await db.execute(select(CmPost.id, CmPost.variant_of).where(
        CmPost.id.in_(set(post_of.values())), CmPost.variant_of.is_not(None)))).all()) if post_of else {}
    # Nature de la publication Chapote d'une vidéo relevée (image, texte, carrousel : jamais d'icône vidéo).
    kind_of = {pid: (kind or POST_KIND_VIDEO, len(items or []) or None) for pid, kind, items in (await db.execute(
        select(CmPost.id, CmPost.kind, CmPost.items).where(CmPost.id.in_(set(post_of.values()))))).all()} if post_of else {}
    kind_by_target = {tid: kind_of[pid] for tid, pid in post_of.items() if pid in kind_of}
    post_of = {tid: main_of.get(pid, pid) for tid, pid in post_of.items()}

    def video_group(v: CmVideo) -> str:
        if v.target_id and post_of.get(v.target_id):
            return f"p{post_of[v.target_id]}"
        title = re.sub(r"\s+", " ", re.split(r"[#\n]", (v.title or ""))[0]).strip().lower()[:80]
        return f"t{title}|{v.published_at.date() if v.published_at else ''}" if title else f"v{v.id}"
    def video_kind(v: CmVideo) -> dict:
        k = kind_by_target.get(v.target_id) if v.target_id else None
        return {"post_kind": k[0], "item_count": k[1]} if k else {}
    items: list[dict] = [{"kind": "video", "at": cm.iso(v.published_at), "group": video_group(v), **_video_out(v, names),
                          **video_kind(v)}
                         for v in videos]

    rows = (await db.execute(
        select(CmTarget, CmPost).join(CmPost, CmPost.id == CmTarget.post_id)
        .where(tenant.where(CmPost), _account_filter(CmTarget, accounts), CmPost.status != POST_RECEIVING,
               CmTarget.status != T_CANCELLED, CmTarget.status != T_DRAFT,     # brouillons : page Brouillons
               func.coalesce(CmTarget.published_at, CmTarget.scheduled_at) >= start,
               func.coalesce(CmTarget.published_at, CmTarget.scheduled_at) < end,
               *([or_(CmPost.title.ilike(pattern, escape="\\"), CmPost.caption.ilike(pattern, escape="\\"))]
                 if pattern else []))
        .limit(1000)
    )).all()
    for t, post in rows:
        if t.external_id and (t.platform, t.account_id, t.external_id) in seen:
            continue      # déjà là avec ses chiffres (vidéo relevée)
        items.append({"kind": "target", "at": cm.iso(t.published_at or t.scheduled_at), "title": post.title,
                      "rights": post.rights,
                      "group": f"p{post.variant_of or post.id}", "variant_of": post.variant_of,
                      "post_kind": post.kind or POST_KIND_VIDEO, "item_count": len(post.items or []) or None,
                      "media_removed": cm_posts.media_state(post)["media_removed"],
                      **_target_out(t, names)})
    items.sort(key=lambda i: i["at"] or "")
    if predictions and items:
        await _attach_forecasts(db, items, videos, [t for t, _p in rows])

    first, last = start.date(), min(end, now).date()
    days = []
    if first <= last and not pattern:      # recherche : pas de série d'abonnés
        series = await _daily_series(db, accounts, first - timedelta(days=1), last)
        for prev, pt in zip(series, series[1:]):
            days.append({
                "day": pt["day"], "followers": pt["followers"], "views": pt["views"],
                "followers_delta": cm._delta(pt["followers"], prev["followers"]),
                "views_delta": cm._delta(pt["views"], prev["views"]),
            })
    return {"start": cm.iso(start), "end": cm.iso(end), "items": items, "days": days}


async def _attach_forecasts(db: AsyncSession, items: list[dict], videos, targets) -> None:
    """`forecast` sur les éléments du calendrier qui ont une prévision (vidéo relevée : par sa publication cm ou par
    elle-même ; publication programmée : par sa cible)."""
    subjects = await pred.subjects_for_targets(db, [t for t in targets])
    subjects += [pred.subject_for_video(v) for v in videos]
    fc = await pred.forecasts(db, subjects)
    if not fc:
        return
    by_video = {v.id: v for v in videos}
    for it in items:
        if it["kind"] == "video":
            v = by_video.get(it["id"])
            f = fc.get(f"v{it['id']}") or (fc.get(f"t{v.target_id}") if v is not None and v.target_id else None)
        else:
            f = fc.get(f"t{it['id']}")
        if f:
            it["forecast"] = f


def _blank() -> dict:
    return {"posts": 0, "views": None, "likes": None, "comments": None, "shares": None, "saves": None}


def _rates(row: dict) -> dict:
    inter = sum(row[f] or 0 for f in ("likes", "comments", "shares", "saves"))
    row["interactions"] = inter if any(row[f] is not None for f in ("likes", "comments", "shares", "saves")) else None
    row["engagement_rate"] = round(inter / row["views"], 4) if row["views"] else None
    row["avg_views"] = round(row["views"] / row["posts"]) if row["views"] is not None and row["posts"] else None
    return row


async def _group_stats(db: AsyncSession, tenant: Tenant, account_rows: list[dict]) -> list[dict]:
    """Une ligne par groupe visible qui a au moins un compte dans `account_rows`."""
    groups = await _visible_groups(db, tenant)
    if not groups:
        return []
    by_key = {(r["platform"], r["id"]): r for r in account_rows}
    members = (await db.execute(select(CmGroupAccount.group_id, CmGroupAccount.platform, CmGroupAccount.account_id)
                                .where(CmGroupAccount.group_id.in_([g.id for g in groups])))).all()
    rows: dict[int, dict] = {}
    for gid, p, aid in members:
        r = by_key.get((p, aid))
        if r is None:
            continue
        g = rows.setdefault(gid, {**_blank(), "accounts": 0, "followers": None, "followers_delta": None,
                                  "platforms": []})
        g["accounts"] += 1
        g["posts"] += r["posts"]
        if p not in g["platforms"]:
            g["platforms"].append(p)
        for f in ("views", "likes", "comments", "shares", "saves", "followers", "followers_delta"):
            if r[f] is not None:
                g[f] = (g[f] or 0) + r[f]
    out = []
    for g in groups:
        if g.id in rows:
            row = rows[g.id]
            row["platforms"] = [p for p in platforms.NAMES if p in row["platforms"]]
            out.append(_rates({**row, "id": g.id, "name": g.name, "color": g.color, "avatar_url": g.avatar_url}))
    return out


@router.get("/stats")
async def detailed_stats(org_id: Optional[int] = Query(None), group_id: Optional[int] = Query(None),
                         days: int = Query(30, ge=7, le=365),
                         q: Optional[str] = Query(None, max_length=100),
                         sort: Literal["views", "posts", "engagement_rate", "followers", "followers_delta", "likes", "name"] = "views",
                         order: Literal["asc", "desc"] = "desc",
                         db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Statistiques sur la période : par plateforme, par compte et au total.
    Vues et interactions = chiffres actuels des vidéos PUBLIÉES dans la période (sommés en SQL) ;
    abonnés = dernier relevé et évolution sur la période. `q`/`sort`/`order` : tableau par compte
    (les totaux portent toujours sur tout le périmètre)."""
    tenant = await _tenant(db, user, org_id)
    accounts, names = await tenant_index(db, tenant, group_id)
    since = utcnow() - timedelta(days=days)
    in_period = (_account_filter(CmVideo, accounts), CmVideo.published_at >= since)
    agg = (await db.execute(
        select(CmVideo.platform, CmVideo.account_id, func.count(CmVideo.id),
               *(func.sum(getattr(CmVideo, f)) for f in ("views", "likes", "comments", "shares", "saves")))
        .where(*in_period).group_by(CmVideo.platform, CmVideo.account_id)
    )).all()
    per_account = {(r[0], r[1]): {"posts": r[2], "views": r[3], "likes": r[4], "comments": r[5],
                                  "shares": r[6], "saves": r[7]} for r in agg}
    recent = (await db.execute(
        select(CmVideo.platform, CmVideo.published_at, CmVideo.views, CmVideo.likes, CmVideo.comments,
               CmVideo.shares, CmVideo.saves)
        .where(*in_period).order_by(CmVideo.published_at.desc()).limit(1000)
    )).all()

    stats = await _latest_stats_bulk(db, accounts, days)
    account_rows, by_platform = [], {}
    total = {**_blank(), "accounts": 0, "followers": None, "followers_delta": None}
    for p, a in accounts:
        stat, previous = stats.get((p, a.id), (None, None))
        view = cm.account_view(p, a, stat, previous)
        row = {**_blank(), **{k: (int(v) if v is not None else None) for k, v in per_account.get((p, a.id), {}).items()},
               "platform": p, "id": a.id, "name": view["name"],
               "avatar_url": view["avatar_url"], "stats_available": view["stats_available"],
               "followers": (view["stats"] or {}).get("followers"),
               "followers_delta": (view["stats"] or {}).get("delta_followers")}
        account_rows.append(_rates(row))
        plat = by_platform.setdefault(p, {**_blank(), "platform": p, "accounts": 0, "followers": None,
                                        "followers_delta": None, "metrics": METRICS[p]})
        for agg_row in (plat, total):
            agg_row["accounts"] += 1
            agg_row["posts"] += row["posts"]
            for f in ("views", "likes", "comments", "shares", "saves", "followers", "followers_delta"):
                if row[f] is not None:
                    agg_row[f] = (agg_row[f] or 0) + row[f]
    needle = (q or "").strip().lower().lstrip("@")
    shown = [r for r in account_rows if not needle or needle in (r["name"] or "").lower()]
    value = (lambda r: (r["name"] or "").lower().lstrip("@")) if sort == "name" else (lambda r: r[sort])
    group_rows = await _group_stats(db, tenant, account_rows)
    groups_shown = [r for r in group_rows if not needle or needle in (r["name"] or "").lower()]
    return {
        "days": days,
        "totals": _rates(total),
        "platforms": [_rates(by_platform[p]) for p in platforms.NAMES if p in by_platform],
        "accounts": _sort_rows(shown, sort, order, value),
        # Tableau « Par groupe » : mêmes chiffres additionnés par groupe (comptes du périmètre seulement), mêmes
        # recherche et tri que les comptes. Un compte dans deux groupes compte dans les deux.
        "groups": _sort_rows(groups_shown, sort, order, value),
        # Une ligne par vidéo pour la carte « meilleurs moments » (heure locale côté navigateur).
        "posts": [{"platform": r[0], "published_at": cm.iso(r[1]), "views": r[2],
                   "interactions": sum(x or 0 for x in r[3:7])} for r in reversed(recent)],
        "metrics": _metrics(),
    }


@router.delete("/videos/{video_id}")
async def remove_video(video_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """« Supprimer » une vidéo relevée sur un compte (publiée depuis Chapote ou ailleurs) : retirée du calendrier
    seulement, comme DELETE /targets/{id}/published. Le tiroir est celui, parmi ceux que je vois, qui contient le
    compte."""
    v = await db.get(CmVideo, video_id)
    tenant = None
    if v is not None:
        for tn in await cm_access._all_tenants(db, user):
            accounts, _ = await tenant_index(db, tn)
            if (v.platform, v.account_id) in {(p, a.id) for p, a in accounts}:
                tenant = tn
                break
    if v is None or tenant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vidéo introuvable")
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, v.platform, v.account_id, "edit")
    target = await db.get(CmTarget, v.target_id) if v.target_id else None
    out = await cm_remove.remove_online(db, user.id, v.platform, v.account_id, v.external_id, target=target)
    await db.commit()
    return out
