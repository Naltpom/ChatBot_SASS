"""Carnet des user stories de Chapote CM (/admin/user-stories, superadmin) : les fonctionnalités qu'on imagine, puis
qu'on fait avancer comme des tickets (idée → prévue → en cours → faite, ou abandonnée).

Une story = un titre, le récit (« En tant que…, je veux…, afin de… »), des détails en Markdown (contexte, solution
envisagée, limites), un domaine libre (tiktok, planning…), un état et une priorité. Rien n'est visible des
utilisateurs : c'est un outil interne.

Tickets (02/12/2026) : chaque story a des commentaires Markdown, des fichiers joints (images, SVG, PDF, source
Mermaid) et un historique. Deux chemins écrivent : l'administration (session superadmin, `Actor` « human ») et la
routine Claude (jeton de service d'un utilisateur superadmin, `Actor` « service », client CM_SERVICE_CLIENT, sinon
« claude-cloud »). TOUT changement passe par les fonctions de ce module, qui posent l'événement
(`CmUserStoryEvent`) dans la même transaction : création, état, priorité, champ modifié (un événement par champ),
commentaire, média ajouté ou retiré, suppression.

Suppression d'une story : ses commentaires et médias partent avec elle (CASCADE, fichiers effacés après le commit
par `remove_files`) ; ses événements restent, `story_id` vidé (SET NULL) et `story_ref` gardé, plus un dernier
événement « deleted » dont `old_value` est le titre. GET history?story_id=<n> les retrouve par `story_ref`.

Fichiers : `<CM_MEDIA_DIR>/user_stories/<story>/<hex>.<ext>` (volume privé, jamais servi par nginx ni sous
UPLOAD_DIR), 10 Mo au plus, type vérifié par l'extension ET le contenu ; leur propre réserve (CM_STORY_MEDIA_MAX_MB,
1 Go par défaut, somme des tailles en base) et la marge de disque libre des vidéos, comme la zone `parcours/`
(ils ne comptent pas dans CM_MEDIA_MAX_GB des vidéos programmées). Fichier effacé si le commit de l'envoi échoue
(`commit_media`). Servis seulement aux superadmins (session
ou jeton de service) par `media_response` : images, PDF et texte en ligne, SVG en pièce jointe sous une CSP
`sandbox` (jamais exécuté dans la page de cm), toujours `nosniff`.
"""
from __future__ import annotations

import re
import shutil
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import case, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm_admin import CmUserStory, CmUserStoryComment, CmUserStoryEvent, CmUserStoryMedia
from src.models.user import User
from src.services.cm_changelog import iso


STATUSES = ("idea", "planned", "in_progress", "done", "dropped")
PRIORITIES = ("high", "medium", "low")
DEFAULT_STATUS = "idea"
DEFAULT_PRIORITY = "medium"
MAX_TITLE = 200
MAX_STORY = 2000
MAX_DETAILS = 20000
MAX_AREA = 40
MAX_COMMENT = 10000
MAX_CAPTION = 500
MAX_EVENT_VALUE = 2000              # old_value / new_value des événements, tronqués au-delà
MAX_MEDIA_BYTES = 10 * 1024 * 1024
_MEDIA_LOCK = 0x75535F6D65646961                # pg_advisory_xact_lock : place des fichiers joints (« uS_media »)
MEDIA_SUBDIR = "user_stories"
EVENT_KINDS = ("created", "status", "edited", "priority", "comment", "media", "deleted")
EDITED_FIELDS = ("title", "story", "details", "area")
HISTORY_LIMIT = 500


NOT_FOUND = "User story introuvable."
COMMENT_NOT_FOUND = "Commentaire introuvable."
MEDIA_NOT_FOUND = "Fichier introuvable."
TOO_BIG = "Fichier trop lourd (10 Mo au plus)."
BAD_TYPE = "Type de fichier refusé : PNG, JPEG, WebP, GIF, SVG, PDF ou Mermaid (.mmd, .txt)."
BAD_CONTENT = "Le contenu du fichier ne correspond pas à son type."
EMPTY_FILE = "Fichier vide."
MEDIA_FULL = "L'espace réservé aux fichiers des user stories est plein : retirez des fichiers."
DISK_FULL = "Envoi impossible pour le moment (capacité temporairement atteinte). Réessayez plus tard."


