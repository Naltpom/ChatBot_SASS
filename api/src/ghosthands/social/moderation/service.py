"""Signalements (publication, commentaire, message, profil) et blocages. Masquer un contenu signalé le retire pour
tout le monde ; l'admin ne lit un message privé que s'il a été signalé."""
from typing import Literal, Optional

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.social.common import iso
from src.ghosthands.social.models import GhComment, GhMessage, GhProfile, GhReport
from src.ghosthands.social.profiles import service as profiles
from src.models.music import SUBMISSION_DECLINED, MusicCompositionSubmission as Sub

Kind = Literal["post", "comment", "message", "profile"]
STATUSES = ("open", "hidden", "dismissed")


class ReportIn(BaseModel):
    """Un profil se signale par son `handle`, les autres contenus par leur `target_id`."""
    kind: Kind
    target_id: Optional[int] = None
    handle: Optional[str] = Field(None, max_length=25)
    reason: str = Field("", max_length=300)


class ResolveIn(BaseModel):
    action: Literal["hide", "dismiss"]


async def target(db: AsyncSession, kind: str, target_id: int):
    model = {"post": Sub, "comment": GhComment, "message": GhMessage, "profile": GhProfile}[kind]
    return await db.get(model, target_id)


def author_of(kind: str, t) -> int:
    return {"post": lambda: t.user_id, "comment": lambda: t.user_id, "message": lambda: t.sender_id,
            "profile": lambda: t.user_id}[kind]()


def preview(kind: str, t) -> dict:
    if t is None:
        return {"gone": True}
    if kind == "post":
        return {"title": t.snapshot.get("title"), "credit_name": t.credit_name, "status": t.status}
    if kind == "profile":
        return {"handle": t.handle, "display_name": t.display_name, "bio": t.bio}
    return {"body": t.body}


def hide(kind: str, t) -> None:
    if kind == "post":
        t.status = SUBMISSION_DECLINED
    else:
        t.hidden_at = utcnow()


async def report(db: AsyncSession, reporter_id: int, body: ReportIn) -> None:
    if body.kind == "profile" and body.handle:
        body.target_id = (await profiles.by_handle(db, body.handle)).user_id
    t = await target(db, body.kind, body.target_id) if body.target_id is not None else None
    if t is None:
        raise HTTPException(404, "not_found")
    if author_of(body.kind, t) == reporter_id:
        raise HTTPException(409, "own_content")
    exists = (await db.execute(select(GhReport.id).where(GhReport.reporter_id == reporter_id, GhReport.kind == body.kind,
                                                         GhReport.target_id == body.target_id))).scalar_one_or_none()
    if exists is None:
        db.add(GhReport(reporter_id=reporter_id, kind=body.kind, target_id=body.target_id, reason=body.reason.strip()))


async def admin_out(db: AsyncSession, r: GhReport) -> dict:
    t = await target(db, r.kind, r.target_id)
    reporter = await db.get(GhProfile, r.reporter_id)
    author = await db.get(GhProfile, author_of(r.kind, t)) if t is not None else None
    return {"id": r.id, "kind": r.kind, "target_id": r.target_id, "reason": r.reason, "status": r.status,
            "created_at": iso(r.created_at), "resolved_at": iso(r.resolved_at), "target": preview(r.kind, t),
            "reporter": reporter.handle if reporter else None, "author": author.handle if author else None}


async def resolve(db: AsyncSession, r: GhReport, action: str) -> None:
    """Masquer règle aussi les autres signalements ouverts du même contenu."""
    now = utcnow()
    if action == "hide":
        t = await target(db, r.kind, r.target_id)
        if t is not None:
            hide(r.kind, t)
        same = (await db.execute(select(GhReport).where(GhReport.kind == r.kind, GhReport.target_id == r.target_id,
                                                        GhReport.status == "open"))).scalars().all()
        for other in same:
            other.status, other.resolved_at = "hidden", now
    r.status, r.resolved_at = ("hidden" if action == "hide" else "dismissed"), now


def status_filter(status: Optional[str]) -> str:
    return status if status in STATUSES else "open"
