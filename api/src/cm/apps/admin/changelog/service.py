from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.cm.apps.admin.changelog import article, media
from src.cm.apps.admin.changelog.errors import ChangelogError
from src.cm.apps.admin.changelog.schemas import MAX_BODY, MAX_LEAD, MAX_TITLE
from src.core.time import utcnow
from src.models.cm_admin import CmChangelogEntry, CmChangelogSeen
from src.models.user import User

PLATFORMS = ("all", "web", "app")
LIMIT = 100
# La fenêtre de rappel ne propose que ce qui est publié après sa mise en service : les annonces plus anciennes gardent
# seulement leur pastille.
REMIND_SINCE = datetime(2026, 12, 23)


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


async def unseen(db: AsyncSession, user: User, platform: Optional[str], now: Optional[datetime] = None,
                 after: Optional[datetime] = None) -> int:
    """Nombre de nouveautés pas encore vues, parmi celles publiées depuis `after` s'il est donné."""
    now = now or utcnow()
    since = max((d for d in (await seen_at(db, user), after) if d), default=None)
    stmt = select(func.count()).select_from(CmChangelogEntry).where(*_visible(platform, now))
    if since is not None:
        stmt = stmt.where(CmChangelogEntry.published_at > since)
    return int(await db.scalar(stmt) or 0)


async def mark_seen(db: AsyncSession, user: User, now: Optional[datetime] = None) -> None:
    """Page ouverte : plus rien de « nouveau ». Pas de commit."""
    now = now or utcnow()
    await db.execute(pg_insert(CmChangelogSeen).values(user_id=user.id, seen_at=now)
                     .on_conflict_do_update(index_elements=["user_id"], set_={"seen_at": now}))


async def _files(db: AsyncSession, entries: list[CmChangelogEntry]) -> dict[int, dict]:
    return await media.files(db, {i for e in entries for i in article.media_ids(e.cover, e.blocks)})


def _public(e: CmChangelogEntry, en: bool, files: dict[int, dict], since: Optional[datetime]) -> dict:
    return {"id": e.id, "title": (en and e.title_en) or e.title, "body": (en and e.body_en) or e.body,
            "lead": (en and e.lead_en) or e.lead, "accent": e.accent,
            "cover": article.public_media(e.cover, en, files),
            "blocks": article.public_blocks(e.blocks, en, files) if e.blocks else None, "platform": e.platform,
            "date": iso(e.published_at), "new": bool(since is not None and e.published_at > since)}


async def public_out(db: AsyncSession, entries: list[CmChangelogEntry], lang: Optional[str],
                     since: Optional[datetime] = None) -> list[dict]:
    files = await _files(db, entries)
    return [_public(e, lang == "en", files, since) for e in entries]


async def unseen_out(db: AsyncSession, user: User, platform: Optional[str], lang: Optional[str]) -> dict:
    """Nombre de nouveautés pas encore vues ; pour la fenêtre de rappel, combien elle en annonce et la plus récente."""
    n = await unseen(db, user, platform)
    remind = await unseen(db, user, platform, after=REMIND_SINCE) if n else 0
    if not remind:
        return {"unseen": n, "remind": 0, "latest": None}
    item = (await public_out(db, await visible(db, platform, limit=1), lang))[0]
    return {"unseen": n, "remind": remind, "latest": {k: item[k] for k in ("id", "title", "lead", "accent", "cover")}}


async def admin_out(db: AsyncSession, entries: list[CmChangelogEntry], now: Optional[datetime] = None) -> list[dict]:
    now = now or utcnow()
    files = await _files(db, entries)
    return [_admin(e, files, now) for e in entries]


def _admin(e: CmChangelogEntry, files: dict[int, dict], now: datetime) -> dict:
    state = "draft" if not e.published else "scheduled" if e.published_at > now else "published"
    ids = article.media_ids(e.cover, e.blocks)
    return {"id": e.id, "title": e.title, "title_en": e.title_en, "body": e.body, "body_en": e.body_en,
            "lead": e.lead, "lead_en": e.lead_en, "accent": e.accent, "cover": e.cover, "blocks": e.blocks,
            "files": [files[i] for i in sorted(ids) if i in files],
            "platform": e.platform, "published": bool(e.published), "date": iso(e.published_at), "state": state,
            "created_at": iso(e.created_at), "updated_at": iso(e.updated_at)}


async def admin_list(db: AsyncSession, q: Optional[str] = None) -> list[CmChangelogEntry]:
    stmt = select(CmChangelogEntry)
    if q and q.strip():
        needle = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(CmChangelogEntry.title).like(needle), func.lower(CmChangelogEntry.body).like(needle)))
    return list((await db.execute(stmt.order_by(CmChangelogEntry.published_at.desc(), CmChangelogEntry.id.desc()))).scalars().all())


def _text(value, limit: Optional[int], required: bool, what: str) -> Optional[str]:
    text = (value or "").replace("\r\n", "\n").strip()
    if required and not text:
        raise ChangelogError(f"{what} obligatoire.")
    if limit is not None and len(text) > limit:
        raise ChangelogError(f"{what} trop long.")
    return text or None


async def _apply_content(db: AsyncSession, e: CmChangelogEntry, fields: dict) -> None:
    """Texte simple ou article. Sur un article, un `body` reçu seul est ignoré : une app sans rendu des blocs renvoie
    leur version texte."""
    if "cover" in fields:
        e.cover = fields["cover"] if article.media_ids(fields["cover"], None) else None
    if "blocks" in fields:
        e.blocks = fields["blocks"] or None
    if ("cover" in fields or "blocks" in fields) and (ids := article.media_ids(e.cover, e.blocks)):
        if ids - (await media.files(db, ids)).keys():
            raise ChangelogError(media.NOT_FOUND)
    if e.blocks:
        e.body = _text(article.plain_body(e.blocks, False), None, True, "Texte")
        e.body_en = article.plain_body(e.blocks, True) if article.translated(e.blocks) else None
        return
    if "body" in fields or e.body is None:
        e.body = _text(fields.get("body"), MAX_BODY, True, "Texte")
    if "body_en" in fields:
        e.body_en = _text(fields["body_en"], MAX_BODY, False, "Texte")


async def apply(db: AsyncSession, e: CmChangelogEntry, fields: dict) -> None:
    """Champs donnés seulement (création : titre et contenu obligatoires). Un brouillon publié avec une date passée
    (sa date de création, le plus souvent) prend la date de publication : sinon il ne serait « nouveau » pour
    personne ayant ouvert la page entre-temps, et se rangerait sous des nouveautés plus récentes."""
    was_published = bool(e.published)
    if "title" in fields or e.title is None:
        e.title = _text(fields.get("title"), MAX_TITLE, True, "Titre")
    if "title_en" in fields:
        e.title_en = _text(fields["title_en"], MAX_TITLE, False, "Titre")
    for name in ("lead", "lead_en"):
        if name in fields:
            setattr(e, name, _text(fields[name], MAX_LEAD, False, "Chapeau"))
    if "accent" in fields:
        e.accent = fields["accent"]
    await _apply_content(db, e, fields)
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