class StoryError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Actor:
    """Auteur d'un changement : une personne (session) ou la routine (jeton de service)."""
    user_id: Optional[int]
    kind: str                          # human | service
    client: Optional[str] = None


def human(user: User) -> Actor:
    return Actor(user.id, "human", None)


def service(user: User) -> Actor:
    return Actor(user.id, "service", ((settings.CM_SERVICE_CLIENT or "").strip() or "claude-cloud")[:48])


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


def _snapshot(s: CmUserStory) -> dict:
    return {f: getattr(s, f) for f in (*EDITED_FIELDS, "status", "priority")}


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


# --------------------------------------------------------------------------
# Historique
# --------------------------------------------------------------------------

def _cut(value) -> Optional[str]:
    if value is None:
        return None
    text = str(value)
    return text if len(text) <= MAX_EVENT_VALUE else text[:MAX_EVENT_VALUE - 1] + "…"


def _event(db: AsyncSession, story_ref: int, actor: Actor, kind: str, *, story_id: Optional[int] = -1,
           field: Optional[str] = None, old=None, new=None) -> CmUserStoryEvent:
    e = CmUserStoryEvent(story_id=story_ref if story_id == -1 else story_id, story_ref=story_ref, kind=kind,
                         field=field, old_value=_cut(old), new_value=_cut(new), actor_user_id=actor.user_id,
                         actor_kind=actor.kind, actor_client=actor.client, created_at=utcnow())
    db.add(e)
    return e


def _diff_events(db: AsyncSession, s: CmUserStory, before: dict, actor: Actor) -> int:
    n = 0
    for f in EDITED_FIELDS:
        if before[f] != getattr(s, f):
            _event(db, s.id, actor, "edited", field=f, old=before[f], new=getattr(s, f))
            n += 1
    for f in ("status", "priority"):
        if before[f] != getattr(s, f):
            _event(db, s.id, actor, f, field=f, old=before[f], new=getattr(s, f))
            n += 1
    return n


async def get_story(db: AsyncSession, story_id: int) -> CmUserStory:
    s = await db.get(CmUserStory, story_id)
    if s is None:
        raise StoryError(NOT_FOUND, 404)
    return s


async def create_story(db: AsyncSession, fields: dict, actor: Actor) -> CmUserStory:
    """Nouvelle story (titre et récit obligatoires ; état « idée » et priorité « moyenne » par défaut)."""
    now = utcnow()
    s = CmUserStory(created_by=actor.user_id, created_at=now, updated_at=now, status=DEFAULT_STATUS,
                    priority=DEFAULT_PRIORITY)
    apply(s, fields)
    db.add(s)
    await db.flush()
    _event(db, s.id, actor, "created", new=s.title)
    # État et priorité de départ s'ils ne sont pas les défauts : tracés comme un changement depuis « rien »
    # (old_value vide), pour que le fil montre qu'un ticket est né « planned » ou « high ».
    for f, default in (("status", DEFAULT_STATUS), ("priority", DEFAULT_PRIORITY)):
        if getattr(s, f) != default:
            _event(db, s.id, actor, f, field=f, old=None, new=getattr(s, f))
    return s


async def update_story(db: AsyncSession, s: CmUserStory, fields: dict, actor: Actor) -> CmUserStory:
    """Champs donnés seulement ; un événement par champ qui change vraiment (rien si rien ne change)."""
    before = _snapshot(s)
    apply(s, fields)
    _diff_events(db, s, before, actor)
    return s


async def delete_story(db: AsyncSession, s: CmUserStory, actor: Actor) -> list[str]:
    """Supprime la story (commentaires et médias avec elle) ; garde un événement « deleted » (titre dans old_value).
    Rend les fichiers à effacer APRÈS le commit (`remove_files`)."""
    keys = list((await db.execute(select(CmUserStoryMedia.storage_key).where(
        CmUserStoryMedia.story_id == s.id))).scalars().all())
    _event(db, s.id, actor, "deleted", story_id=None, old=s.title)
    await db.delete(s)
    await db.flush()
    return keys


