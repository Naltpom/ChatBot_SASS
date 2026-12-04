"""« Notre vision » (user story 62) : la feuille de route des réseaux que Chapote CM va ajouter, par ordre de priorité.
Lue par tout le monde sur la page publique /vision, modifiée seulement depuis l'administration (/admin/vision).

Une ligne (`CmVisionEntry`) = un réseau : nom et précision, rang (`position`), état (idée → prévu → en cours → fait,
ou écarté), audience (ordre de grandeur), ce qu'en font les concurrents, accès à l'API, effort, numéro de la user
story, note interne, et `public` (affichée sur la page publique ou non). Textes publics en français et en anglais
(`*_en`, vide : la page anglaise montre le français). Données de départ : docs/RESEAUX_FEUILLE_DE_ROUTE.md, posées
par la migration c1a0de5e5539 ; leur version publique est aussi le contenu de repli de la page
(shared/cm-core/vision.ts : pré-rendu, et tant que l'API n'a pas répondu).

Rang : `position` vaut toujours 1, 2… n dans l'ordre de la liste complète (renumérotée à chaque création,
suppression ou réordonnancement, sous un verrou transactionnel : deux administrateurs ne mélangent pas leurs
rangs). Le rang PUBLIC est recalculé parmi les seules lignes publiques (1, 2… sans trou).

Lecture publique (`public_out`) : jamais l'effort, la user story, la note, l'auteur ni le drapeau `public`.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm_admin import CmVisionEntry
from src.models.user import User
from src.services.cm_changelog import iso


STATUSES = ("idea", "planned", "in_progress", "done", "dropped")
DEFAULT_STATUS = "idea"
MAX_NETWORK = 120
MAX_DETAIL = 300
MAX_AUDIENCE = 200
MAX_COMPETITORS = 300
MAX_API = 400
MAX_EFFORT = 80
MAX_NOTE = 4000
MAX_ENTRIES = 200
_LOCK = 0x76697369_6F6E                 # pg_advisory_xact_lock : rangs de la feuille de route (« vision »)

# Champs texte : (nom, longueur maximale, obligatoire, nom en français pour les erreurs).
TEXTS = (
    ("network", MAX_NETWORK, True, "Réseau"),
    ("network_en", MAX_NETWORK, False, "Réseau"),
    ("detail", MAX_DETAIL, False, "Précision"),
    ("detail_en", MAX_DETAIL, False, "Précision"),
    ("audience", MAX_AUDIENCE, False, "Audience"),
    ("audience_en", MAX_AUDIENCE, False, "Audience"),
    ("competitors", MAX_COMPETITORS, False, "Concurrents"),
    ("competitors_en", MAX_COMPETITORS, False, "Concurrents"),
    ("api_access", MAX_API, False, "Accès à l’API"),
    ("api_access_en", MAX_API, False, "Accès à l’API"),
    ("effort", MAX_EFFORT, False, "Effort"),
    ("note", MAX_NOTE, False, "Note"),
)
PUBLIC_TEXTS = ("network", "network_en", "detail", "detail_en", "audience", "audience_en", "competitors",
                "competitors_en", "api_access", "api_access_en")

NOT_FOUND = "Réseau introuvable dans la feuille de route."
BAD_ORDER = "Ordre invalide : donnez chaque ligne de la feuille de route une seule fois."
TOO_MANY = "La feuille de route est pleine (200 lignes au plus)."
BAD_STATUS = "État inconnu."
BAD_STORY = "Numéro de user story invalide."


class VisionError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _text(value: Optional[str], limit: int, required: bool, what: str, multiline: bool) -> Optional[str]:
    """Texte nettoyé : sur une ligne (espaces réduits), sauf la note ; vide = None."""
    raw = (value or "").replace("\r\n", "\n")
    s = raw.strip() if multiline else " ".join(raw.split())
    if required and not s:
        raise VisionError(f"{what} obligatoire.")
    if len(s) > limit:
        raise VisionError(f"{what} : {limit} caractères au plus.")
    return s or None


def apply(e: CmVisionEntry, fields: dict) -> None:
    """Champs donnés seulement (création : le réseau est obligatoire). Textes courts sur une ligne, note libre."""
    for name, limit, required, what in TEXTS:
        if name in fields or (required and getattr(e, name) is None):
            setattr(e, name, _text(fields.get(name), limit, required, what, name == "note"))
    if "status" in fields:
        if fields["status"] not in STATUSES:
            raise VisionError(BAD_STATUS)
        e.status = fields["status"]
    elif e.status is None:
        e.status = DEFAULT_STATUS
    if "story_ref" in fields:
        ref = fields["story_ref"]
        if ref is not None and (isinstance(ref, bool) or not isinstance(ref, int) or not 0 < ref < 1_000_000):
            raise VisionError(BAD_STORY)
        e.story_ref = ref
    if "public" in fields:
        e.public = bool(fields["public"])
    elif e.public is None:
        e.public = True


def _who(e: CmVisionEntry, user: User, via: str) -> None:
    e.updated_at = utcnow()
    e.updated_by_id = user.id
    e.updated_via = via


async def _lock(db: AsyncSession) -> None:
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK})


async def all_entries(db: AsyncSession) -> list[CmVisionEntry]:
    return list((await db.execute(select(CmVisionEntry).order_by(CmVisionEntry.position, CmVisionEntry.id))).scalars().all())


async def _renumber(db: AsyncSession, ordered: list[CmVisionEntry]) -> None:
    for i, e in enumerate(ordered, start=1):
        if e.position != i:
            e.position = i
    await db.flush()


async def get_entry(db: AsyncSession, entry_id: int) -> CmVisionEntry:
    e = await db.get(CmVisionEntry, entry_id)
    if e is None:
        raise VisionError(NOT_FOUND, 404)
    return e


async def create_entry(db: AsyncSession, fields: dict, user: User, via: str) -> CmVisionEntry:
    """Nouvelle ligne au rang `position` donné (1 = en tête), sinon à la fin."""
    await _lock(db)
    rows = await all_entries(db)
    if len(rows) >= MAX_ENTRIES:
        raise VisionError(TOO_MANY)
    e = CmVisionEntry(position=len(rows) + 1, created_at=utcnow())
    apply(e, fields)
    _who(e, user, via)
    db.add(e)
    await db.flush()
    at = fields.get("position")
    at = len(rows) + 1 if not isinstance(at, int) or isinstance(at, bool) else min(max(at, 1), len(rows) + 1)
    rows.insert(at - 1, e)
    await _renumber(db, rows)
    return e


async def update_entry(db: AsyncSession, e: CmVisionEntry, fields: dict, user: User, via: str) -> CmVisionEntry:
    apply(e, fields)
    _who(e, user, via)
    await db.flush()
    return e


async def reorder(db: AsyncSession, ids: list[int], user: User, via: str) -> list[CmVisionEntry]:
    """Nouvel ordre complet (glisser-déposer ou boutons monter/descendre) : chaque ligne une seule fois."""
    await _lock(db)
    rows = await all_entries(db)
    by_id = {e.id: e for e in rows}
    if len(ids) != len(rows) or set(ids) != set(by_id):
        raise VisionError(BAD_ORDER)
    ordered = [by_id[i] for i in ids]
    now = utcnow()
    for i, e in enumerate(ordered, start=1):
        if e.position != i:
            e.position, e.updated_at, e.updated_by_id, e.updated_via = i, now, user.id, via
    await db.flush()
    return ordered


async def delete_entry(db: AsyncSession, e: CmVisionEntry) -> None:
    await _lock(db)
    await db.delete(e)
    await db.flush()
    await _renumber(db, await all_entries(db))


# --------------------------------------------------------------------------
# Sorties
# --------------------------------------------------------------------------

def public_out(e: CmVisionEntry, rank: int) -> dict:
    """Ce que lit tout le monde : rang parmi les lignes publiques, textes publics (FR et EN), état, mise à jour."""
    return {"id": e.id, "rank": rank, "status": e.status, **{k: getattr(e, k) for k in PUBLIC_TEXTS},
            "updated_at": iso(e.updated_at)}


async def public_list(db: AsyncSession) -> dict:
    rows = [e for e in await all_entries(db) if e.public]
    last = max((e.updated_at for e in rows), default=None)
    return {"entries": [public_out(e, i) for i, e in enumerate(rows, start=1)], "updated_at": iso(last)}


async def counts(db: AsyncSession) -> dict[str, int]:
    """Tuile du tableau de bord de l'administration : lignes en tout, et affichées sur la page publique."""
    rows = dict((await db.execute(select(CmVisionEntry.public, func.count()).group_by(CmVisionEntry.public))).all())
    return {"total": int(sum(rows.values())), "public": int(rows.get(True, 0))}


async def admin_list(db: AsyncSession) -> list[dict]:
    rows = await all_entries(db)
    ids = {e.updated_by_id for e in rows if e.updated_by_id}
    names = dict((await db.execute(select(User.id, func.coalesce(User.name, User.email)).where(User.id.in_(ids)))).all()) if ids else {}
    return [admin_out(e, names.get(e.updated_by_id)) for e in rows]


def admin_out(e: CmVisionEntry, updated_by: Optional[str] = None) -> dict:
    return {"id": e.id, "position": e.position, "status": e.status, **{k: getattr(e, k) for k in PUBLIC_TEXTS},
            "effort": e.effort, "story_ref": e.story_ref, "note": e.note, "public": bool(e.public),
            "created_at": iso(e.created_at), "updated_at": iso(e.updated_at),
            "updated_by": {"name": updated_by, "via": e.updated_via} if e.updated_by_id or e.updated_via else None}
