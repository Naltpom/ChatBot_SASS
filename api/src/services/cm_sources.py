"""Sources de publications qui ne sont pas des réseaux connectés (point d'extension générique de cm).

Les réseaux (TikTok, Instagram…) passent par le registre services/platforms/ : un compte OAuth, des cibles
(cm_targets) envoyées à l'heure. Une **source** est autre chose : une publication que cm sert lui-même (aujourd'hui
les podcasts par flux RSS, services/cm_podcast.py). Elle se déclare ici une fois, à l'import de son module, et le code
commun la parcourt sans la connaître :

- `post_kinds` : natures qu'elle ajoute à GET /config → post_kinds (`{nature: [plateformes]}`) ;
- `features` : drapeaux ajoutés à GET /config → features (sonde de déploiement des routines) ;
- `calendar` : éléments du planning (GET /calendar → `extras`), au format générique `extra_item()` : le site les
  affiche comme une carte simple, sans logique propre à la source.

Une source n'est jamais une plateforme : elle n'apparaît pas dans platforms.NAMES, ni dans les cibles des posts.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Awaitable, Callable, Optional

from sqlalchemy.ext.asyncio import AsyncSession

# calendar(db, tenant, start, end, pattern) -> éléments (extra_item) ; `pattern` : motif LIKE de la recherche, ou None.
CalendarFn = Callable[[AsyncSession, object, datetime, datetime, Optional[str]], Awaitable[list[dict]]]

EXTRA_STATES = ("planned", "done", "failed")


@dataclass
class Source:
    name: str
    post_kinds: dict[str, tuple[str, ...]] = field(default_factory=dict)
    features: dict[str, bool] = field(default_factory=dict)
    calendar: Optional[CalendarFn] = None


SOURCES: list[Source] = []


def register(source: Source) -> Source:
    """Déclare une source (idempotent : un module rechargé remplace sa déclaration)."""
    SOURCES[:] = [s for s in SOURCES if s.name != source.name] + [source]
    return source


def post_kinds() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for s in SOURCES:
        for kind, plats in s.post_kinds.items():
            out[kind] = list(dict.fromkeys([*out.get(kind, []), *plats]))
    return out


def features() -> dict[str, bool]:
    out: dict[str, bool] = {}
    for s in SOURCES:
        out.update(s.features)
    return out


def extra_item(*, source: str, id: int, at: Optional[str], title: str, state: str, kind_label: str, icon: str,
               href: str, subtitle: Optional[str] = None, detail: Optional[str] = None,
               group: Optional[str] = None) -> dict:
    """Élément générique du planning : `state` planned | done | failed, `kind_label` (« Podcast »), `icon` (nom
    d'icône du site), `href` (page de cm qui l'ouvre), `detail` (message d'erreur ou remarque)."""
    assert state in EXTRA_STATES
    return {"source": source, "id": id, "at": at, "title": title, "subtitle": subtitle, "state": state,
            "kind_label": kind_label, "icon": icon, "href": href, "detail": detail,
            "group": group or f"{source}:{id}"}


async def calendar_items(db: AsyncSession, tenant, start: datetime, end: datetime, pattern: Optional[str],
                         *, scoped: bool = False) -> list[dict]:
    """Éléments de toutes les sources sur la période. `scoped` : le planning est filtré sur un groupe ou un compte de
    réseau ; une source sans compte n'en fait pas partie : rien."""
    if scoped:
        return []
    out: list[dict] = []
    for s in SOURCES:
        if s.calendar is not None:
            out += await s.calendar(db, tenant, start, end, pattern)
    out.sort(key=lambda i: i.get("at") or "")
    return out
