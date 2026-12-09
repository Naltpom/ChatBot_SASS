"""Briques Content tirées des relevés : âge et paliers des vidéos, heure d'une cible, chiffre d'une vidéo.

Un déclencheur `Poll` ne connaît pas les paramètres des automatisations : il émet des événements à des points fixes
(âges `AGES`, paliers `STEPS`, écarts `OFFSETS`) que `evaluate` compare aux paramètres.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import DateTime, Integer, and_, bindparam, func, or_, select, true
from sqlalchemy.dialects.postgresql import ARRAY

from src.models.cm import T_CANCELLED, T_DRAFT, CmPost, CmTarget, CmVideo, CmVideoSnapshot
from src.services import cm_access, platforms
from src.services import cm_bricks as b
from src.services import cm_service as cm
from src.services.bricks.content import TARGET_OUTPUTS, target_vars
from src.services.bricks.content_sources import FILTERS, account_value, count_param, matches
from src.services.cm_predictions import snapshot_step

AGES = (1, 2, 3, 6, 12, 24, 48, 72, 96, 120, 144, 168)
METRICS = ("views", "likes", "comments", "shares", "saves")
STEPS = (10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000, 1000000)
OFFSETS = (-1440, -360, -120, -60, -30, -15, -5, 5, 15, 30, 60, 120, 360, 1440)
MAX_HOURS = 720
# Retard toléré du premier relevé d'une vidéo avant qu'il ne serve que de point de départ, sans palier.
SNAPSHOT_MARGIN = timedelta(minutes=15)

VIDEO_OUTPUTS = {
    "video.id": "video", "video.platform": "platform", "video.account": "account", "video.title": "text",
    "video.url": "url", "video.published_at": "datetime", "video.age_hours": "number",
    **{f"video.{m}": "integer" for m in METRICS},
    "post.id": "post", "target.id": "target",
}
_NO_FIGURES = {m: None for m in METRICS}
_METRIC = {"type": "string", "enum": list(METRICS), "title": "Chiffre", "title_en": "Figure",
           "x-labels": ["vues", "j'aime", "commentaires", "partages", "enregistrements"],
           "x-labels_en": ["views", "likes", "comments", "shares", "saves"]}


def _offset(minutes: int, en: bool) -> str:
    n = abs(minutes)
    amount = f"{n // 60} h" if n % 60 == 0 else f"{n} min"
    if en:
        return f"{amount} {'before' if minutes < 0 else 'after'}"
    return f"{amount} {'avant' if minutes < 0 else 'après'}"


async def _drawers(db, pairs: set[tuple[str, int]]) -> dict[tuple[str, int], tuple]:
    out: dict[tuple[str, int], tuple] = {}
    for name in {p for p, _ in pairs}:
        adapter = platforms.find(name)
        model = adapter.model if adapter else None
        if model is None:
            continue
        ids = [i for p, i in pairs if p == name]
        rows = await db.execute(select(model.id, model.organization_id, model.owner_user_id)
                                 .where(model.id.in_(ids), model.revoked_at.is_(None)))
        out.update({(name, r.id): (r.organization_id, r.owner_user_id) for r in rows})
    return out


def _figures(row) -> dict:
    return {m: getattr(row, m) for m in METRICS}


class _Videos:
    """Vidéos avec leur tiroir et leur publication cm."""

    def __init__(self, videos: list[CmVideo]):
        self.videos = videos
        self.drawers: dict = {}
        self.posts: dict[int, int] = {}

    async def load(self, db) -> _Videos:
        self.drawers = await _drawers(db, {(v.platform, v.account_id) for v in self.videos})
        target_ids = [v.target_id for v in self.videos if v.target_id]
        if target_ids:
            rows = await db.execute(select(CmTarget.id, CmTarget.post_id).where(CmTarget.id.in_(target_ids)))
            self.posts = {r.id: r.post_id for r in rows}
        return self

    def event(self, key: str, v: CmVideo, at: datetime, figures: dict, dedup: str, **extra) -> Optional[b.Emitted]:
        drawer = self.drawers.get((v.platform, v.account_id))
        if drawer is None:
            return None
        data = {"platform": v.platform, "account_id": v.account_id, "title": v.title, "url": v.url,
                "published_at": cm.iso(v.published_at), "age_hours": (at - v.published_at) / timedelta(hours=1),
                "post_id": self.posts.get(v.target_id), "target_id": v.target_id, **figures, **extra}
        return b.Emitted(key=key, drawer=drawer, subject=("video", v.id), data=data, dedup=dedup)


async def _snapshots_at(db, points: list[tuple[int, int, datetime]]) -> dict[tuple[int, int], tuple[datetime, dict]]:
    """Dernier relevé de la vidéo à chaque point `(video_id, heures, instant)`, rangé par `(video_id, heures)`."""
    if not points:
        return {}
    s = CmVideoSnapshot
    ids, hours, ats = (list(c) for c in zip(*points))
    pts = func.unnest(bindparam("ids", ids, ARRAY(Integer)), bindparam("hours", hours, ARRAY(Integer)),
                      bindparam("ats", ats, ARRAY(DateTime))).table_valued("video_id", "hours", "at")
    pts = pts.render_derived(name="pts")
    last = select(s.at.label("snap_at"), *(getattr(s, m) for m in METRICS)).where(
        s.video_id == pts.c.video_id, s.at <= pts.c.at).order_by(s.at.desc()).limit(1).lateral("last")
    rows = await db.execute(select(pts.c.video_id, pts.c.hours, last).select_from(pts).join(last, true()))
    return {(r.video_id, r.hours): (r.snap_at, _figures(r)) for r in rows}


async def age_events(db, since: datetime, until: datetime) -> list[b.Emitted]:
    videos = (await db.execute(select(CmVideo).where(or_(*(and_(
        CmVideo.published_at > since - timedelta(hours=h), CmVideo.published_at <= until - timedelta(hours=h))
        for h in AGES))))).scalars().all()
    points = [(v.id, h, v.published_at + timedelta(hours=h)) for v in videos for h in AGES
              if since < v.published_at + timedelta(hours=h) <= until]
    snaps = await _snapshots_at(db, points)
    found = await _Videos(list(videos)).load(db)
    by_id = {v.id: v for v in videos}
    out = []
    for video_id, h, at in points:
        v = by_id[video_id]
        snap_at, figures = snaps.get((video_id, h), (None, _NO_FIGURES))
        current = v.stats_updated_at
        if current is not None and current <= at and (snap_at is None or current > snap_at):
            figures = _figures(v)
        out.append(found.event("content.video.age", v, at, figures, f"video:{v.id}:age:{h}", hours=h))
    return [e for e in out if e is not None]


async def threshold_events(db, since: datetime, until: datetime) -> list[b.Emitted]:
    """Paliers franchis par un relevé de la fenêtre au-dessus du plus haut chiffre déjà relevé. Sans relevé
    antérieur, une vidéo part de zéro, sauf si ce premier relevé arrive après l'écart normal entre deux relevés :
    il sert alors seulement de base."""
    s = CmVideoSnapshot
    snapped = select(s.video_id).where(s.at > since, s.at <= until)
    videos = (await db.execute(select(CmVideo).where(
        CmVideo.published_at > until - timedelta(hours=MAX_HOURS), CmVideo.published_at <= until,
        or_(CmVideo.id.in_(snapped), (CmVideo.stats_updated_at > since) & (CmVideo.stats_updated_at <= until)),
    ))).scalars().all()
    ids = [v.id for v in videos]
    series: dict[int, list[tuple[datetime, dict]]] = defaultdict(list)
    best: dict[int, dict] = defaultdict(dict)
    if ids:
        for r in await db.execute(select(s.video_id, s.at, *(getattr(s, m) for m in METRICS)).where(
                s.video_id.in_(ids), s.at > since, s.at <= until)):
            series[r.video_id].append((r.at, _figures(r)))
        for r in await db.execute(select(s.video_id, *(func.max(getattr(s, m)).label(m) for m in METRICS)).where(
                s.video_id.in_(ids), s.at <= since).group_by(s.video_id)):
            best[r.video_id] = {m: n for m, n in _figures(r).items() if n is not None}
    found = await _Videos(list(videos)).load(db)
    out = []
    for v in videos:
        seen = best[v.id]
        if v.stats_updated_at is not None and since < v.stats_updated_at <= until:
            series[v.id].append((v.stats_updated_at, _figures(v)))
        elif v.stats_updated_at is not None and v.stats_updated_at <= since:
            seen.update({m: max(n, seen.get(m, n)) for m, n in _figures(v).items() if n is not None})
        for at, figures in sorted(series[v.id], key=lambda p: p[0]):
            age = at - v.published_at
            for m in METRICS:
                cur = figures[m]
                if cur is None:
                    continue
                prev = seen.get(m)
                if prev is None and age > snapshot_step(age) + SNAPSHOT_MARGIN:
                    seen[m] = cur
                    continue
                prev = prev or 0
                if age <= timedelta(hours=MAX_HOURS):
                    out += [found.event("content.video.threshold", v, at, figures, f"video:{v.id}:{m}:{step}",
                                        metric=m, step=step) for step in STEPS if prev < step <= cur]
                seen[m] = max(prev, cur)
    return [e for e in out if e is not None]


async def target_time_events(db, since: datetime, until: datetime) -> list[b.Emitted]:
    rows = (await db.execute(select(CmTarget, CmPost).join(CmPost, CmPost.id == CmTarget.post_id).where(
        or_(*(and_(CmTarget.scheduled_at > since - timedelta(minutes=m),
                   CmTarget.scheduled_at <= until - timedelta(minutes=m)) for m in OFFSETS)),
        CmTarget.removed_at.is_(None), CmTarget.status.notin_((T_DRAFT, T_CANCELLED))))).all()
    out = []
    for t, post in rows:
        for minutes in OFFSETS:
            if since < t.scheduled_at + timedelta(minutes=minutes) <= until:
                out.append(b.Emitted(
                    key="content.target.time", drawer=(post.organization_id, post.owner_user_id),
                    subject=("target", t.id), dedup=f"target:{t.id}:time:{minutes}:{t.scheduled_at:%Y%m%dT%H%M%S}",
                    data={"platform": t.platform, "account_id": t.account_id, "post_id": post.id, "ref": post.ref,
                          "scheduled_at": cm.iso(t.scheduled_at), "minutes": minutes}))
    return out


async def _video_vars(ctx, params, event) -> dict:
    d = event.data
    return {
        "video.id": event.subject[1], "video.platform": d["platform"],
        "video.account": account_value(d["platform"], d["account_id"]), "video.title": d.get("title"),
        "video.url": d.get("url"), "video.published_at": d.get("published_at"), "video.age_hours": d.get("age_hours"),
        **{f"video.{m}": d.get(m) for m in METRICS},
        "post.id": d.get("post_id"), "target.id": d.get("target_id"),
    }


async def _age_matches(ctx, params, event) -> bool:
    return await matches(ctx, params, event) and event.data["hours"] == params["hours"]


async def _threshold_matches(ctx, params, event) -> bool:
    d = event.data
    return await matches(ctx, params, event) and d["metric"] == params["metric"] and d["step"] == params["value"] \
        and d["age_hours"] <= params["hours"]


async def _target_time_matches(ctx, params, event) -> bool:
    return await matches(ctx, params, event) and event.data["minutes"] == params["minutes"]


async def _video_of_drawer(ctx, video_id: int) -> Optional[CmVideo]:
    v = await ctx.db.get(CmVideo, video_id)
    adapter = platforms.find(v.platform) if v is not None else None
    if adapter is None or adapter.model is None or not cm_access.account_allowed(ctx.tenant, v.platform, v.account_id):
        return None
    model = adapter.model
    found = await ctx.db.scalar(select(model.id).where(model.id == v.account_id, ctx.tenant.where(model)))
    return v if found is not None else None


async def _metric_at_least(ctx, params) -> bool:
    """Chiffre porté par le déclencheur (vidéo à l'instant de l'événement), sinon chiffre actuel de la vidéo."""
    trigger = ctx.vars.get("trigger") or {}
    value = trigger.get(f"video.{params['metric']}")
    if value is None and trigger.get("video.id") is not None:
        video = await _video_of_drawer(ctx, trigger["video.id"])
        value = getattr(video, params["metric"]) if video is not None else None
    return value is not None and value >= params["value"]


b.trigger(
    "content.video.age", version=1, provider="content",
    label="Une vidéo a X heures", label_en="A video is X hours old",
    summary="quand une vidéo a {hours} h", summary_en="when a video is {hours} h old",
    params={"type": "object", "required": ["hours"], "properties": {
        "hours": {"type": "integer", "enum": list(AGES), "title": "Âge de la vidéo", "title_en": "Video age",
                  "x-labels": [f"{h} h" for h in AGES], "x-labels_en": [f"{h} h" for h in AGES]}, **FILTERS}},
    outputs=VIDEO_OUTPUTS, source=b.Poll(every=timedelta(minutes=5), fn=age_events),
    evaluate=_age_matches, run=_video_vars, history=age_events,
)

b.trigger(
    "content.video.threshold", version=1, provider="content",
    label="Une vidéo atteint un palier", label_en="A video reaches a milestone",
    summary="quand une vidéo atteint {value} {metric} en {hours} h",
    summary_en="when a video reaches {value} {metric} within {hours} h",
    params={"type": "object", "required": ["metric", "value", "hours"], "properties": {
        "metric": _METRIC, "value": count_param(STEPS, "Palier", "Milestone"),
        "hours": {"type": "integer", "minimum": 1, "maximum": MAX_HOURS, "title": "En moins de (heures)",
                  "title_en": "Within (hours)"}, **FILTERS}},
    outputs=VIDEO_OUTPUTS, source=b.Poll(every=timedelta(minutes=15), fn=threshold_events),
    evaluate=_threshold_matches, run=_video_vars, history=threshold_events,
)

b.trigger(
    "content.target.time", version=1, provider="content",
    label="Avant ou après l'heure d'une publication", label_en="Before or after a post's time",
    summary="à {minutes} min de l'heure prévue d'une publication",
    summary_en="{minutes} min from a post's scheduled time",
    params={"type": "object", "required": ["minutes"], "properties": {
        "minutes": {"type": "integer", "enum": list(OFFSETS), "title": "Moment", "title_en": "When",
                    "x-labels": [_offset(m, False) for m in OFFSETS],
                    "x-labels_en": [_offset(m, True) for m in OFFSETS]}, **FILTERS}},
    outputs=dict(TARGET_OUTPUTS), needs=("post", "target"),
    source=b.Poll(every=timedelta(minutes=1), fn=target_time_events),
    evaluate=_target_time_matches, run=target_vars, history=target_time_events,
)

b.condition(
    "content.video.metric", version=1, provider="content",
    label="Chiffre d'une vidéo", label_en="Video figure",
    summary="si {metric} ≥ {value}", summary_en="if {metric} ≥ {value}",
    params={"type": "object", "required": ["metric", "value"], "properties": {
        "metric": _METRIC, "value": {"type": "integer", "minimum": 0, "title": "Au moins", "title_en": "At least"}}},
    outputs={}, needs=("video",), evaluate=_metric_at_least,
)
