"""Bibliothèque de l'app : les partitions Ghost Hands et les publications de la communauté dans une seule liste,
filtrée et triée par l'API."""
from datetime import datetime
from typing import Literal, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.ghosthands.catalog import service as catalog
from src.ghosthands.favorites.models import GhFavorite
from src.ghosthands.feed.service import sheet_traits
from src.ghosthands.social.posts import service as posts
from src.models.music import MusicCompositionSubmission as Sub, MusicSheet
from src.models.user import User

Source = Literal["all", "official", "community"]
Sort = Literal["new", "top", "easy", "hard"]
Tempo = Literal["slow", "medium", "fast"]
TEMPOS: dict[str, tuple[int, int]] = {"slow": (0, 89), "medium": (90, 130), "fast": (131, 999)}
MAX_OFFSET = 1000


def _key(sort: str, when: Optional[datetime], level: Optional[int], count: int) -> tuple:
    date = when.timestamp() if when else 0
    if sort == "top":
        return (-count, -date)
    if sort in ("easy", "hard"):
        lv = level or 3
        return (lv if sort == "easy" else -lv, -date)
    return (-date,)


def _saved(user_id: int, kind: str):
    return select(GhFavorite.target_id).where(GhFavorite.user_id == user_id, GhFavorite.kind == kind)


async def _sheets(db: AsyncSession, sort: str, instrument: Optional[str], levels: tuple[int, ...],
                  bpm: Optional[tuple[int, int]], q: str, saved: Optional[int]) -> list[tuple[tuple, tuple[str, dict]]]:
    stmt = select(MusicSheet).where(MusicSheet.has_notes.is_(True), MusicSheet.published.is_(True))
    if instrument:
        stmt = stmt.where(MusicSheet.instrument == instrument[:40])
    if saved:
        stmt = stmt.where(MusicSheet.id.in_(_saved(saved, "sheet")))
    if q.strip():
        pattern = posts.like(q.strip())
        stmt = stmt.where(MusicSheet.piece_title.ilike(pattern, escape="\\") | MusicSheet.composer.ilike(pattern, escape="\\"))
    sheets = list((await db.execute(stmt)).scalars().all())
    await catalog.fill_levels(db, sheets)
    tempo = {i: t.bpm for i, t in (await sheet_traits(db, sheets)).items()}
    return [(_key(sort, s.released_at or s.published_at or s.created_at, s.level, s.instagram_likes or 0),
             ("sheet", catalog.summary(s, tempo[s.id])))
            for s in sheets
            if (not levels or s.level in levels) and (not bpm or (tempo[s.id] is not None and bpm[0] <= tempo[s.id] <= bpm[1]))]


async def listing(db: AsyncSession, viewer: Optional[User], source: Source, sort: Sort, instrument: Optional[str],
                  levels: tuple[int, ...], tempo: Optional[Tempo], q: str, saved: bool, offset: int, limit: int) -> dict:
    """`saved` : seulement les favoris de `viewer` (rien sans compte)."""
    if saved and viewer is None:
        return {"items": [], "next_offset": None}
    mine = viewer.id if saved and viewer else None
    offset = min(max(0, offset), MAX_OFFSET)
    end = offset + limit
    bpm = TEMPOS[tempo] if tempo else None
    rows = await _sheets(db, sort, instrument, levels, bpm, q, mine) if source != "community" else []
    if source != "official":
        stmt = await posts.query(db, viewer, sort, instrument=instrument, levels=levels, bpm=bpm, q=q)
        if mine:
            stmt = stmt.where(Sub.id.in_(_saved(mine, "post")))
        found = (await db.execute(stmt.limit(end + 1))).all()
        rows += [(_key(sort, s.created_at, s.level, int(n)), ("post", (s, n))) for s, n in found]
    rows.sort(key=lambda r: r[0])
    page = [item for _, item in rows[offset:end]]
    shared = iter(await posts.outs(db, [row for kind, row in page if kind == "post"], viewer))
    items = [{"kind": kind, **(row if kind == "sheet" else next(shared))} for kind, row in page]
    return {"items": items, "next_offset": end if len(rows) > end and end < MAX_OFFSET else None}