# --------------------------------------------------------------------------
# Commentaires
# --------------------------------------------------------------------------

async def add_comment(db: AsyncSession, s: CmUserStory, body: Optional[str], actor: Actor) -> CmUserStoryComment:
    text = _text(body, MAX_COMMENT, True, "Commentaire")
    now = utcnow()
    c = CmUserStoryComment(story_id=s.id, body=text, author_user_id=actor.user_id, author_kind=actor.kind,
                           author_client=actor.client, created_at=now)
    db.add(c)
    await db.flush()
    s.updated_at = now
    _event(db, s.id, actor, "comment", field="comment", new=text)
    return c


# --------------------------------------------------------------------------
# Fichiers joints
# --------------------------------------------------------------------------

# extension -> (type servi, nature)
MEDIA_TYPES = {
    "png": ("image/png", "image"),
    "jpg": ("image/jpeg", "image"),
    "jpeg": ("image/jpeg", "image"),
    "webp": ("image/webp", "image"),
    "gif": ("image/gif", "image"),
    "svg": ("image/svg+xml", "svg"),
    "pdf": ("application/pdf", "pdf"),
    "mmd": ("text/vnd.mermaid", "mermaid"),
    "txt": ("text/plain", "mermaid"),
}
_SVG_TAG = re.compile(r"<svg[\s>]", re.I)
_BAD_NAME = re.compile(r"[^\w.\- ()]+", re.U)


def media_root() -> Path:
    return Path(settings.CM_MEDIA_DIR) / MEDIA_SUBDIR


def _path(key: str) -> Optional[Path]:
    """Chemin d'un fichier rangé, jamais en dehors de CM_MEDIA_DIR/user_stories."""
    try:
        root = media_root().resolve()
        p = (Path(settings.CM_MEDIA_DIR) / key).resolve()
    except OSError:
        return None
    return p if root in p.parents else None


def _clean_name(name: Optional[str]) -> str:
    base = Path((name or "").replace("\\", "/")).name
    base = _BAD_NAME.sub("_", base).strip(" ._") or "fichier"
    if len(base) > 255:
        stem, dot, ext = base.rpartition(".")
        base = (stem[:250 - len(ext)] + "." + ext) if dot and len(ext) <= 8 else base[:255]
    return base


def _ext(name: str) -> str:
    return name.rpartition(".")[2].lower() if "." in name else ""


def _decode_text(data: bytes) -> Optional[str]:
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def sniff(ext: str, data: bytes) -> bool:
    """Le contenu correspond-il à l'extension ? (signatures des formats binaires, texte UTF-8 sinon)"""
    if ext == "png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in ("jpg", "jpeg"):
        return data.startswith(b"\xff\xd8\xff")
    if ext == "webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if ext == "gif":
        return data[:6] in (b"GIF87a", b"GIF89a")
    if ext == "pdf":
        return data.startswith(b"%PDF-")
    text = _decode_text(data)
    if text is None:
        return False
    if ext == "svg":
        return bool(_SVG_TAG.search(text[:8192]))
    return True                                        # mmd, txt : du texte UTF-8


async def read_upload(file: UploadFile) -> bytes:
    """Octets d'un envoi, refusé au-delà de 10 Mo sans tout lire."""
    data = await file.read(MAX_MEDIA_BYTES + 1)
    if len(data) > MAX_MEDIA_BYTES:
        raise StoryError(TOO_BIG, 413)
    return data


def pool_bytes() -> int:
    return max(0, int(settings.CM_STORY_MEDIA_MAX_MB)) * 1024 * 1024


async def used_bytes(db: AsyncSession) -> int:
    return int((await db.execute(select(func.coalesce(func.sum(CmUserStoryMedia.size), 0)))).scalar() or 0)


