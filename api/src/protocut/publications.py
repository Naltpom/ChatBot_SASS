"""État de publication des clips, lu dans le planning de cm (`cm_posts`, `cm_targets`).

Calculé à chaque réponse, jamais écrit dans `job.json`. Un clip est relié à ses publications par sa référence
`proto-cut/<projet>/<clip>`, et par `scheduled.post_id` pour une publication faite sans référence. Seules comptent les
publications créées par le propriétaire du projet (`owner_user_id`), lues dans tous ses espaces : la référence d'un
clip se recopie, elle ne donne pas le droit de changer l'état du clip d'un autre. Projet sans propriétaire (admins de CM
seulement) : toutes.

`clip_slots` lit les heures déjà prises par des clips sur des comptes (placement de la programmation automatique).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import and_, or_, select

from src.models.cm import (
    POST_READY,
    T_AWAITING_ROUTINE,
    T_CANCELLED,
    T_DISPATCHING,
    T_DRAFT,
    T_FAILED,
    T_INBOX,
    T_MANUAL,
    T_PUBLISHED,
    T_PUBLISHING,
    T_ROUTINE_CLAIMED,
    T_SCHEDULED,
    CmPost,
    CmTarget,
)

PENDING = (T_SCHEDULED, T_AWAITING_ROUTINE, T_ROUTINE_CLAIMED, T_DISPATCHING, T_PUBLISHING)
# Heure passée ou brouillon déjà dans l'app : rien n'est sûr d'être en ligne, et aucune heure à venir à montrer.
BY_HAND = (T_MANUAL, T_INBOX)


REF_PREFIX = "proto-cut/"


def clip_ref(job_id: str, clip_id: str) -> str:
    return f"{REF_PREFIX}{job_id}/{clip_id}"


def _epoch(dt: datetime) -> float:
    """Les dates de cm sont en UTC naïf."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt.isoformat(timespec="seconds") + "Z"


