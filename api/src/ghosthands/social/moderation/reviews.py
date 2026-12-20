"""File de vérification : chaque publication est en ligne dès son partage, puis vérifiée par un admin sous 24 h ;
`reviewed_at` dit à son auteur qu'elle est acceptée.
Une publication revient dans la file quand sa partition (`snapshot.version`) ou son image (`snapshot.image`) change
depuis la dernière vérification, avec ce qui a été vu la dernière fois pour comparer."""
from datetime import timedelta
from typing import Literal, Optional

from pydantic import BaseModel
from sqlalchemy import Integer, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.social.common import iso
from src.ghosthands.social.models import GhComment, GhPostCheck, GhProfile
from src.models.music import SUBMISSION_DECLINED, MusicCompositionSubmission as Sub, MusicCompositionVote as Vote

DELAY = timedelta(hours=24)
PAGE = 20

Motive = Literal["spam", "sexual", "hate", "copyright", "other"]


class ReviewIn(BaseModel):
    action: Literal["ok", "hide_post", "hide_image"]
    motive: Motive = "other"


def _version():
    return Sub.snapshot["version"].as_string().cast(Integer)


def _image():
    return Sub.snapshot["image"].as_string()


def _background_changed():
    return func.coalesce(GhPostCheck.snapshot["background"].as_string(), "") != \
        func.coalesce(Sub.snapshot["background"].as_string(), "")


def _waiting():
    return and_(Sub.status != SUBMISSION_DECLINED,
                or_(GhPostCheck.submission_id.is_(None), GhPostCheck.version != _version(),
                    func.coalesce(GhPostCheck.image, "") != func.coalesce(_image(), ""), _background_changed()))


def _grid(snap: dict) -> dict:
    return {k: snap.get(k) for k in ("title", "instrument", "bpm", "beats_per_bar", "steps_per_beat", "bars", "notes",
                                     "version", "image", "background")}


def waiting_query():
    return select(func.count()).select_from(
        select(Sub.id).outerjoin(GhPostCheck, GhPostCheck.submission_id == Sub.id).where(_waiting()).subquery())


async def queue(db: AsyncSession, offset: int) -> dict:
    base = select(Sub, GhPostCheck).outerjoin(GhPostCheck, GhPostCheck.submission_id == Sub.id).where(_waiting())
    rows = (await db.execute(base.order_by(Sub.updated_at.asc(), Sub.id.asc()).offset(max(0, offset))
                             .limit(PAGE + 1))).all()
    total = int(await db.scalar(waiting_query()) or 0)
    ids = [s.id for s, _ in rows[:PAGE]]
    users = {s.user_id for s, _ in rows[:PAGE]}
    handles = dict((await db.execute(select(GhProfile.user_id, GhProfile.handle)
                                     .where(GhProfile.user_id.in_(users)))).all()) if users else {}
    votes = dict((await db.execute(select(Vote.submission_id, func.count(Vote.id)).where(Vote.submission_id.in_(ids))
                                   .group_by(Vote.submission_id))).all()) if ids else {}
    comments = dict((await db.execute(select(GhComment.submission_id, func.count(GhComment.id))
                                      .where(GhComment.submission_id.in_(ids))
                                      .group_by(GhComment.submission_id))).all()) if ids else {}
    now = utcnow()
    items = []
    for s, c in rows[:PAGE]:
        since = s.updated_at or s.created_at
        items.append({
            "id": s.id, "user_id": s.user_id, "author": handles.get(s.user_id), "credit_name": s.credit_name,
            "status": s.status, "current": _grid(s.snapshot), "previous": _grid(c.snapshot) if c else None,
            "changed": None if c is None else {
                "notes": c.version != s.snapshot.get("version"), "image": (c.image or None) != (s.snapshot.get("image") or None),
                "background": (c.snapshot.get("background") or None) != (s.snapshot.get("background") or None)},
            "checked_at": iso(c.checked_at) if c else None, "since": iso(since),
            "late": since is not None and now - since > DELAY,
            "votes": int(votes.get(s.id, 0)), "comments": int(comments.get(s.id, 0))})
    return {"items": items, "total": total, "next_offset": offset + PAGE if len(rows) > PAGE else None}


async def mark_checked(db: AsyncSession, s: Sub, admin_id: Optional[int]) -> None:
    c = await db.get(GhPostCheck, s.id)
    if c is None:
        c = GhPostCheck(submission_id=s.id)
        db.add(c)
    c.version, c.image, c.snapshot = s.snapshot.get("version") or 0, s.snapshot.get("image"), dict(s.snapshot)
    c.checked_by, c.checked_at = admin_id, utcnow()
    s.reviewed_at = c.checked_at
