"""Feed de l'app : cartes candidates (catalogue et communauté), enrichies de leurs traits et compteurs, filtrées,
classées par `rank`, et les trois onglets « Pour toi », « Amis », « Top du jour »."""
import random
import re
from datetime import datetime, timedelta
from typing import Iterable, Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from src.core.time import utcnow
from src.ghosthands.backdrops import service as backdrops
from src.ghosthands.catalog import access, service as catalog
from src.ghosthands.core.auth import creators
from src.ghosthands.feed import rank
from src.ghosthands.feed.models import GhFeedEvent, GhSheetLike, GhSheetTraits
from src.ghosthands.images.service import url_of as image_url
from src.ghosthands.social.common import blocked_ids, iso
from src.ghosthands.social.models import GhComment, GhPostPiece
from src.ghosthands.social.posts.service import fill_levels as fill_post_levels, visible
from src.ghosthands.social.friends.service import friend_ids
from src.ghosthands.social.profiles import service as profiles
from src.models.music import MusicCompositionSubmission as Sub, MusicCompositionVote as Vote, MusicSheet
from src.models.user import User
from src.services import music_service as ms

Tab = Literal["foryou", "friends", "top"]
PARIS = ZoneInfo("Europe/Paris")
MAX_POSTS = 400
MAX_EVENTS = 2000
STATS_DAYS = 30
TASTE_DAYS = 60
MAX_SKIP = 300
MAX_SEED_INSTRUMENTS = 8
MAX_LIKERS = 50


class EventIn(BaseModel):
    item: str = Field(..., pattern=r"^[sp]\d{1,9}$")
    action: Literal[rank.ACTIONS]  # type: ignore[valid-type]
    ms: int = Field(0, ge=0, le=3_600_000)


class EventsIn(BaseModel):
    install_id: str = Field(..., min_length=8, max_length=40)
    events: list[EventIn] = Field(..., max_length=100)


def key_of(kind: str, item_id: int) -> str:
    return f"{kind}{item_id}"


def parse_key(key: str) -> tuple[str, int]:
    if len(key) < 2 or key[0] not in "sp" or not key[1:].isdigit():
        raise HTTPException(422, "bad_item")
    return key[0], int(key[1:])


def parse_skip(raw: Optional[str]) -> set[str]:
    return {k for k in (raw or "").split(",")[:MAX_SKIP] if len(k) > 1 and k[0] in "sp" and k[1:].isdigit()}


def parse_instruments(raw: Optional[str]) -> list[str]:
    """Instruments choisis à l'accueil, séparés par des virgules."""
    return list(dict.fromkeys(i for i in (raw or "").split(",") if re.fullmatch(r"[a-z]{2,40}", i)))[:MAX_SEED_INSTRUMENTS]


def _sheet_traits(sheet_id: int) -> tuple[Optional[int], Optional[float]]:
    data = ms.load_notes(sheet_id)
    if not data:
        return None, None
    duration = float(data.get("duration") or 0)
    bpm = data.get("bpm")
    return (int(bpm) if isinstance(bpm, (int, float)) and bpm > 0 else None,
            round(len(data.get("notes") or []) / duration, 2) if duration > 0 else None)


async def sheet_traits(db: AsyncSession, sheets: list[MusicSheet]) -> dict[int, GhSheetTraits]:
    """Lus une fois dans le fichier des notes, relus quand la partition a changé depuis."""
    ids = [s.id for s in sheets]
    have = {t.sheet_id: t for t in (await db.execute(select(GhSheetTraits).where(GhSheetTraits.sheet_id.in_(ids)))).scalars()} \
        if ids else {}
    changed = False
    for s in sheets:
        t = have.get(s.id)
        if t is not None and (s.updated_at is None or t.computed_at >= s.updated_at):
            continue
        bpm, density = await run_in_threadpool(_sheet_traits, s.id)
        if t is None:
            t = GhSheetTraits(sheet_id=s.id)
            db.add(t)
            have[s.id] = t
        t.bpm, t.density, t.computed_at = bpm, density, utcnow()
        changed = True
    if changed:
        await db.commit()
    return have


def post_rhythm(snap: dict) -> tuple[Optional[int], Optional[float]]:
    seconds = snap["bars"] * snap["beats_per_bar"] * 60.0 / snap["bpm"] if snap.get("bpm") else 0
    return snap.get("bpm"), round(len(snap.get("notes") or []) / seconds, 2) if seconds > 0 else None


async def _sheets(db: AsyncSession) -> list[MusicSheet]:
    return list((await db.execute(select(MusicSheet).where(access.listed()))).scalars())