def _earliest(cur: Optional[datetime], dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return cur
    return dt if cur is None or dt < cur else cur


def clip_publication(rows: list[dict[str, Any]], clip_created_at: Optional[float]) -> dict:
    """`rows` : une ligne par cible des publications candidates du clip (`post_id`, `ref`, `post_status`, `user_id`,
    `post_created_at`, `variant_of` de la publication ; `platform`, `status`, `scheduled_at`, `published_at`,
    `removed_at` de la cible). Rend `{state, published, scheduled, failed, removed, draft, manual, next_at,
    published_at, platforms}` : compteurs en nombre de cibles, dates ISO UTC, plateformes triées."""
    n = {"published": 0, "scheduled": 0, "failed": 0, "removed": 0, "draft": 0, "manual": 0}
    next_at: Optional[datetime] = None
    published_at: Optional[datetime] = None
    platforms: set[str] = set()
    for r in rows:
        if r["post_status"] != POST_READY or r["variant_of"] is not None:
            continue
        # Les ids de clip se réutilisent (nouvelle sélection, clip supprimé puis ajouté) : une publication plus ancienne
        # que le clip appartient à un clip précédent du même id.
        if clip_created_at is not None and r["post_created_at"] is not None \
                and _epoch(r["post_created_at"]) < clip_created_at:
            continue
        st = r["status"]
        if st == T_PUBLISHED or (st == T_CANCELLED and r["published_at"] is not None):
            n["published"] += 1
            published_at = _earliest(published_at, r["published_at"])
            platforms.add(r["platform"])
        elif st in PENDING:
            n["scheduled"] += 1
            next_at = _earliest(next_at, r["scheduled_at"])
            platforms.add(r["platform"])
        elif st in BY_HAND:
            n["scheduled"] += 1
            n["manual"] += 1
            platforms.add(r["platform"])
        elif st == T_DRAFT:
            n["draft"] += 1
        elif st == T_FAILED:
            n["failed"] += 1
            platforms.add(r["platform"])
        elif st == T_CANCELLED and r["removed_at"] is not None:
            n["removed"] += 1
    state = "published" if n["published"] else "scheduled" if n["scheduled"] else "failed" if n["failed"] else "none"
    return {"state": state, **n, "next_at": _iso(next_at), "published_at": _iso(published_at),
            "platforms": sorted(platforms)}


PG_INT_MAX = 2_147_483_647


def _valid_post_id(pid: Any) -> bool:
    """`cm_posts.id` est un int32 : une valeur hors bornes ferait échouer toute la requête (asyncpg)."""
    return isinstance(pid, int) and not isinstance(pid, bool) and 0 < pid <= PG_INT_MAX


async def attach(db, jobs: list[dict]) -> None:
    """Pose `clip["publication"]` sur chaque clip des projets donnés, en une seule requête (aucune sans clip)."""
    refs: list[str] = []
    post_ids: list[int] = []
    for j in jobs:
        for c in j.get("clips") or []:
            refs.append(clip_ref(j["id"], c["id"]))
            pid = (c.get("scheduled") or {}).get("post_id")
            if _valid_post_id(pid):
                post_ids.append(pid)
    if not refs:
        return
    conds = [CmPost.ref.in_(refs)]
    if post_ids:
        conds.append(CmPost.id.in_(post_ids))
    result = await db.execute(
        select(CmPost.id, CmPost.ref, CmPost.status, CmPost.user_id, CmPost.created_at, CmPost.variant_of,
               CmTarget.platform, CmTarget.status, CmTarget.scheduled_at, CmTarget.published_at, CmTarget.removed_at)
        .join(CmTarget, CmTarget.post_id == CmPost.id)
        .where(or_(*conds)))
    by_post: dict[int, list[dict]] = {}
    by_ref: dict[str, set[int]] = {}
    for (pid, ref, post_status, user_id, post_created_at, variant_of,
         platform, status, scheduled_at, published_at, removed_at) in result.all():
        by_post.setdefault(pid, []).append({
            "post_id": pid, "ref": ref, "post_status": post_status, "user_id": user_id,
            "post_created_at": post_created_at, "variant_of": variant_of, "platform": platform, "status": status,
            "scheduled_at": scheduled_at, "published_at": published_at, "removed_at": removed_at})
        if ref is not None:
            by_ref.setdefault(ref, set()).add(pid)
    for j in jobs:
        owner = j.get("owner_user_id")
        for c in j.get("clips") or []:
            ref = clip_ref(j["id"], c["id"])
            found = {pid for pid in by_ref.get(ref, ()) if owner is None or by_post[pid][0]["user_id"] == owner}
            sched = c.get("scheduled") or {}
            pid, by = sched.get("post_id"), sched.get("by")
            # `post_id` vient du front sans contrôle : il ne compte que pour une publication de la même personne, sans
            # référence ou avec celle du clip.
            if _valid_post_id(pid) and pid in by_post and by is not None and (owner is None or by == owner):
                head = by_post[pid][0]
                if head["user_id"] == by and head["ref"] in (None, ref):
                    found.add(pid)
            rows = [r for p in sorted(found) for r in by_post[p]]
            c["publication"] = clip_publication(rows, c.get("created_at"))


def summary_counts(job: dict) -> dict:
    """`{published, scheduled, failed, none}` d'un projet : les trois premiers quel que soit le statut du clip, `none`
    seulement sur les clips créés (`done`)."""
    out = {"published": 0, "scheduled": 0, "failed": 0, "none": 0}
    for c in job.get("clips") or []:
        state = (c.get("publication") or {}).get("state") or "none"
        if state != "none":
            out[state] += 1
        elif c.get("status") == "done":
            out["none"] += 1
    return out


async def clip_slots(db, accounts: list[tuple[str, int]], since: datetime) -> list[list[datetime]]:
    """Heures (UTC, avec fuseau) des cibles de clips (`proto-cut/…`, tous projets) en attente ou en ligne depuis
    `since`, une liste par compte de `accounts` ((plateforme, id), même ordre). Les autres publications ne comptent pas :
    les clips se placent entre eux."""
    if not accounts:
        return []
    since = since.astimezone(timezone.utc).replace(tzinfo=None)
    result = await db.execute(
        select(CmTarget.platform, CmTarget.account_id, CmTarget.status, CmTarget.scheduled_at, CmTarget.published_at)
        .join(CmPost, CmPost.id == CmTarget.post_id)
        .where(CmPost.ref.startswith(REF_PREFIX, autoescape=True), CmPost.status == POST_READY,
               CmPost.variant_of.is_(None),
               or_(*(and_(CmTarget.platform == p, CmTarget.account_id == a) for p, a in accounts)),
               or_(CmTarget.scheduled_at >= since, CmTarget.published_at >= since)))
    by_account: dict[tuple[str, int], list[datetime]] = {key: [] for key in accounts}
    for platform, account_id, status, scheduled_at, published_at in result.all():
        online = status == T_PUBLISHED or (status == T_CANCELLED and published_at is not None)
        if online:
            at = published_at or scheduled_at
        elif status in PENDING or status in BY_HAND:
            at = scheduled_at
        else:
            continue
        if at is not None and at >= since:
            by_account[(platform, account_id)].append(at.replace(tzinfo=timezone.utc))
    return [sorted(by_account[key]) for key in accounts]
