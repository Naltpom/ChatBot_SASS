"""Données des widgets de l'écran d'accueil de l'app (docs/CM.md, « Widgets de l'écran d'accueil ») : une seule
lecture, faite par l'app au premier plan comme en arrière-plan, qui ne réveille aucune plateforme."""
from __future__ import annotations

from datetime import datetime, timedelta
from statistics import median
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import (
    POST_KIND_VIDEO,
    POST_RECEIVING,
    T_AWAITING_ROUTINE,
    T_FAILED,
    T_SCHEDULED,
    CmComment,
    CmPost,
    CmTarget,
    CmVideo,
)
from src.cm.apps.content.stats import predictions as pred
from src.cm.core.tenant import Tenant
from src.services import cm_service as cm
from src.services.cm_account_stats import _account_filter, _latest_stats_bulk

UPCOMING = 6
COMMENTS = 5
COMMENT_CHARS = 200
# Vidéos précédentes comparées à la dernière, au même âge : assez pour qu'un succès isolé ne fasse pas la norme.
BASELINE_VIDEOS = 10
BASELINE_MIN = 3
BASELINE_DAYS = 180
MAX_COMPARE_HOURS = 168
BETTER, WORSE = 1.2, 0.8


def parse_keys(raw: Optional[str]) -> Optional[set[tuple[str, int]]]:
    """« instagram:3,tiktok:5 » → {(plateforme, id)} ; None sans sélection (tous les comptes du périmètre)."""
    keys = set()
    for part in (raw or "").split(","):
        platform, _, rid = part.strip().partition(":")
        if platform and rid.isdigit():
            keys.add((platform, int(rid)))
    return keys or None


def verdict(ratio: Optional[float]) -> Optional[str]:
    if ratio is None:
        return None
    return "better" if ratio >= BETTER else "worse" if ratio <= WORSE else "usual"


def usual_value(values: list[float]) -> Optional[float]:
    """Médiane plutôt que moyenne : une vidéo virale parmi dix ne fait pas croire que toutes les autres ont raté."""
    return float(median(values)) if len(values) >= BASELINE_MIN else None


def _ratio(now: Optional[float], usual: Optional[float]) -> Optional[float]:
    if now is None or not usual:
        return None
    return round(now / usual, 3)


async def _compare(db: AsyncSession, v: CmVideo, now: datetime) -> Optional[dict]:
    """La dernière vidéo face aux précédentes du même compte, toutes lues au même âge dans leurs relevés datés."""
    read_at = min(v.stats_updated_at or now, now)
    hours = min(int((read_at - v.published_at) / timedelta(hours=1)), MAX_COMPARE_HOURS)
    if hours < 1:
        return None
    others = (await db.execute(select(CmVideo.id, CmVideo.published_at).where(
        CmVideo.platform == v.platform, CmVideo.account_id == v.account_id, CmVideo.id != v.id,
        CmVideo.published_at < v.published_at, CmVideo.published_at >= now - timedelta(days=BASELINE_DAYS))
        .order_by(CmVideo.published_at.desc()).limit(BASELINE_VIDEOS))).all()
    points = await pred.video_points(db, [v.id, *(o.id for o in others)])
    out: dict = {"hours": hours, "sample": 0}
    for metric in ("views", "likes"):
        current = getattr(v, metric)
        if hours == MAX_COMPARE_HOURS:
            # Plus vieille que la fenêtre : son chiffre du jour n'est pas comparable à ceux des autres à 7 jours.
            own = pred.value_at(v.published_at, hours, points.get(v.id, []), metric)
            current = own[0] if own else None
        values = [hit[0] for o in others
                  if (hit := pred.value_at(o.published_at, hours, points.get(o.id, []), metric)) is not None]
        usual = usual_value(values)
        ratio = _ratio(current, usual)
        out[f"{metric}_usual"] = usual
        out[f"{metric}_ratio"] = ratio
        out[f"{metric}_verdict"] = verdict(ratio)
        out["sample"] = max(out["sample"], len(values))
    return out


def _diff(stat, previous, field: str) -> Optional[int]:
    now, before = getattr(stat, field, None), getattr(previous, field, None)
    return now - before if now is not None and before is not None else None