async def _posts(db: AsyncSession, viewer: Optional[User], blocks: set[int], authors: Optional[set[int]] = None) -> list[Sub]:
    await fill_post_levels(db)
    stmt = visible(select(Sub), blocks)
    if viewer is not None:
        stmt = stmt.where(Sub.user_id != viewer.id)
    if authors is not None:
        stmt = stmt.where(Sub.user_id.in_(authors or {-1}))
    return list((await db.execute(stmt.order_by(Sub.id.desc()).limit(MAX_POSTS))).scalars())


async def like_counts(db: AsyncSession, sheet_ids: list[int], post_ids: list[int], since: Optional[datetime] = None,
                  users: Optional[set[int]] = None) -> dict[str, int]:
    out: dict[str, int] = {}
    if sheet_ids:
        q = select(GhSheetLike.sheet_id, func.count()).where(GhSheetLike.sheet_id.in_(sheet_ids))
        q = q.where(GhSheetLike.created_at >= since) if since else q
        q = q.where(GhSheetLike.user_id.in_(users or {-1})) if users is not None else q
        out.update({key_of("s", i): n for i, n in (await db.execute(q.group_by(GhSheetLike.sheet_id))).all()})
    if post_ids:
        q = select(Vote.submission_id, func.count()).where(Vote.submission_id.in_(post_ids))
        q = q.where(Vote.created_at >= since) if since else q
        q = q.where(Vote.user_id.in_(users or {-1})) if users is not None else q
        out.update({key_of("p", i): n for i, n in (await db.execute(q.group_by(Vote.submission_id))).all()})
    return out


async def _comment_counts(db: AsyncSession, sheet_ids: list[int], post_ids: list[int]) -> dict[str, int]:
    out: dict[str, int] = {}
    shown = GhComment.hidden_at.is_(None)
    if sheet_ids:
        rows = await db.execute(select(GhComment.sheet_id, func.count()).where(GhComment.sheet_id.in_(sheet_ids), shown)
                                .group_by(GhComment.sheet_id))
        out.update({key_of("s", i): n for i, n in rows.all()})
    if post_ids:
        rows = await db.execute(select(GhComment.submission_id, func.count())
                                .where(GhComment.submission_id.in_(post_ids), shown).group_by(GhComment.submission_id))
        out.update({key_of("p", i): n for i, n in rows.all()})
    return out


async def liked_keys(db: AsyncSession, viewer: Optional[User], sheet_ids: list[int], post_ids: list[int]) -> set[str]:
    if viewer is None:
        return set()
    out = set()
    if sheet_ids:
        out |= {key_of("s", i) for i in (await db.execute(select(GhSheetLike.sheet_id).where(
            GhSheetLike.user_id == viewer.id, GhSheetLike.sheet_id.in_(sheet_ids)))).scalars()}
    if post_ids:
        out |= {key_of("p", i) for i in (await db.execute(select(Vote.submission_id).where(
            Vote.user_id == viewer.id, Vote.submission_id.in_(post_ids)))).scalars()}
    return out


async def _view_stats(db: AsyncSession, keys: list[str], now: datetime) -> dict[str, tuple[int, int]]:
    if not keys:
        return {}
    rows = await db.execute(select(GhFeedEvent.item, func.count().filter(GhFeedEvent.action == "view"),
                                   func.count().filter(GhFeedEvent.action == "done"))
                            .where(GhFeedEvent.item.in_(keys), GhFeedEvent.at >= now - timedelta(days=STATS_DAYS))
                            .group_by(GhFeedEvent.item))
    return {k: (int(v), int(d)) for k, v, d in rows.all()}


async def _events(db: AsyncSession, viewer: Optional[User], install_id: Optional[str], now: datetime) -> list[rank.Event]:
    who = [GhFeedEvent.user_id == viewer.id] if viewer else []
    if install_id:
        who.append(GhFeedEvent.install_id == install_id[:40])
    if not who:
        return []
    rows = await db.execute(select(GhFeedEvent.item, GhFeedEvent.action, GhFeedEvent.ms, GhFeedEvent.at)
                            .where(or_(*who), GhFeedEvent.at >= now - timedelta(days=TASTE_DAYS))
                            .order_by(GhFeedEvent.id.desc()).limit(MAX_EVENTS))
    return [rank.Event(*r) for r in rows.all()]


def _paris_midnight(now: datetime) -> datetime:
    local = now.replace(tzinfo=ZoneInfo("UTC")).astimezone(PARIS).replace(hour=0, minute=0, second=0, microsecond=0)
    return local.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


