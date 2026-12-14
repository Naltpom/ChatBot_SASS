"""Plateformes que le client de la requête sait afficher.

Une app installée ne connaît que les plateformes de sa version : celle qui ne dit pas lesquelles
(`X-Chapote-App: cm-mobile` sans `X-Chapote-Platforms`) ne reçoit que celles d'ORIGINAL, pour ne jamais tomber sur une
plateforme inconnue (comptes, publications et cibles, vidéos, chiffres, planning, groupes, partage, notifications).
Avec l'en-tête : sa liste (noms séparés par des virgules), limitée au registre ; un en-tête vide, ou sans aucun nom
du registre, vaut un en-tête absent. Le site, les routines (jeton de service) et les autres clients : tout le registre.
Un téléphone garde la liste annoncée à l'enregistrement de ses notifications (CmMobileDevice.platforms,
services/cm_push.py). À retirer quand la version minimale de l'app envoie X-Chapote-Platforms.

États de cible : une app installée qui n'annonce pas `X-Chapote-Statuses: PAUSED` reçoit une cible en pause
(`PAUSED`) comme annulée (`CANCELLED`, même `fail_reason`), état qu'elle sait afficher (`status_out`).

`capture` est appelé une fois par requête (dépendance services/cm_deps.capture_clients des routeurs cm) ; les routes
lisent ensuite `hidden()`.
"""
from __future__ import annotations

from contextvars import ContextVar
from typing import Iterable, Mapping, Optional, TypeVar

from src.services import platforms

MOBILE_APP = "cm-mobile"
ORIGINAL = ("tiktok", "youtube", "instagram", "threads", "facebook")

_HIDDEN: ContextVar[frozenset] = ContextVar("cm_hidden_platforms", default=frozenset())
PAUSED = "PAUSED"
LATER_STATUSES = {PAUSED: "CANCELLED"}
_OLD_STATUSES: ContextVar[frozenset] = ContextVar("cm_old_statuses", default=frozenset())

Row = TypeVar("Row")


def announced(headers: Mapping[str, str]) -> Optional[str]:
    """Plateformes annoncées par X-Chapote-Platforms, limitées au registre (« tiktok,podcast ») ; None sans l'en-tête
    ou sans aucun nom du registre (ce que garde un téléphone pour ses notifications : CmMobileDevice.platforms)."""
    named = {p.strip().lower() for p in (headers.get("x-chapote-platforms") or "").split(",")}
    return ",".join(n for n in platforms.NAMES if n in named) or None


def knows(announced_: Optional[str], platform: str) -> bool:
    """Une app qui a annoncé `announced_` (None : rien annoncé) sait-elle afficher cette plateforme ?"""
    return platform in (ORIGINAL if announced_ is None else announced_.split(","))


def hidden_for(headers: Mapping[str, str], *, service: bool = False) -> frozenset:
    """Plateformes du registre que ce client ne connaît pas."""
    if service or (headers.get("x-chapote-app") or "").strip().lower() != MOBILE_APP:
        return frozenset()
    said = announced(headers)
    return frozenset(n for n in platforms.NAMES if not knows(said, n))


def unknown_statuses(headers: Mapping[str, str], *, service: bool = False) -> frozenset:
    """États de cible ajoutés après les premières versions de l'app que ce client n'annonce pas."""
    if service or (headers.get("x-chapote-app") or "").strip().lower() != MOBILE_APP:
        return frozenset()
    said = {s.strip().upper() for s in (headers.get("x-chapote-statuses") or "").split(",")}
    return frozenset(s for s in LATER_STATUSES if s not in said)


def capture(headers: Mapping[str, str], *, service: bool = False) -> None:
    _HIDDEN.set(hidden_for(headers, service=service))
    _OLD_STATUSES.set(unknown_statuses(headers, service=service))


def status_out(status: str) -> str:
    """État d'une cible tel que ce client sait l'afficher."""
    return LATER_STATUSES[status] if status in _OLD_STATUSES.get() else status


def hidden() -> frozenset:
    return _HIDDEN.get()


def shows(platform: str) -> bool:
    return platform not in _HIDDEN.get()


def accounts(rows: Iterable[tuple[str, Row]]) -> list[tuple[str, Row]]:
    """(plateforme, compte) que le client sait afficher."""
    return [(p, a) for p, a in rows if shows(p)]


def targets(rows: Iterable[Row]) -> list[Row]:
    """Cibles (ou toute ligne qui a un attribut `platform`) que le client sait afficher."""
    return [t for t in rows if shows(t.platform)]