async def _check_space(db: AsyncSession, size: int) -> None:
    """Place des fichiers joints : leur propre réserve (CM_STORY_MEDIA_MAX_MB, comptée en base, sous un verrou tenu
    jusqu'au commit pour que deux envois ne la dépassent pas ensemble), séparée de celle des vidéos programmées
    (CM_MEDIA_MAX_GB, que ces fichiers ne peuvent donc pas remplir), et la même marge de disque libre que les vidéos
    (cm_service.DISK_MARGIN). 507 réserve pleine, 503 disque plein."""
    from src.services.cm_service import DISK_MARGIN
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _MEDIA_LOCK})
    if await used_bytes(db) + size > pool_bytes():
        raise StoryError(MEDIA_FULL, status.HTTP_507_INSUFFICIENT_STORAGE)
    folder = Path(settings.CM_MEDIA_DIR)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    if shutil.disk_usage(folder).free < size + DISK_MARGIN:
        raise StoryError(DISK_FULL, status.HTTP_503_SERVICE_UNAVAILABLE)


async def add_media(db: AsyncSession, s: CmUserStory, filename: Optional[str], data: bytes, actor: Actor, *,
                    caption: Optional[str] = None, comment_id: Optional[int] = None) -> CmUserStoryMedia:
    name = _clean_name(filename)
    ext = _ext(name)
    if ext not in MEDIA_TYPES:
        raise StoryError(BAD_TYPE, 415)
    if not data:
        raise StoryError(EMPTY_FILE)
    if len(data) > MAX_MEDIA_BYTES:
        raise StoryError(TOO_BIG, 413)
    if not sniff(ext, data):
        raise StoryError(BAD_CONTENT, 415)
    cap = (caption or "").replace("\r\n", "\n").strip() or None
    if cap and len(cap) > MAX_CAPTION:
        raise StoryError("Légende trop longue.")
    if comment_id is not None:
        c = await db.get(CmUserStoryComment, comment_id)
        if c is None or c.story_id != s.id:
            raise StoryError(COMMENT_NOT_FOUND, 404)
    await _check_space(db, len(data))
    key = f"{MEDIA_SUBDIR}/{s.id}/{uuid.uuid4().hex}.{ext}"
    path = Path(settings.CM_MEDIA_DIR) / key
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_bytes(data)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    now = utcnow()
    m = CmUserStoryMedia(story_id=s.id, comment_id=comment_id, filename=name, content_type=MEDIA_TYPES[ext][0],
                         size=len(data), storage_key=key, caption=cap, uploaded_by_user_id=actor.user_id,
                         uploaded_kind=actor.kind, uploaded_client=actor.client, created_at=now)
    db.add(m)
    try:
        await db.flush()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    s.updated_at = now
    _event(db, s.id, actor, "media", field="added", new=name)
    return m


async def commit_media(db: AsyncSession, m: CmUserStoryMedia) -> None:
    """Commit d'un envoi : si le commit échoue (connexion perdue, story supprimée entre-temps…), le fichier déjà
    écrit est effacé, sinon il resterait sans ligne en base (le ménage de cm ne descend pas dans les sous-dossiers)."""
    try:
        await db.commit()
    except BaseException:
        p = _path(m.storage_key)
        if p is not None:
            p.unlink(missing_ok=True)
        raise


async def get_media(db: AsyncSession, s: CmUserStory, media_id: int) -> CmUserStoryMedia:
    m = await db.get(CmUserStoryMedia, media_id)
    if m is None or m.story_id != s.id:
        raise StoryError(MEDIA_NOT_FOUND, 404)
    return m


async def delete_media(db: AsyncSession, s: CmUserStory, m: CmUserStoryMedia, actor: Actor) -> list[str]:
    """Retire le fichier joint ; rend la clé à effacer APRÈS le commit (`remove_files`)."""
    key = m.storage_key
    _event(db, s.id, actor, "media", field="removed", old=m.filename)
    s.updated_at = utcnow()
    await db.delete(m)
    await db.flush()
    return [key]


def remove_files(keys: list[str], story_id: Optional[int] = None) -> None:
    """Efface les fichiers (après le commit) ; avec `story_id`, aussi le dossier de la story."""
    for key in keys:
        p = _path(key)
        if p is not None:
            p.unlink(missing_ok=True)
    if story_id is not None:
        folder = media_root() / str(int(story_id))
        if folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)