class Pool:
    """Les cartes d'une requête et ce qu'il faut pour les montrer."""

    def __init__(self, sheets: list[MusicSheet], posts: list[Sub]):
        self.sheets = {s.id: s for s in sheets}
        self.posts = {p.id: p for p in posts}
        self.cards: dict[str, rank.Card] = {}

    @property
    def sheet_ids(self) -> list[int]:
        return list(self.sheets)

    @property
    def post_ids(self) -> list[int]:
        return list(self.posts)


async def build(db: AsyncSession, viewer: Optional[User], friends: set[int], sheets: list[MusicSheet],
                posts: list[Sub], now: datetime) -> Pool:
    pool = Pool(sheets, posts)
    await catalog.fill_levels(db, sheets)
    traits = await sheet_traits(db, sheets)
    pieces = dict((await db.execute(select(GhPostPiece.submission_id, GhPostPiece.piece_slug).where(
        GhPostPiece.submission_id.in_(pool.post_ids)))).all()) if posts else {}
    style_of_piece = {s.piece_slug: traits[s.id].style for s in sheets if s.id in traits and traits[s.id].style}
    likes = await like_counts(db, pool.sheet_ids, pool.post_ids)
    friend_likes = await like_counts(db, pool.sheet_ids, pool.post_ids, users=friends) if friends else {}
    for s in sheets:
        t = traits.get(s.id)
        pool.cards[key_of("s", s.id)] = rank.Card(
            key=key_of("s", s.id), instrument=s.instrument, level=s.level, bpm=t and t.bpm, density=t and t.density,
            composer=s.composer, piece=s.piece_slug, style=t and t.style, author_id=None,
            created_at=s.released_at)
    boosted = await creators(db, {p.user_id for p in posts})
    for p in posts:
        bpm, density = post_rhythm(p.snapshot)
        piece = pieces.get(p.id)
        pool.cards[key_of("p", p.id)] = rank.Card(
            key=key_of("p", p.id), instrument=p.snapshot["instrument"], level=p.level, bpm=bpm, density=density,
            composer=None, piece=piece, style=style_of_piece.get(piece), author_id=p.user_id, created_at=p.created_at,
            friend_author=p.user_id in friends, creator=p.user_id in boosted)
    stats = await _view_stats(db, list(pool.cards), now)
    for k, c in pool.cards.items():
        c.likes, c.friend_likes = likes.get(k, 0), friend_likes.get(k, 0)
        c.views, c.completes = stats.get(k, (0, 0))
        c.traits = rank.traits_of(c)
    return pool


async def outs(db: AsyncSession, viewer: Optional[User], pool: Pool, keys: Iterable[str],
               today: Optional[dict[str, int]] = None) -> list[dict]:
    keys = list(keys)
    sheet_ids = [int(k[1:]) for k in keys if k[0] == "s"]
    post_ids = [int(k[1:]) for k in keys if k[0] == "p"]
    by = await profiles.authors(db, {pool.posts[i].user_id for i in post_ids})
    comments = await _comment_counts(db, sheet_ids, post_ids)
    liked = await liked_keys(db, viewer, sheet_ids, post_ids)
    out = []
    for k in keys:
        c = pool.cards[k]
        item = {"key": k, "likes": c.likes, "liked": k in liked, "comments": comments.get(k, 0), "level": c.level,
                "instrument": c.instrument, "bpm": c.bpm, "style": c.style}
        if today is not None:
            item["likes_today"] = today.get(k, 0)
        if k[0] == "s":
            s = pool.sheets[int(k[1:])]
            item.update(kind="sheet", id=s.id, title=s.piece_title, composer=s.composer, author=profiles.OFFICIAL,
                        image=ms.app_cover_url(s), background=backdrops.url_of("sheet", s.id), audio=catalog.audio_url(s, False),
                        instrument_label=s.instrument_label, piece=s.piece_slug, created_at=iso(s.released_at),
                        backdrop="ride", decor=s.ride_decor)
        else:
            p = pool.posts[int(k[1:])]
            if p.user_id not in by:
                continue
            item.update(kind="post", id=p.id, title=p.snapshot.get("title"), composer=None, author=by[p.user_id],
                        image=image_url(p.snapshot.get("image")), background=image_url(p.snapshot.get("background")) or backdrops.url_of("post", p.id),
                        audio=None, instrument_label=None, piece=c.piece, created_at=iso(p.created_at))
            item["backdrop"], item["decor"] = backdrops.feed_look(p.snapshot)
            if item["backdrop"] == "basic":
                item["background"] = backdrops.url_of("post", p.id)
        out.append(item)
    return out


