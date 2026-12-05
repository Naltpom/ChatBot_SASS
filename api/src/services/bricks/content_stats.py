"""Briques Content tirées des relevés : âge et paliers des vidéos, heure d'une cible, chiffre d'une vidéo.

Un déclencheur `Poll` ne connaît pas les paramètres des automatisations : il émet des événements à des points fixes
(âges `AGES`, paliers `STEPS`, écarts `OFFSETS`) que `evaluate` compare aux paramètres.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import or_, select

from src.models.cm import T_CANCELLED, T_DRAFT, CmGroupAccount, CmPost, CmTarget, CmVideo, CmVideoSnapshot
from src.services import cm_access, platforms
from src.services import cm_bricks as b

AGES = (1, 2, 3, 6, 12, 24, 48, 72, 96, 120, 144, 168)
METRICS = ("views", "likes", "comments", "shares", "saves")
STEPS = (10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000, 1000000)
OFFSETS = (-1440, -360, -120, -60, -30, -15, -5, 5, 15, 30, 60, 120, 360, 1440)
MAX_HOURS = 720

FILTERS = {
    "platforms": {"type": "array", "items": {"type": "string"}, "x-source": "platforms"},
    "accounts": {"type": "array", "items": {"type": "string"}, "x-source": "accounts"},
    "groups": {"type": "array", "items": {"type": "integer"}, "x-source": "groups"},
}
VIDEO_OUTPUTS = {
    "video.id": "video", "video.platform": "platform", "video.account": "account", "video.title": "text",
    "video.url": "url", "video.published_at": "datetime", "video.age_hours": "number",
    **{f"video.{m}": "integer" for m in METRICS},
    "post.id": "post", "target.id": "target",
}


async def _matches(ctx: b.RunContext, params: dict, platform: str, account_id: int) -> bool:
    """Compte visible par le tiroir et retenu par les filtres plateformes, comptes et groupes."""
    if not cm_access.account_allowed(ctx.tenant, platform, account_id):
        return False
    if params.get("platforms") and platform not in params["platforms"]:
        return False
    if params.get("accounts") and f"{platform}:{account_id}" not in params["accounts"]:
        return False
    if params.get("groups"):
        found = await ctx.db.scalar(select(CmGroupAccount.id).where(
            CmGroupAccount.group_id.in_(params["groups"]), CmGroupAccount.platform == platform,
            CmGroupAccount.account_id == account_id).limit(1))
        return found is not None
    return True


async def _drawers(db, pairs: set[tuple[str, int]]) -> dict[tuple[str, int], tuple]:
    out: dict[tuple[str, int], tuple] = {}
    for name in {p for p, _ in pairs}:
        adapter = platforms.find(name)
        model = adapter.model if adapter else None
        if model is None:
            continue
        ids = [i for p, i in pairs if p == name]
        rows = await db.execute(select(model.id, model.organization_id, model.owner_user_id).where(model.id.in_(ids)))
        out.update({(name, r.id): (r.organization_id, r.owner_user_id) for r in rows})
    return out


def _figures(row) -> dict:
    return {m: getattr(row, m) for m in METRICS}


class _Videos:
    """Vidéos d'une fenêtre avec leur tiroir, leur publication cm et leurs relevés jusqu'à `until`."""

    def __init__(self, videos: list[CmVideo]):
        self.videos = videos
        self.drawers: dict = {}
        self.posts: dict[int, int] = {}
        self.series: dict[int, list[tuple[datetime, dict]]] = {}

    async def load(self, db, until: datetime) -> _Videos:
        ids = [v.id for v in self.videos]
        self.drawers = await _drawers(db, {(v.platform, v.account_id) for v in self.videos})
        target_ids = [v.target_id for v in self.videos if v.target_id]
        if target_ids:
            rows = await db.execute(select(CmTarget.id, CmTarget.post_id).where(CmTarget.id.in_(target_ids)))
            self.posts = {r.id: r.post_id for r in rows}
        snaps = (await db.execute(select(CmVideoSnapshot).where(
            CmVideoSnapshot.video_id.in_(ids), CmVideoSnapshot.at <= until))).scalars().all()
        for v in self.videos:
            points = [(s.at, _figures(s)) for s in snaps if s.video_id == v.id]
            if v.stats_updated_at is not None and v.stats_updated_at <= until:
                points.append((v.stats_updated_at, _figures(v)))
            self.series[v.id] = sorted(points, key=lambda p: p[0])
        return self

    def figures_at(self, v: CmVideo, at: datetime) -> dict:
        before = [f for t, f in self.series[v.id] if t <= at]
        return before[-1] if before else {m: None for m in METRICS}

    def event(self, key: str, v: CmVideo, at: datetime, figures: dict, dedup: str, **extra) -> Optional[b.Emitted]:
        drawer = self.drawers.get((v.platform, v.account_id))
        if drawer is None:
            return None
        data = {"platform": v.platform, "account_id": v.account_id, "title": v.title, "url": v.url,
                "published_at": v.published_at.isoformat(), "age_hours": (at - v.published_at) / timedelta(hours=1),
                "post_id": self.posts.get(v.target_id), "target_id": v.target_id, **figures, **extra}
        return b.Emitted(key=key, drawer=drawer, subject=("video", v.id), data=data, dedup=dedup)


async def age_events(db, since: datetime, until: datetime) -> list[b.Emitted]:
    videos = (await db.execute(select(CmVideo).where(
        CmVideo.published_at > since - timedelta(hours=max(AGES)),
        CmVideo.published_at <= until - timedelta(hours=min(AGES))))).scalars().all()
    found = await _Videos(list(videos)).load(db, until)
    out = []
    for v in found.videos:
        for h in AGES:
            at = v.published_at + timedelta(hours=h)
            if since < at <= until:
                out.append(found.event("content.video.age", v, at, found.figures_at(v, at),
                                       f"video:{v.id}:age:{h}", hours=h))
    return [e for e in out if e is not None]


async def threshold_events(db, since: datetime, until: datetime) -> list[b.Emitted]:
    """Paliers franchis entre un relevé de la fenêtre et le relevé précédent de la vidéo (zéro avant le premier)."""
    snapped = select(CmVideoSnapshot.video_id).where(CmVideoSnapshot.at > since, CmVideoSnapshot.at <= until)
    videos = (await db.execute(select(CmVideo).where(
        CmVideo.published_at > until - timedelta(hours=MAX_HOURS), CmVideo.published_at <= until,
        or_(CmVideo.id.in_(snapped), (CmVideo.stats_updated_at > since) & (CmVideo.stats_updated_at <= until)),
    ))).scalars().all()
    found = await _Videos(list(videos)).load(db, until)
    out = []
    for v in found.videos:
        series = found.series[v.id]
        for i, (at, figures) in enumerate(series):
            if not since < at <= until or at - v.published_at > timedelta(hours=MAX_HOURS):
                continue
            for m in METRICS:
                cur = figures[m]
                if cur is None:
                    continue
                prev = next((f[m] for _, f in reversed(series[:i]) if f[m] is not None), 0)
                out += [found.event("content.video.threshold", v, at, figures, f"video:{v.id}:{m}:{step}",
                                    metric=m, step=step) for step in STEPS if prev < step <= cur]
    return [e for e in out if e is not None]


async def target_time_events(db, since: datetime, until: datetime) -> list[b.Emitted]:
    rows = (await db.execute(select(CmTarget, CmPost).join(CmPost, CmPost.id == CmTarget.post_id).where(
        CmTarget.scheduled_at > since - timedelta(minutes=max(OFFSETS)),
        CmTarget.scheduled_at <= until - timedelta(minutes=min(OFFSETS)),
        CmTarget.removed_at.is_(None), CmTarget.status.notin_((T_DRAFT, T_CANCELLED))))).all()
    out = []
    for t, post in rows:
        for minutes in OFFSETS:
            if since < t.scheduled_at + timedelta(minutes=minutes) <= until:
                out.append(b.Emitted(
                    key="content.target.time", drawer=(post.organization_id, post.owner_user_id),
                    subject=("target", t.id), dedup=f"target:{t.id}:time:{minutes}:{t.scheduled_at:%Y%m%dT%H%M%S}",
                    data={"platform": t.platform, "account_id": t.account_id, "post_id": post.id, "ref": post.ref,
                          "title": post.title, "status": t.status, "scheduled_at": t.scheduled_at.isoformat(),
                          "minutes": minutes}))
    return out


async def _video_vars(ctx, params, event) -> dict:
    d = event.data
    return {
        "video.id": event.subject[1], "video.platform": d["platform"],
        "video.account": f"{d['platform']}:{d['account_id']}", "video.title": d.get("title"),
        "video.url": d.get("url"), "video.published_at": d.get("published_at"), "video.age_hours": d.get("age_hours"),
        **{f"video.{m}": d.get(m) for m in METRICS},
        "post.id": d.get("post_id"), "target.id": d.get("target_id"),
    }


async def _age_matches(ctx, params, event) -> bool:
    return event.data["hours"] == params["hours"] and \
        await _matches(ctx, params, event.data["platform"], event.data["account_id"])


async def _threshold_matches(ctx, params, event) -> bool:
    d = event.data
    return d["metric"] == params["metric"] and d["step"] == params["value"] and d["age_hours"] <= params["hours"] \
        and await _matches(ctx, params, d["platform"], d["account_id"])


async def _target_time_matches(ctx, params, event) -> bool:
    return event.data["minutes"] == params["minutes"] and \
        await _matches(ctx, params, event.data["platform"], event.data["account_id"])


async def _target_vars(ctx, params, event) -> dict:
    d = event.data
    return {"post.id": d["post_id"], "post.ref": d.get("ref"), "post.title": d.get("title"),
            "target.id": event.subject[1], "target.platform": d["platform"],
            "target.account": f"{d['platform']}:{d['account_id']}", "target.status": d.get("status"),
            "target.scheduled_at": d.get("scheduled_at")}


async def _metric_at_least(ctx, params) -> bool:
    """Chiffre porté par le déclencheur (vidéo à l'instant de l'événement), sinon chiffre actuel de la vidéo."""
    trigger = ctx.vars.get("trigger") or {}
    value = trigger.get(f"video.{params['metric']}")
    if value is None and trigger.get("video.id") is not None:
        video = await ctx.db.get(CmVideo, trigger["video.id"])
        value = getattr(video, params["metric"]) if video is not None else None
    return value is not None and value >= params["value"]


b.trigger(
    "content.video.age", version=1, provider="content",
    label="Une vidéo a X heures", label_en="A video is X hours old",
    summary="quand une vidéo a {hours} h", summary_en="when a video is {hours} h old",
    params={"type": "object", "required": ["hours"], "properties": {
        "hours": {"type": "integer", "enum": list(AGES)}, **FILTERS}},
    outputs=VIDEO_OUTPUTS, source=b.Poll(every=timedelta(minutes=5), fn=age_events),
    evaluate=_age_matches, run=_video_vars, history=age_events,
)

b.trigger(
    "content.video.threshold", version=1, provider="content",
    label="Une vidéo atteint un palier", label_en="A video reaches a milestone",
    summary="quand une vidéo atteint {value} {metric} en {hours} h",
    summary_en="when a video reaches {value} {metric} within {hours} h",
    params={"type": "object", "required": ["metric", "value", "hours"], "properties": {
        "metric": {"type": "string", "enum": list(METRICS)},
        "value": {"type": "integer", "enum": list(STEPS)},
        "hours": {"type": "integer", "minimum": 1, "maximum": MAX_HOURS}, **FILTERS}},
    outputs=VIDEO_OUTPUTS, source=b.Poll(every=timedelta(minutes=15), fn=threshold_events),
    evaluate=_threshold_matches, run=_video_vars, history=threshold_events,
)

b.trigger(
    "content.target.time", version=1, provider="content",
    label="Avant ou après l'heure d'une publication", label_en="Before or after a post's time",
    summary="à {minutes} min de l'heure prévue d'une publication",
    summary_en="{minutes} min from a post's scheduled time",
    params={"type": "object", "required": ["minutes"], "properties": {
        "minutes": {"type": "integer", "enum": list(OFFSETS)}, **FILTERS}},
    outputs={"post.id": "post", "post.ref": "text", "post.title": "text", "target.id": "target",
             "target.platform": "platform", "target.account": "account", "target.status": "text",
             "target.scheduled_at": "datetime"},
    source=b.Poll(every=timedelta(minutes=1), fn=target_time_events),
    evaluate=_target_time_matches, run=_target_vars, history=target_time_events,
)

b.condition(
    "content.video.metric", version=1, provider="content",
    label="Chiffre d'une vidéo", label_en="Video figure",
    summary="si {metric} ≥ {value}", summary_en="if {metric} ≥ {value}",
    params={"type": "object", "required": ["metric", "value"], "properties": {
        "metric": {"type": "string", "enum": list(METRICS)}, "value": {"type": "integer", "minimum": 0}}},
    outputs={}, needs=("video",), evaluate=_metric_at_least,
)