def media_kind(m: CmUserStoryMedia) -> str:
    return MEDIA_TYPES.get(_ext(m.filename), (None, "file"))[1]


def media_response(m: CmUserStoryMedia) -> FileResponse:
    """Le fichier, servi sans risque : `nosniff`, SVG en pièce jointe sous CSP sandbox, texte en text/plain."""
    p = _path(m.storage_key)
    if p is None or not p.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, MEDIA_NOT_FOUND)
    kind = media_kind(m)
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=300"}
    media_type, disposition = m.content_type, "inline"
    if kind == "svg":
        disposition = "attachment"
        headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    elif kind == "mermaid":
        media_type = "text/plain; charset=utf-8"
        headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    elif kind == "image":
        headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return FileResponse(p, media_type=media_type, filename=m.filename, headers=headers,
                        content_disposition_type=disposition)


# --------------------------------------------------------------------------
# Lecture : historique, détail d'une story
# --------------------------------------------------------------------------

def actor_out(kind: Optional[str], client: Optional[str], user_id: Optional[int], name: Optional[str]) -> dict:
    if kind == "service":
        label = f"Claude (jeton de service · {client or 'claude-cloud'})"
    else:
        label = name or "Personne supprimée"
    return {"kind": kind, "client": client, "user_id": user_id, "name": name, "label": label}


async def _names(db: AsyncSession, ids: set) -> dict[int, str]:
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    rows = (await db.execute(select(User.id, User.name, User.email).where(User.id.in_(ids)))).all()
    return {i: (n or e) for i, n, e in rows}


def parse_since(value: Optional[str]) -> Optional[datetime]:
    """Date ISO 8601 (avec Z, un décalage ou sans fuseau = UTC) -> UTC naïf, comme en base."""
    if value is None or not value.strip():
        return None
    raw = value.strip().replace(" ", "+")              # « + » d'un décalage non encodé dans l'URL
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        raise StoryError("Date invalide.")
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _event_out(e: CmUserStoryEvent, names: dict, titles: dict) -> dict:
    return {"id": e.id, "story_id": e.story_id, "story_ref": e.story_ref, "story_title": titles.get(e.story_ref),
            "kind": e.kind, "field": e.field, "old_value": e.old_value, "new_value": e.new_value,
            "actor": actor_out(e.actor_kind, e.actor_client, e.actor_user_id, names.get(e.actor_user_id)),
            "created_at": iso(e.created_at)}


async def _events_out(db: AsyncSession, events: list[CmUserStoryEvent]) -> list[dict]:
    names = await _names(db, {e.actor_user_id for e in events})
    refs = {e.story_ref for e in events}
    titles: dict[int, str] = {}
    if refs:
        # Story supprimée : le titre de son événement « deleted » ; sinon le titre actuel.
        for ref, title in (await db.execute(select(CmUserStoryEvent.story_ref, CmUserStoryEvent.old_value).where(
                CmUserStoryEvent.story_ref.in_(refs), CmUserStoryEvent.kind == "deleted"))).all():
            titles[ref] = title
        for sid, title in (await db.execute(select(CmUserStory.id, CmUserStory.title).where(
                CmUserStory.id.in_(refs)))).all():
            titles[sid] = title
    return [_event_out(e, names, titles) for e in events]