async def for_you(db: AsyncSession, viewer: Optional[User], install_id: Optional[str], skip: set[str],
                  seed_instruments: list[str], seed_level: Optional[int]) -> dict:
    now = utcnow()
    uid = viewer.id if viewer else None
    blocks, friends = await blocked_ids(db, uid), await friend_ids(db, uid)
    pool = await build(db, viewer, friends, await _sheets(db), await _posts(db, viewer, blocks), now)
    events = await _events(db, viewer, install_id, now)
    nope = {e.item for e in events if e.action == "nope" and now - e.at <= timedelta(days=rank.NOPE_DAYS)}
    seen = {e.item for e in events if e.action == "view" and now - e.at <= timedelta(days=rank.SEEN_DAYS)}
    loved = {e.item for e in events if rank.WEIGHTS.get(e.action, 0) >= rank.WEIGHTS["like"]}
    traits = {k: c.traits for k, c in pool.cards.items()}
    seed = [f"i:{i}" for i in seed_instruments] + ([f"l:{seed_level}"] if seed_level else [])
    prefs = rank.taste(events, traits, now, seed)
    cards = [c for k, c in pool.cards.items() if k not in skip and k not in nope]
    rank.score_all(cards, prefs, now, seen, loved)
    rng = random.Random(f"{uid or install_id}:{now.date()}:{len(skip)}")
    picked = rank.select(cards, prefs, len(events), rng)
    return {"items": await outs(db, viewer, pool, [c.key for c in picked]), "more": len(cards) > len(picked)}


async def friends_tab(db: AsyncSession, viewer: Optional[User], skip: set[str]) -> dict:
    if viewer is None:
        return {"items": [], "more": False}
    now = utcnow()
    friends = await friend_ids(db, viewer.id)
    posts = await _posts(db, viewer, await blocked_ids(db, viewer.id), authors=friends)
    pool = await build(db, viewer, friends, [], posts, now)
    keys = [k for k in (key_of("p", p.id) for p in posts) if k not in skip]
    return {"items": await outs(db, viewer, pool, keys[:rank.PAGE]), "more": len(keys) > rank.PAGE}


async def top_tab(db: AsyncSession, viewer: Optional[User], skip: set[str]) -> dict:
    """Les plus likés depuis minuit (heure de Paris), puis les plus likés de tous les temps à égalité."""
    now = utcnow()
    uid = viewer.id if viewer else None
    pool = await build(db, viewer, await friend_ids(db, uid), await _sheets(db),
                       await _posts(db, viewer, await blocked_ids(db, uid)), now)
    today = await like_counts(db, pool.sheet_ids, pool.post_ids, since=_paris_midnight(now))
    keys = sorted((k for k in pool.cards if today.get(k) and k not in skip),
                  key=lambda k: (-today[k], -pool.cards[k].likes, k))
    return {"items": await outs(db, viewer, pool, keys[:rank.PAGE], today), "more": len(keys) > rank.PAGE}


async def record(db: AsyncSession, body: EventsIn, user_id: Optional[int]) -> None:
    now = utcnow()
    db.add_all(GhFeedEvent(user_id=user_id, install_id=body.install_id, item=e.item, action=e.action, ms=e.ms, at=now)
               for e in body.events)
    await db.commit()


async def sheet_or_404(db: AsyncSession, sheet_id: int) -> MusicSheet:
    s = await db.get(MusicSheet, sheet_id)
    if s is None or not access.is_listed(s):
        raise HTTPException(404, "not_found")
    return s


async def likers(db: AsyncSession, viewer: Optional[User], kind: str, item_id: int) -> dict:
    """Qui a liké, amis d'abord puis les plus récents ; les comptes bloqués et sans @pseudo n'apparaissent pas."""
    if kind == "s":
        q = select(GhSheetLike.user_id, GhSheetLike.created_at).where(GhSheetLike.sheet_id == item_id)
    else:
        q = select(Vote.user_id, Vote.created_at).where(Vote.submission_id == item_id)
    rows = (await db.execute(q.order_by(q.selected_columns[1].desc()).limit(500))).all()
    hidden = await blocked_ids(db, viewer and viewer.id)
    friends = await friend_ids(db, viewer and viewer.id)
    ids = [u for u, _ in rows if u not in hidden]
    ids.sort(key=lambda u: u not in friends)
    names = await profiles.authors(db, set(ids))
    items = [{**names[u], "friend": u in friends} for u in ids if u in names]
    return {"items": items[:MAX_LIKERS], "total": len(items)}


async def set_style(db: AsyncSession, sheet: MusicSheet, style: Optional[str], commit: bool = True) -> None:
    t = await db.get(GhSheetTraits, sheet.id)
    if t is None:
        t = GhSheetTraits(sheet_id=sheet.id, computed_at=datetime(1970, 1, 1))
        db.add(t)
    t.style = style
    if commit:
        await db.commit()