async def data(db: AsyncSession, tenant: Tenant, accounts: list, names: dict,
               keys: Optional[set[tuple[str, int]]]) -> dict:
    now = utcnow()
    if keys is not None:
        accounts = [(p, a) for p, a in accounts if (p, a.id) in keys]
    bulk = await _latest_stats_bulk(db, accounts, 1)
    rows, totals = [], dict.fromkeys(("followers", "followers_delta", "views", "views_delta", "likes", "likes_delta",
                                      "videos", "videos_delta"))
    for p, a in accounts:
        stat, previous = bulk.get((p, a.id), (None, None))
        view = cm.account_view(p, a, stat, previous)
        s = view["stats"] or {}
        row = {"key": f"{p}:{a.id}", "platform": p, "id": a.id, "name": view["name"], "avatar_url": view["avatar_url"],
               "needs_reconnect": view["status"] in ("expired", "update_permissions"),
               "followers": s.get("followers"), "followers_delta": s.get("delta_followers"),
               "views": s.get("views"), "views_delta": s.get("delta_views"), "likes": s.get("likes"),
               "likes_delta": _diff(stat, previous, "likes"), "videos": s.get("videos"),
               "videos_delta": _diff(stat, previous, "videos")}
        rows.append(row)
        for f in totals:
            if row[f] is not None:
                totals[f] = (totals[f] or 0) + row[f]
    if not accounts:
        return {"generated_at": cm.iso(now), "accounts": [], "totals": totals, "upcoming": [], "upcoming_count": 0,
                "comments": {"unread": 0, "latest": []}, "failed": 0, "last_video": None}

    queued = (CmTarget.status.in_((T_SCHEDULED, T_AWAITING_ROUTINE)), CmTarget.scheduled_at >= now - timedelta(minutes=5))
    scope = (tenant.where(CmPost), _account_filter(CmTarget, accounts), CmPost.status != POST_RECEIVING)
    upcoming = (await db.execute(select(CmTarget, CmPost).join(CmPost, CmPost.id == CmTarget.post_id)
                                 .where(*scope, *queued).order_by(CmTarget.scheduled_at, CmTarget.id)
                                 .limit(UPCOMING))).all()
    upcoming_count = (await db.execute(select(func.count()).select_from(CmTarget).join(CmPost, CmPost.id == CmTarget.post_id)
                                       .where(*scope, *queued))).scalar() or 0
    failed = (await db.execute(select(func.count()).select_from(CmTarget).join(CmPost, CmPost.id == CmTarget.post_id)
                               .where(*scope, CmTarget.status == T_FAILED,
                                      CmTarget.updated_at >= now - timedelta(days=7)))).scalar() or 0

    unread_filter = (_account_filter(CmComment, accounts), CmComment.status == "new")
    unread = (await db.execute(select(func.count()).select_from(CmComment).where(*unread_filter))).scalar() or 0
    comments = (await db.execute(select(CmComment).where(*unread_filter)
                                 .order_by(CmComment.published_at.desc().nulls_last(), CmComment.id.desc())
                                 .limit(COMMENTS))).scalars().all()

    last = (await db.execute(select(CmVideo).where(_account_filter(CmVideo, accounts), CmVideo.published_at.is_not(None),
                                                   CmVideo.published_at <= now)
                             .order_by(CmVideo.published_at.desc(), CmVideo.id.desc()).limit(1))).scalar_one_or_none()
    last_video = None
    if last is not None:
        last_video = {"id": last.id, "platform": last.platform, "account_id": last.account_id,
                      "account_name": names.get((last.platform, last.account_id)), "title": last.title,
                      "thumbnail_url": last.thumbnail_url, "published_at": cm.iso(last.published_at),
                      "views": last.views, "likes": last.likes, "comments": last.comments,
                      "compare": await _compare(db, last, now)}

    return {
        "generated_at": cm.iso(now),
        "accounts": rows,
        "totals": totals,
        "upcoming": [{"id": t.id, "post_id": post.id, "platform": t.platform, "account_id": t.account_id,
                      "account_name": names.get((t.platform, t.account_id)), "title": post.title,
                      "kind": post.kind or POST_KIND_VIDEO, "scheduled_at": cm.iso(t.scheduled_at)}
                     for t, post in upcoming],
        "upcoming_count": upcoming_count,
        "comments": {"unread": unread, "latest": [
            {"id": c.id, "platform": c.platform, "account_id": c.account_id,
             "account_name": names.get((c.platform, c.account_id)), "author": c.author,
             "text": (c.text or "")[:COMMENT_CHARS], "published_at": cm.iso(c.published_at)} for c in comments]},
        "failed": failed,
        "last_video": last_video,
    }
