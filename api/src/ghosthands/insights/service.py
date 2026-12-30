"""Ce que font les comptes de l'app, pour l'admin : vue d'ensemble d'un groupe (bêta-testeurs ou tous les comptes reliés
à l'app) et fiche d'un compte. Tout est lu dans les tables existantes, rien n'est écrit. Les événements de l'app gardent
90 jours (purge de la télémétrie) ; un événement envoyé avant la connexion compte pour le compte relié ensuite au même
téléphone."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import Select, distinct, extract, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.favorites.models import GhFavorite
from src.ghosthands.feed.models import GhFeedEvent
from src.ghosthands.game.models import GhGameScore
from src.ghosthands.progress.models import GhPracticeDay, GhSongProgress
from src.ghosthands.social.common import iso
from src.ghosthands.social.models import GhComment, GhProfile
from src.ghosthands.telemetry.models import GhEvent
from src.models.music import MusicAppDevice, MusicBetaSignup, MusicCompositionSubmission as Sub, MusicSheet
from src.models.user import User

PARIS = ZoneInfo("Europe/Paris")
ONLINE = timedelta(minutes=15)
IDLE = timedelta(days=3)
SLOT_HOURS = 2
Scope = Literal["beta", "all"]
STEPS = ("joined", "opened", "onboarding", "played", "game", "returned")
FEATURES = ("play_start", "game_start", "feed", "favorite", "post", "share", "challenge_sent", "referral_sent",
            "offer_view", "purchase")
TIMELINE_EVENTS = ("app_open", "signup", "onboarding_done", "offer_view", "purchase", "share", "challenge_sent",
                   "referral_sent", "calibrated", "play_start", "play_end", "game_start", "game_end")


async def song_titles(db: AsyncSession, keys: set[str]) -> dict[str, str]:
    """Titre de chaque morceau nommé `s<id>` (catalogue) ou `p<id>` (publication)."""
    sheets = {int(k[1:]) for k in keys if k.startswith("s")}
    posts = {int(k[1:]) for k in keys if k.startswith("p")}
    out: dict[str, str] = {}
    if sheets:
        out |= {f"s{i}": t for i, t in (await db.execute(
            select(MusicSheet.id, MusicSheet.piece_title).where(MusicSheet.id.in_(sheets)))).all()}
    if posts:
        out |= {f"p{i}": (snap or {}).get("title") or "" for i, snap in (await db.execute(
            select(Sub.id, Sub.snapshot).where(Sub.id.in_(posts)))).all()}
    return out


def _paris_midnight(now: datetime) -> datetime:
    local = now.replace(tzinfo=timezone.utc).astimezone(PARIS)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).replace(tzinfo=None)


def _paris_day(at: datetime) -> date:
    return at.replace(tzinfo=timezone.utc).astimezone(PARIS).date()


def _paris(column):
    return func.timezone(PARIS.key, func.timezone("UTC", column))


def cohort(scope: Scope) -> Select:
    if scope == "beta":
        return select(MusicBetaSignup.user_id)
    return select(distinct(MusicAppDevice.user_id))


def _owners(users: Select) -> Select:
    """(téléphone, compte) : un téléphone appartient aux comptes qui y ont envoyé au moins un événement connecté."""
    return (select(GhEvent.install_id, GhEvent.user_id).where(GhEvent.user_id.in_(users))
            .distinct().subquery())


async def _event_users(db: AsyncSession, users: Select, names: tuple[str, ...], since: Optional[datetime]) -> dict[str, set[int]]:
    o = _owners(users)
    stmt = (select(GhEvent.name, o.c.user_id).join(o, o.c.install_id == GhEvent.install_id)
            .where(GhEvent.name.in_(names)).distinct())
    if since is not None:
        stmt = stmt.where(GhEvent.at >= since)
    out: dict[str, set[int]] = defaultdict(set)
    for name, uid in (await db.execute(stmt)).all():
        out[name].add(uid)
    return out


async def _active_days(db: AsyncSession, users: Select, since: datetime) -> dict[int, set[date]]:
    """Jours (heure de Paris) où chaque compte a ouvert l'app ou s'est entraîné."""
    days: dict[int, set[date]] = defaultdict(set)
    local = func.date(_paris(GhEvent.at))
    for uid, d in (await db.execute(select(GhEvent.user_id, local).where(GhEvent.user_id.in_(users), GhEvent.at >= since)
                                    .distinct())).all():
        days[uid].add(d)
    for uid, d in (await db.execute(select(GhPracticeDay.user_id, GhPracticeDay.day)
                                    .where(GhPracticeDay.user_id.in_(users), GhPracticeDay.day >= _paris_day(since),
                                           GhPracticeDay.seconds > 0))).all():
        days[uid].add(d)
    return days


async def _habits(db: AsyncSession, users: Select, active: dict[int, set[date]], now: datetime) -> dict:
    """Comptes actifs en moyenne par plage de SLOT_HOURS heures et par jour de la semaine (lundi d'abord), du premier
    événement du groupe à hier : la journée en cours, incomplète, fausserait la moyenne."""
    at = _paris(GhEvent.at)
    seen = (select(GhEvent.user_id, func.date(at).label("day"),
                   func.floor(extract("hour", at) / SLOT_HOURS).label("slot"))
            .where(GhEvent.user_id.in_(users)).distinct().subquery())
    today = _paris_day(now)
    rows = (await db.execute(select(seen.c.day, seen.c.slot, func.count())
                             .where(seen.c.day < today).group_by(seen.c.day, seen.c.slot))).all()
    if not rows:
        return {"days": 0, "slot_hours": SLOT_HOURS, "slots": [], "weekdays": []}
    first = min(d for d, _, _ in rows)
    window = [first + timedelta(days=i) for i in range((today - first).days)]
    slots = [0] * (24 // SLOT_HOURS)
    for _, slot, n in rows:
        slots[int(slot)] += n
    per_day = Counter(d for ds in active.values() for d in ds)
    weekdays: list[list[int]] = [[] for _ in range(7)]
    for d in window:
        weekdays[d.weekday()].append(per_day[d])
    return {"days": len(window), "slot_hours": SLOT_HOURS, "slots": [round(n / len(window), 1) for n in slots],
            "weekdays": [round(sum(ns) / len(ns), 1) if ns else None for ns in weekdays]}


async def _countries(db: AsyncSession, users: Select) -> list[dict]:
    """Comptes par pays, d'après leur appareil actif le plus récemment."""
    latest = (select(MusicAppDevice.user_id, MusicAppDevice.country)
              .where(MusicAppDevice.user_id.in_(users), MusicAppDevice.country.is_not(None))
              .distinct(MusicAppDevice.user_id)
              .order_by(MusicAppDevice.user_id, MusicAppDevice.last_used_at.desc()).subquery())
    rows = (await db.execute(select(latest.c.country, func.count()).group_by(latest.c.country)
                             .order_by(func.count().desc(), latest.c.country))).all()
    return [{"code": c, "users": n} for c, n in rows]


async def _last_seen(db: AsyncSession, users: Select) -> dict[int, tuple[datetime, Optional[str]]]:
    rows = (await db.execute(select(MusicAppDevice.user_id, MusicAppDevice.platform, MusicAppDevice.last_used_at)
                             .where(MusicAppDevice.user_id.in_(users), MusicAppDevice.last_used_at.is_not(None)))).all()
    out: dict[int, tuple[datetime, Optional[str]]] = {}
    for uid, platform, at in rows:
        if uid not in out or out[uid][0] < at:
            out[uid] = (at, platform)
    return out


async def _names(db: AsyncSession, ids: list[int]) -> dict[int, dict]:
    if not ids:
        return {}
    rows = (await db.execute(select(User.id, User.name, User.email, GhProfile.handle)
                             .outerjoin(GhProfile, GhProfile.user_id == User.id).where(User.id.in_(ids)))).all()
    return {i: {"name": n or (e or "").split("@")[0], "handle": h} for i, n, e, h in rows}


def _stage(uid: int, reached: dict[str, set[int]]) -> str:
    return next((s for s in reversed(STEPS) if uid in reached[s]), "joined")


async def overview(db: AsyncSession, scope: Scope, days: int) -> dict:
    now = utcnow()
    since = now - timedelta(days=days)
    users = cohort(scope)
    ids = set((await db.execute(users)).scalars())
    seen = await _last_seen(db, users)
    active = await _active_days(db, users, now - timedelta(days=90))
    period = {_paris_day(since + timedelta(days=i)) for i in range(days + 1)}
    by_day: dict[date, int] = defaultdict(int)
    for ds in active.values():
        for d in ds & period:
            by_day[d] += 1

    ever = await _event_users(db, users, ("onboarding_done", "play_start", "game_start"), None)
    played = set((await db.execute(select(GhSongProgress.user_id).where(GhSongProgress.user_id.in_(users)))).scalars())
    gamed = set((await db.execute(select(GhGameScore.user_id).where(GhGameScore.user_id.in_(users)))).scalars())
    # Un téléphone déconnecté garde sa ligne : la plus ancienne date la première connexion du compte.
    first_login = dict((await db.execute(
        select(MusicAppDevice.user_id, func.min(MusicAppDevice.created_at))
        .where(MusicAppDevice.user_id.in_(users)).group_by(MusicAppDevice.user_id))).all())
    first_logins = Counter(_paris_day(at) for at in first_login.values())
    signups = Counter(_paris_day(at) for at in (await db.execute(select(MusicBetaSignup.created_at))).scalars())
    reached = {"joined": ids, "opened": set(first_login), "onboarding": ever["onboarding_done"],
               "played": ever["play_start"] | played, "game": ever["game_start"] | gamed,
               "returned": {u for u, ds in active.items() if len(ds) > 1}}

    used = await _event_users(db, users, ("play_start", "game_start", "share", "challenge_sent", "referral_sent",
                                          "offer_view", "purchase"), since)
    used["feed"] = set((await db.execute(select(GhFeedEvent.user_id).where(
        GhFeedEvent.user_id.in_(users), GhFeedEvent.at >= since))).scalars())
    used["favorite"] = set((await db.execute(select(GhFavorite.user_id).where(
        GhFavorite.user_id.in_(users), GhFavorite.created_at >= since))).scalars())
    used["post"] = set((await db.execute(select(Sub.user_id).where(Sub.user_id.in_(users), Sub.created_at >= since))).scalars())

    practice = await db.scalar(select(func.coalesce(func.sum(GhPracticeDay.seconds), 0)).where(
        GhPracticeDay.user_id.in_(users), GhPracticeDay.day >= _paris_day(since))) or 0
    o = _owners(users)
    games = await db.scalar(select(func.count()).select_from(GhEvent).join(o, o.c.install_id == GhEvent.install_id)
                            .where(GhEvent.name == "game_end", GhEvent.at >= since)) or 0
    songs = (await db.execute(
        select(MusicSheet.id, MusicSheet.piece_title, func.count(GhSongProgress.user_id), func.sum(GhSongProgress.seconds))
        .join(MusicSheet, MusicSheet.id == GhSongProgress.sheet_id)
        .where(GhSongProgress.user_id.in_(users), GhSongProgress.last_at >= since)
        .group_by(MusicSheet.id, MusicSheet.piece_title)
        .order_by(func.count(GhSongProgress.user_id).desc(), func.sum(GhSongProgress.seconds).desc()).limit(5))).all()

    screens = (await db.execute(
        select(GhEvent.detail, func.count(distinct(o.c.user_id)), func.count())
        .join(o, o.c.install_id == GhEvent.install_id)
        .where(GhEvent.name == "screen", GhEvent.at >= since).group_by(GhEvent.detail)
        .order_by(func.count(distinct(o.c.user_id)).desc(), func.count().desc()).limit(12))).all()

    today = _paris_midnight(now)
    idle_ids = sorted((u for u in ids if u not in seen or now - seen[u][0] >= IDLE),
                      key=lambda u: seen[u][0] if u in seen else datetime.min, reverse=True)[:30]
    names = await _names(db, idle_ids)
    return {
        "scope": scope, "days": days, "size": len(ids),
        "online": sum(1 for at, _ in seen.values() if now - at < ONLINE),
        "active_today": sum(1 for at, _ in seen.values() if at >= today),
        "active": sum(1 for ds in active.values() if ds & period),
        "practice_seconds": int(practice), "games": int(games),
        "by_day": [{"day": d.isoformat(), "users": by_day.get(d, 0), "signups": signups[d],
                    "first_logins": first_logins[d]} for d in sorted(period)],
        "habits": await _habits(db, users, active, now), "countries": await _countries(db, users),
        "funnel": [{"step": s, "users": len(reached[s])} for s in STEPS],
        "features": sorted(({"name": f, "users": len(used[f])} for f in FEATURES), key=lambda x: -x["users"]),
        "songs": [{"id": i, "title": t, "users": int(n), "seconds": int(s or 0)} for i, t, n, s in songs],
        "screens": [{"name": d or "", "users": int(u), "views": int(v)} for d, u, v in screens],
        "idle": [{"id": u, **names.get(u, {"name": "", "handle": None}), "stage": _stage(u, reached),
                  "last_seen_at": iso(seen[u][0]) if u in seen else None, "platform": seen[u][1] if u in seen else None}
                 for u in idle_ids],
    }


async def member(db: AsyncSession, user_id: int) -> dict:
    now = utcnow()
    installs = list((await db.execute(select(GhEvent.install_id).where(GhEvent.user_id == user_id).distinct())).scalars())
    mine = GhEvent.install_id.in_(installs)
    events = list((await db.execute(select(GhEvent).where(mine, GhEvent.name.in_(TIMELINE_EVENTS))
                                    .order_by(GhEvent.at.desc()).limit(300))).scalars())
    titles = await song_titles(db, {e.song for e in events if e.song})
    eday = func.date_trunc("day", GhEvent.at)
    screens: dict[datetime, dict] = {}
    for d, at, screen, n in (await db.execute(
            select(eday, func.max(GhEvent.at), GhEvent.detail, func.count())
            .where(mine, GhEvent.name == "screen", GhEvent.at >= now - timedelta(days=30))
            .group_by(eday, GhEvent.detail))).all():
        day_screens = screens.setdefault(d, {"at": at, "kind": "screens", "screens": []})
        day_screens["at"] = max(day_screens["at"], at)
        day_screens["screens"].append({"name": screen or "", "count": int(n)})
    stats = {n: (first, count) for n, first, count in (await db.execute(
        select(GhEvent.name, func.min(GhEvent.at), func.count()).where(mine).group_by(GhEvent.name))).all()}
    names = set(stats)
    first_open = stats.get("app_open", (None, 0))[0]
    games = stats.get("game_end", (None, 0))[1]
    beta = await db.scalar(select(MusicBetaSignup).where(MusicBetaSignup.user_id == user_id))

    month = _paris_midnight(now) - timedelta(days=29)
    local = func.date(_paris(GhEvent.at))
    seconds = dict((await db.execute(select(GhPracticeDay.day, GhPracticeDay.seconds).where(
        GhPracticeDay.user_id == user_id, GhPracticeDay.day >= _paris_day(month)))).all())
    active = set((await db.execute(select(local).where(mine, GhEvent.at >= month).distinct())).scalars())
    active |= {d for d, n in seconds.items() if n > 0}
    calendar = [_paris_day(month) + timedelta(days=i) for i in range(30)]

    progress = (await db.execute(
        select(GhSongProgress, MusicSheet.piece_title).join(MusicSheet, MusicSheet.id == GhSongProgress.sheet_id)
        .where(GhSongProgress.user_id == user_id).order_by(GhSongProgress.seconds.desc()))).all()
    scores = (await db.execute(
        select(GhGameScore, MusicSheet.piece_title).outerjoin(MusicSheet, MusicSheet.id == GhGameScore.sheet_id)
        .where(GhGameScore.user_id == user_id).order_by(GhGameScore.updated_at.desc()))).all()
    by_sheet: dict[int, list[dict]] = defaultdict(list)
    for s, _ in scores:
        if s.sheet_id is not None:
            by_sheet[s.sheet_id].append({"level": s.level, "score": s.score, "stars": s.stars})
    favorites = (await db.execute(
        select(GhFavorite, MusicSheet.piece_title)
        .outerjoin(MusicSheet, (GhFavorite.kind == "sheet") & (MusicSheet.id == GhFavorite.target_id))
        .where(GhFavorite.user_id == user_id).order_by(GhFavorite.created_at.desc()).limit(50))).all()
    posts = list((await db.execute(select(Sub).where(Sub.user_id == user_id).order_by(Sub.created_at.desc()).limit(20))).scalars())
    comments = await db.scalar(select(func.count(GhComment.id)).where(GhComment.user_id == user_id)) or 0
    day = func.date_trunc("day", GhFeedEvent.at)
    feed = (await db.execute(
        select(func.max(GhFeedEvent.at), func.count().filter(GhFeedEvent.action == "view"),
               func.count().filter(GhFeedEvent.action == "like"))
        .where(GhFeedEvent.user_id == user_id).group_by(day).order_by(day.desc()).limit(30))).all()

    timeline = [{"at": e.at, "kind": e.name, "platform": e.platform, "version": e.app_version, "song": e.song,
                 "title": titles.get(e.song or ""), "detail": e.detail, "value": e.value} for e in events]
    if "play_end" not in names:
        timeline += [{"at": p.last_at, "kind": "practice", "title": t, "seconds": p.seconds} for p, t in progress[:50]]
    for d in screens.values():
        d["screens"].sort(key=lambda x: -x["count"])
        timeline.append(d)
    timeline += [{"at": s.updated_at, "kind": "score", "title": t, "level": s.level, "score": s.score, "stars": s.stars}
                 for s, t in scores[:50]]
    timeline += [{"at": f.created_at, "kind": "favorite", "title": t} for f, t in favorites]
    timeline += [{"at": p.created_at, "kind": "post", "title": (p.snapshot or {}).get("title") or ""} for p in posts]
    timeline += [{"at": at, "kind": "feed", "views": int(v), "likes": int(lk)} for at, v, lk in feed]
    timeline.sort(key=lambda x: x["at"], reverse=True)

    last = await db.scalar(select(GhEvent).where(mine).order_by(GhEvent.at.desc()).limit(1))
    return {
        "beta": {"platform": beta.platform, "status": beta.status, "created_at": iso(beta.created_at)} if beta else None,
        "first_open_at": iso(first_open),
        "app": {"platform": last.platform, "version": last.app_version} if last else None,
        "totals": {"active_days": len(active), "practice_seconds": int(sum(p.seconds for p, _ in progress)),
                   "games": int(games),
                   "songs": len(progress), "favorites": len(favorites), "posts": len(posts), "comments": int(comments)},
        "calendar": [{"day": d.isoformat(), "seconds": int(seconds.get(d, 0)), "active": d in active} for d in calendar],
        "steps": {"opened": "app_open" in names, "onboarding": "onboarding_done" in names,
                  "played": bool(progress) or "play_start" in names, "game": bool(scores) or "game_start" in names,
                  "offers": "offer_view" in names, "shared": bool(names & {"share", "challenge_sent", "referral_sent"})},
        "songs": [{"id": p.sheet_id, "title": t, "seconds": p.seconds, "best_tempo": p.best_tempo,
                   "mastered": p.mastered_at is not None, "scores": by_sheet.get(p.sheet_id, [])} for p, t in progress[:10]],
        "timeline": [{**x, "at": iso(x["at"])} for x in timeline[:60]],
    }