async def history(db: AsyncSession, *, since: Optional[datetime] = None, story_id: Optional[int] = None,
                  after_id: Optional[int] = None, before_id: Optional[int] = None, limit: int = 100) -> list[dict]:
    """Fil des changements, rendu du plus récent au plus ancien. `story_id` : une story, même supprimée (par
    story_ref) ; `before_id` : page plus ancienne (les `limit` plus récents sous ce numéro).

    Suivi (`after_id` et/ou `since`) : les `limit` PREMIERS événements après le curseur (choisis du plus ancien au
    plus récent, puis rendus du plus récent au plus ancien), jamais les plus récents : une page pleine
    (`len == limit`) veut dire qu'il en reste ; redemander avec `after_id` = le plus grand `id` reçu jusqu'à une page
    incomplète. Sans cela, un client revenu après une pause sauterait les événements entre son curseur et les
    `limit` derniers.

    Les numéros et les dates sont pris avant le commit : deux écritures simultanées peuvent devenir visibles dans
    le désordre (le n° 41 après le n° 42). Un client qui suit le fil relit donc un petit recouvrement
    (`after_id` = dernier reçu − quelques numéros, doublons écartés par `id`) : voir docs/CM_ROUTINES.md."""
    stmt = select(CmUserStoryEvent)
    if since is not None:
        stmt = stmt.where(CmUserStoryEvent.created_at > since)
    if story_id is not None:
        stmt = stmt.where(CmUserStoryEvent.story_ref == story_id)
    if after_id is not None:
        stmt = stmt.where(CmUserStoryEvent.id > after_id)
    if before_id is not None:
        stmt = stmt.where(CmUserStoryEvent.id < before_id)
    limit = max(1, min(int(limit or 100), HISTORY_LIMIT))
    if after_id is not None:
        order = (CmUserStoryEvent.id.asc(),)
    elif since is not None:
        order = (CmUserStoryEvent.created_at.asc(), CmUserStoryEvent.id.asc())
    else:
        order = (CmUserStoryEvent.created_at.desc(), CmUserStoryEvent.id.desc())
    rows = list((await db.execute(stmt.order_by(*order).limit(limit))).scalars().all())
    if after_id is not None or since is not None:
        rows.sort(key=lambda e: (e.created_at, e.id), reverse=True)
    return await _events_out(db, rows)


def _comment_out(c: CmUserStoryComment, names: dict) -> dict:
    return {"id": c.id, "story_id": c.story_id, "body": c.body,
            "author": actor_out(c.author_kind, c.author_client, c.author_user_id, names.get(c.author_user_id)),
            "created_at": iso(c.created_at), "edited_at": iso(c.edited_at)}


def _media_out(m: CmUserStoryMedia, names: dict, base: str) -> dict:
    return {"id": m.id, "story_id": m.story_id, "comment_id": m.comment_id, "filename": m.filename,
            "content_type": m.content_type, "kind": media_kind(m), "size": m.size, "caption": m.caption,
            "uploaded_by": actor_out(m.uploaded_kind, m.uploaded_client, m.uploaded_by_user_id,
                                     names.get(m.uploaded_by_user_id)),
            "url": f"{base}/{m.story_id}/media/{m.id}", "created_at": iso(m.created_at)}


async def comment_out(db: AsyncSession, c: CmUserStoryComment) -> dict:
    return _comment_out(c, await _names(db, {c.author_user_id}))


async def media_out(db: AsyncSession, m: CmUserStoryMedia, base: str) -> dict:
    return _media_out(m, await _names(db, {m.uploaded_by_user_id}), base)


async def detail(db: AsyncSession, s: CmUserStory, base: str) -> dict:
    """La story, ses commentaires, ses fichiers et son historique, chacun du plus ancien au plus récent (le site les
    entrelace par date). `base` : préfixe des liens des fichiers (admin ou routine)."""
    comments = list((await db.execute(select(CmUserStoryComment).where(CmUserStoryComment.story_id == s.id)
                                      .order_by(CmUserStoryComment.created_at, CmUserStoryComment.id))).scalars().all())
    media = list((await db.execute(select(CmUserStoryMedia).where(CmUserStoryMedia.story_id == s.id)
                                   .order_by(CmUserStoryMedia.created_at, CmUserStoryMedia.id))).scalars().all())
    events = list((await db.execute(select(CmUserStoryEvent).where(CmUserStoryEvent.story_ref == s.id)
                                    .order_by(CmUserStoryEvent.created_at, CmUserStoryEvent.id))).scalars().all())
    names = await _names(db, {c.author_user_id for c in comments} | {m.uploaded_by_user_id for m in media})
    return {**out(s), "comments": [_comment_out(c, names) for c in comments],
            "media": [_media_out(m, names, base) for m in media], "history": await _events_out(db, events)}
