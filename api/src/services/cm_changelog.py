"""« Quoi de neuf » de Chapote CM : les nouveautés écrites par l'admin de la plateforme (/admin/nouveautes),
lues par tout le monde (/quoi-de-neuf sur le site, whats-new dans l'app).

Une nouveauté vise le site, l'app ou les deux (`platform`) ; elle est visible si elle est publiée et que sa date
est passée (une date future = programmée). Pastille « nouveau » : nombre de nouveautés visibles plus récentes que
la dernière ouverture de la page par la personne ; jamais ouverte : depuis son inscription (un nouveau compte ne
voit pas tout l'historique comme « nouveau »).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm_admin import CmChangelogEntry, CmChangelogSeen
from src.models.user import User

PLATFORMS = ("all", "web", "app")
LIMIT = 100
MAX_TITLE = 160
MAX_BODY = 4000


class ChangelogError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() + "Z" if dt else None


def client_platform(value: Optional[str]) -> Optional[str]:
    """« web » ou « app » (ce que lit le client) ; autre chose : toutes les nouveautés."""
    return value if value in ("web", "app") else None


def _visible(platform: Optional[str], now: datetime):
    cond = [CmChangelogEntry.published.is_(True), CmChangelogEntry.published_at <= now]
    if platform:
        cond.append(CmChangelogEntry.platform.in_(("all", platform)))
    return cond


async def visible(db: AsyncSession, platform: Optional[str], limit: int = LIMIT,
                  now: Optional[datetime] = None) -> list[CmChangelogEntry]:
    now = now or utcnow()
    return list((await db.execute(select(CmChangelogEntry).where(*_visible(platform, now))
                                  .order_by(CmChangelogEntry.published_at.desc(), CmChangelogEntry.id.desc())
                                  .limit(limit))).scalars().all())


async def seen_at(db: AsyncSession, user: User) -> Optional[datetime]:
    row = await db.get(CmChangelogSeen, user.id)
    return row.seen_at if row else user.created_at


async def unseen(db: AsyncSession, user: User, platform: Optional[str], now: Optional[datetime] = None) -> int:
    now = now or utcnow()
    since = await seen_at(db, user)
    stmt = select(func.count()).select_from(CmChangelogEntry).where(*_visible(platform, now))
    if since is not None:
        stmt = stmt.where(CmChangelogEntry.published_at > since)
    return int(await db.scalar(stmt) or 0)


async def mark_seen(db: AsyncSession, user: User, now: Optional[datetime] = None) -> None:
    """Page ouverte : plus rien de « nouveau ». Pas de commit."""
    now = now or utcnow()
    await db.execute(pg_insert(CmChangelogSeen).values(user_id=user.id, seen_at=now)
                     .on_conflict_do_update(index_elements=["user_id"], set_={"seen_at": now}))


def public_out(e: CmChangelogEntry, lang: Optional[str], since: Optional[datetime] = None) -> dict:
    en = lang == "en"
    return {"id": e.id, "title": e.title_en if en and e.title_en else e.title,
            "body": e.body_en if en and e.body_en else e.body, "platform": e.platform,
            "date": iso(e.published_at), "new": bool(since is not None and e.published_at > since)}


def admin_out(e: CmChangelogEntry, now: Optional[datetime] = None) -> dict:
    now = now or utcnow()
    state = "draft" if not e.published else "scheduled" if e.published_at > now else "published"
    return {"id": e.id, "title": e.title, "title_en": e.title_en, "body": e.body, "body_en": e.body_en,
            "platform": e.platform, "published": bool(e.published), "date": iso(e.published_at), "state": state,
            "created_at": iso(e.created_at), "updated_at": iso(e.updated_at)}


async def admin_list(db: AsyncSession, q: Optional[str] = None) -> list[CmChangelogEntry]:
    stmt = select(CmChangelogEntry)
    if q and q.strip():
        needle = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(CmChangelogEntry.title).like(needle), func.lower(CmChangelogEntry.body).like(needle)))
    return list((await db.execute(stmt.order_by(CmChangelogEntry.published_at.desc(), CmChangelogEntry.id.desc()))).scalars().all())


def _text(value, limit: int, required: bool, what: str) -> Optional[str]:
    text = (value or "").replace("\r\n", "\n").strip()
    if required and not text:
        raise ChangelogError(f"{what} obligatoire.")
    if len(text) > limit:
        raise ChangelogError(f"{what} trop long.")
    return text or None


def apply(e: CmChangelogEntry, fields: dict) -> None:
    """Champs donnés seulement (création : titre et texte obligatoires). Un brouillon publié avec une date passée
    (sa date de création, le plus souvent) prend la date de publication : sinon il ne serait « nouveau » pour
    personne ayant ouvert la page entre-temps, et se rangerait sous des nouveautés plus récentes."""
    was_published = bool(e.published)
    if "title" in fields or e.title is None:
        e.title = _text(fields.get("title"), MAX_TITLE, True, "Titre")
    if "body" in fields or e.body is None:
        e.body = _text(fields.get("body"), MAX_BODY, True, "Texte")
    if "title_en" in fields:
        e.title_en = _text(fields["title_en"], MAX_TITLE, False, "Titre")
    if "body_en" in fields:
        e.body_en = _text(fields["body_en"], MAX_BODY, False, "Texte")
    if fields.get("platform") is not None:
        if fields["platform"] not in PLATFORMS:
            raise ChangelogError("Plateforme inconnue.")
        e.platform = fields["platform"]
    if fields.get("published") is not None:
        e.published = bool(fields["published"])
    if fields.get("date"):
        try:
            when = datetime.fromisoformat(str(fields["date"]).replace("Z", "+00:00"))
        except ValueError:
            raise ChangelogError("Date invalide.")
        e.published_at = when if when.tzinfo is None else when.astimezone(timezone.utc).replace(tzinfo=None)
    now = utcnow()
    if e.published and not was_published and (e.published_at is None or e.published_at < now):
        e.published_at = now
    e.updated_at = now
