"""Publications de la communauté : liste filtrée (morceau d'origine, auteur, instrument), fiche, likes. Une
publication d'un compte bloqué ou masqué par la modération n'apparaît pas."""
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.ghosthands.catalog.difficulty import composition_level
from src.ghosthands.images.service import url_of as image_url
from src.ghosthands.social.common import blocked_ids
from src.ghosthands.social.models import GhComment, GhDailyPick, GhPostPiece, GhProfile
from src.ghosthands.social.posts.access import playable_ids
from src.ghosthands.social.profiles import service as profiles
from src.models.music import SUBMISSION_DECLINED, MusicCompositionSubmission as Sub, MusicCompositionVote as Vote, MusicSheet
from src.models.user import User
from src.services import music_compositions as mc

SORTS = ("top", "new", "easy", "hard")
PREVIEW_SECONDS = 25.0


def preview_cells(snap: dict) -> list:
    """Début d'un morceau qu'on ne peut pas encore jouer, pour l'écouter comme l'aperçu du catalogue."""
    steps = PREVIEW_SECONDS * snap["bpm"] * snap["steps_per_beat"] / 60
    return [n for n in snap["notes"] if n[0] < steps]


def votes_subquery():
    return select(Vote.submission_id, func.count(Vote.id).label("n")).group_by(Vote.submission_id).subquery()


def visible(stmt, viewer_blocks: set[int]):
    stmt = (stmt.outerjoin(GhProfile, GhProfile.user_id == Sub.user_id)
            .where(Sub.status != SUBMISSION_DECLINED, GhProfile.hidden_at.is_(None)))
    return stmt.where(Sub.user_id.notin_(viewer_blocks)) if viewer_blocks else stmt


async def _voted(db: AsyncSession, user: Optional[User], ids: list[int]) -> set[int]:
    if user is None or not ids:
        return set()
    return set((await db.execute(select(Vote.submission_id).where(Vote.user_id == user.id,
                                                                    Vote.submission_id.in_(ids)))).scalars())


async def _pieces(db: AsyncSession, ids: list[int]) -> dict[int, dict]:
    if not ids:
        return {}
    rows = (await db.execute(select(GhPostPiece.submission_id, GhPostPiece.piece_slug, func.min(MusicSheet.piece_title))
                             .join(MusicSheet, MusicSheet.piece_slug == GhPostPiece.piece_slug, isouter=True)
                             .where(GhPostPiece.submission_id.in_(ids))
                             .group_by(GhPostPiece.submission_id, GhPostPiece.piece_slug))).all()
    return {sid: {"slug": slug, "title": title or slug} for sid, slug, title in rows}


async def _comment_counts(db: AsyncSession, ids: list[int]) -> dict[int, int]:
    if not ids:
        return {}
    return dict((await db.execute(select(GhComment.submission_id, func.count(GhComment.id)).where(
        GhComment.submission_id.in_(ids), GhComment.hidden_at.is_(None)).group_by(GhComment.submission_id))).all())


async def _elections(db: AsyncSession, ids: list[int]) -> dict[int, dict]:
    if not ids:
        return {}
    rows = (await db.execute(select(GhDailyPick).where(GhDailyPick.submission_id.in_(ids)))).scalars()
    return {p.submission_id: {"day": p.day.isoformat(), "videos": p.videos or []} for p in rows}


async def outs(db: AsyncSession, rows: list[tuple[Sub, int]], viewer: Optional[User], with_notes: bool = False) -> list[dict]:
    ids = [s.id for s, _ in rows]
    mine = await _voted(db, viewer, ids)
    by = await profiles.authors(db, {s.user_id for s, _ in rows})
    pieces, comments, elected = await _pieces(db, ids), await _comment_counts(db, ids), await _elections(db, ids)
    playable = await playable_ids(db, viewer, (s for s, _ in rows))
    out = []
    for s, n in rows:
        item = mc.community_out(s, int(n), s.id in mine, with_notes=with_notes and s.id in playable)
        if with_notes and s.id not in playable:
            item["preview_notes"] = preview_cells(s.snapshot)
        item.update(image=image_url(s.snapshot.get("image")), background=image_url(s.snapshot.get("background")), level=s.level, author=by.get(s.user_id),
                    piece=pieces.get(s.id), comments=comments.get(s.id, 0), elected=elected.get(s.id), playable=s.id in playable,
                    mine=viewer is not None and s.user_id == viewer.id)
        out.append(item)
    return out


