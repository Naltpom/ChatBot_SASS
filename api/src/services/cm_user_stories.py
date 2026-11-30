"""Carnet des user stories de Chapote CM (/admin/user-stories, superadmin) : les fonctionnalités qu'on imagine mais
qu'on ne fait pas tout de suite, pour ne pas les perdre.

Une story = un titre, le récit (« En tant que…, je veux…, afin de… »), des détails en Markdown (contexte, solution
envisagée, limites), un domaine libre (tiktok, planning…), un état et une priorité. Rien n'est visible des
utilisateurs : c'est un outil interne.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm_admin import CmUserStory
from src.services.cm_changelog import iso

STATUSES = ("idea", "planned", "in_progress", "waiting", "done", "dropped")   # waiting : en attente d'un tiers (Meta…)
PRIORITIES = ("high", "medium", "low")
MAX_TITLE = 200
MAX_STORY = 2000
MAX_DETAILS = 20000
MAX_AREA = 40


class StoryError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def out(s: CmUserStory) -> dict:
    return {"id": s.id, "title": s.title, "story": s.story, "details": s.details, "area": s.area,
            "status": s.status, "priority": s.priority, "created_at": iso(s.created_at), "updated_at": iso(s.updated_at)}


async def all_stories(db: AsyncSession, q: Optional[str] = None) -> list[CmUserStory]:
    """Les plus prioritaires d'abord, puis les plus récemment modifiées."""
    rank = case({"high": 0, "medium": 1, "low": 2}, value=CmUserStory.priority, else_=1)
    stmt = select(CmUserStory)
    if q and q.strip():
        needle = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(*(func.lower(func.coalesce(c, "")).like(needle) for c in
                                (CmUserStory.title, CmUserStory.story, CmUserStory.details, CmUserStory.area))))
    return list((await db.execute(stmt.order_by(rank, CmUserStory.updated_at.desc(), CmUserStory.id.desc()))).scalars().all())


async def counts(db: AsyncSession) -> dict[str, int]:
    rows = (await db.execute(select(CmUserStory.status, func.count()).group_by(CmUserStory.status))).all()
    return {status: 0 for status in STATUSES} | {k: int(v) for k, v in rows}


def _text(value, limit: int, required: bool, what: str) -> Optional[str]:
    text = (value or "").replace("\r\n", "\n").strip()
    if required and not text:
        raise StoryError(f"{what} obligatoire.")
    if len(text) > limit:
        raise StoryError(f"{what} trop long.")
    return text or None


def apply(s: CmUserStory, fields: dict) -> None:
    """Champs donnés seulement (création : titre et récit obligatoires)."""
    if "title" in fields or s.title is None:
        s.title = _text(fields.get("title"), MAX_TITLE, True, "Titre")
    if "story" in fields or s.story is None:
        s.story = _text(fields.get("story"), MAX_STORY, True, "Récit")
    if "details" in fields:
        s.details = _text(fields.get("details"), MAX_DETAILS, False, "Détail")
    if "area" in fields:
        area = _text(fields.get("area"), MAX_AREA, False, "Domaine")
        s.area = area.lower() if area else None
    if "status" in fields and fields["status"] is not None:
        if fields["status"] not in STATUSES:
            raise StoryError("État inconnu.")
        s.status = fields["status"]
    if "priority" in fields and fields["priority"] is not None:
        if fields["priority"] not in PRIORITIES:
            raise StoryError("Priorité inconnue.")
        s.priority = fields["priority"]
    s.updated_at = utcnow()