async def fill_levels(db: AsyncSession) -> None:
    """Niveau des publications qui n'en ont pas encore (publiées avant le calcul) : une fois, puis gardé."""
    rows = (await db.execute(select(Sub).where(Sub.level.is_(None)).limit(500))).scalars().all()
    for s in rows:
        s.level = composition_level(s.snapshot)
    if rows:
        await db.commit()


def like(text: str) -> str:
    return "%" + text[:80].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


async def query(db: AsyncSession, viewer: Optional[User], sort: str, piece: Optional[str] = None,
                author: Optional[str] = None, instrument: Optional[str] = None, levels: tuple[int, ...] = (),
                bpm: Optional[tuple[int, int]] = None, q: str = ""):
    """Publications visibles de `viewer`, filtrées et triées, chacune avec son nombre de likes."""
    await fill_levels(db)
    votes = votes_subquery()
    n = func.coalesce(votes.c.n, 0)
    stmt = visible(select(Sub, n).outerjoin(votes, votes.c.submission_id == Sub.id),
                   await blocked_ids(db, viewer.id if viewer else None))
    if piece:
        stmt = stmt.join(GhPostPiece, GhPostPiece.submission_id == Sub.id).where(GhPostPiece.piece_slug == piece[:160])
    if author:
        stmt = stmt.where(Sub.user_id == (await profiles.by_handle(db, author)).user_id)
    if instrument:
        stmt = stmt.where(Sub.snapshot["instrument"].as_string() == instrument[:40])
    if levels:
        stmt = stmt.where(Sub.level.in_(levels))
    if bpm:
        stmt = stmt.where(Sub.snapshot["bpm"].as_integer().between(*bpm))
    if q.strip():
        pattern = like(q.strip())
        stmt = stmt.where(Sub.snapshot["title"].as_string().ilike(pattern, escape="\\") | Sub.credit_name.ilike(pattern, escape="\\"))
    order = [Sub.created_at.desc(), Sub.id.desc()]
    if sort in ("easy", "hard"):
        order.insert(0, Sub.level.asc() if sort == "easy" else Sub.level.desc())
    elif sort != "new":
        order.insert(0, n.desc())
    return stmt.order_by(*order)


async def listing(db: AsyncSession, viewer: Optional[User], sort: str, offset: int, limit: int,
                  piece: Optional[str] = None, author: Optional[str] = None, instrument: Optional[str] = None,
                  level: Optional[int] = None) -> dict:
    offset, limit = max(0, offset), max(1, min(limit, 50))
    stmt = await query(db, viewer, sort, piece, author, instrument, (level,) if level else ())
    rows = (await db.execute(stmt.offset(offset).limit(limit + 1))).all()
    more = len(rows) > limit
    return {"items": await outs(db, rows[:limit], viewer), "next_offset": offset + limit if more else None}


async def find(db: AsyncSession, submission_id: int, viewer: Optional[User]) -> Sub:
    s = await db.get(Sub, submission_id)
    author = await db.get(GhProfile, s.user_id) if s is not None else None
    hidden = author is not None and author.hidden_at is not None
    if s is None or s.status == SUBMISSION_DECLINED or hidden or s.user_id in await blocked_ids(db, viewer and viewer.id):
        raise HTTPException(404, "not_found")
    return s


async def detail(db: AsyncSession, s: Sub, viewer: Optional[User]) -> dict:
    if s.level is None:
        s.level = composition_level(s.snapshot)
        await db.commit()
    n = (await db.execute(select(func.count(Vote.id)).where(Vote.submission_id == s.id))).scalar_one()
    return (await outs(db, [(s, n)], viewer, with_notes=True))[0]


async def set_piece(db: AsyncSession, s: Sub, slug: Optional[str]) -> None:
    current = await db.get(GhPostPiece, s.id)
    if slug is None:
        if current is not None:
            await db.delete(current)
        return
    known = (await db.execute(select(MusicSheet.id).where(MusicSheet.piece_slug == slug).limit(1))).scalar_one_or_none()
    if known is None:
        raise HTTPException(422, "unknown_piece")
    if current is None:
        db.add(GhPostPiece(submission_id=s.id, piece_slug=slug))
    else:
        current.piece_slug = slug

