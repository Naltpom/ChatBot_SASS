"""Registre des briques de Chain Maker : déclencheurs, conditions et actions déclarés par les modules.

Un module déclare ses briques dans un fichier du paquet `services/bricks/`, à l'import, par `trigger(...)`,
`condition(...)` ou `action(...)`. `discover()` importe chaque fichier du paquet ; `catalog()` rend les briques.
Le contrôle des briques et des modèles est dans `cm_bricks_check`.

Les mêmes modules déclarent leurs modèles d'automatisation par `template(...)`, et par `announce(...)` les briques
prévues que ces modèles citent déjà.

Chaque brique du catalogue est une fonctionnalité dynamique `brick.<clé>` de `cm_features` (réglage global et
exceptions par personne), avec la règle `auto` de la brique.
"""
from __future__ import annotations

import importlib
import logging
import pkgutil
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Callable, Iterable, Literal, Optional, Union, get_args

from src.services import bricks as bricks_pkg
from src.services import cm_features, memberships

logger = logging.getLogger(__name__)

Kind = Literal["trigger", "condition", "action"]
Effect = Literal["none", "notify", "write", "publish", "external"]

KINDS = get_args(Kind)
EFFECTS = get_args(Effect)
COST_RESOURCES = ("youtube_upload", "ig_publish", "reply", "dm", "http_out", "claude_eur", "clip_job")
VAR_TYPES = ("text", "number", "integer", "bool", "datetime", "duration", "url", "platform", "account", "group",
             "post", "target", "video", "comment", "clip_job", "clip", "file", "json")
X_SOURCES = ("platforms", "accounts", "groups", "flags", "ref_keys")
JOBS = ("video_creator", "streamer", "podcaster", "community_manager", "social_media_manager", "clipper", "agency")


def cm_admin(user) -> bool:
    return memberships.is_admin(user, "cm")


@dataclass(frozen=True)
class Cost:
    """Unités consommées par exécution, par ressource de `COST_RESOURCES`."""
    units: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class Outbox:
    """Déclencheur dont les événements sont les lignes de la table `cm_events` de même clé que la brique."""


@dataclass(frozen=True)
class Poll:
    """Déclencheur scruté : `fn` est appelée toutes les `every`."""
    every: timedelta
    fn: Callable


@dataclass(frozen=True)
class Clock:
    """Déclencheur à heure fixe, réglé par les paramètres de la brique."""


@dataclass(frozen=True)
class Hook:
    """Déclencheur nourri par un webhook entrant."""


Source = Union[Outbox, Poll, Clock, Hook]


@dataclass(frozen=True)
class Brick:
    key: str
    kind: Kind
    version: int
    provider: str
    label: str
    label_en: str
    summary: str
    summary_en: str
    params: dict
    outputs: dict[str, str]
    needs: tuple[str, ...] = ()
    feature: Optional[str] = None
    auto: Callable[[object], bool] = cm_admin
    cost: Cost = field(default_factory=Cost)
    effect: Effect = "none"
    source: Optional[Source] = None
    run: Optional[Callable] = None
    evaluate: Optional[Callable] = None
    dry_run: Optional[Callable] = None
    migrate: Optional[Callable[[dict, int], dict]] = None
    available: Callable[[], bool] = lambda: True
    choices: dict[str, Callable] = field(default_factory=dict)
    subscribe: Optional[Callable] = None
    unsubscribe: Optional[Callable] = None
    history: Optional[Callable] = None


@dataclass(frozen=True)
class Template:
    """Modèle d'automatisation : `definition` est une automatisation pré-remplie.

    Un bloc est un dictionnaire `{"key": <clé d'une brique>, "version": <entier ≥ 1>, "params": {...}}` ; un paramètre
    à compléter par la personne vaut `to_fill()`. Les blocs sont portés par :
    - `trigger` : un bloc, d'une brique de type trigger ;
    - `conditions` : liste de blocs de conditions, ou de nœuds `{"all": [...]}`, `{"any": [...]}`, `{"not": nœud}` ;
    - `steps` : liste de blocs exécutés dans l'ordre ;
    - dans un bloc de contrôle (fournisseur `chain`), les sous-étapes sont dans `then`, `else` et `steps`.
    Rien sous `params` n'est un bloc."""
    key: str
    provider: str
    jobs: tuple[str, ...]
    title: str
    title_en: str
    description: str
    description_en: str
    gain: str
    gain_en: str
    definition: dict


@dataclass(frozen=True)
class Announcement:
    """Brique prévue mais pas encore déclarée, que les modèles peuvent déjà citer."""
    key: str
    kind: Kind
    provider: str
    reason: str


_BRICKS: list[Brick] = []
_TEMPLATES: list[Template] = []
_ANNOUNCED: dict[str, Announcement] = {}
_FAILED: set[str] = set()
_discovered = False


def _declared() -> Iterable[Brick]:
    return list(_BRICKS)


_PRODUCERS: list[Callable[[], Iterable[Brick]]] = [_declared]


def producer(fn: Callable[[], Iterable[Brick]]) -> Callable[[], Iterable[Brick]]:
    """Ajoute au catalogue les briques que `fn` rend, rappelée à chaque lecture de `catalog()`."""
    _PRODUCERS.append(fn)
    return fn


def _declare(brick: Brick) -> Brick:
    _BRICKS.append(brick)
    return brick


def trigger(key: str, **fields) -> Brick:
    return _declare(Brick(key=key, kind="trigger", **fields))


def condition(key: str, **fields) -> Brick:
    return _declare(Brick(key=key, kind="condition", **fields))


def action(key: str, **fields) -> Brick:
    return _declare(Brick(key=key, kind="action", **fields))


def discover() -> None:
    """Importe chaque module du paquet `services/bricks/`. Un module déjà importé ne déclare pas deux fois ; un module
    qui lève ne garde aucune de ses déclarations et n'est plus réimporté."""
    global _discovered
    for info in pkgutil.iter_modules(bricks_pkg.__path__):
        name = f"{bricks_pkg.__name__}.{info.name}"
        if name in _FAILED:
            continue
        n_bricks, n_templates, n_producers, announced = len(_BRICKS), len(_TEMPLATES), len(_PRODUCERS), dict(_ANNOUNCED)
        try:
            importlib.import_module(name)
        except Exception:  # noqa: BLE001 - un module de briques cassé ne doit pas empêcher l'API de démarrer
            logger.exception("Module de briques %s illisible", name)
            del _BRICKS[n_bricks:], _TEMPLATES[n_templates:], _PRODUCERS[n_producers:]
            _ANNOUNCED.clear()
            _ANNOUNCED.update(announced)
            _FAILED.add(name)
    _discovered = True


def catalog() -> list[Brick]:
    if not _discovered:
        discover()
    return [b for produce in _PRODUCERS for b in produce()]


FEATURE_PREFIX = "brick."


@cm_features.source
def _features() -> list[cm_features.Feature]:
    return [cm_features.Feature(
        key=f"{FEATURE_PREFIX}{b.key}", label=b.label, description=b.summary, label_en=b.label_en,
        description_en=b.summary_en, group=b.provider, auto=b.auto,
        auto_text="Admins de CM" if b.auto is cm_admin else "Règle de la brique",
    ) for b in catalog()]


def to_fill() -> dict:
    return {"x-fill": True}


def template(key: str, **fields) -> Template:
    t = Template(key=key, **fields)
    _TEMPLATES.append(t)
    return t


def templates() -> list[Template]:
    if not _discovered:
        discover()
    return list(_TEMPLATES)


def announce(key: str, kind: Kind, provider: str, reason: str) -> Announcement:
    a = Announcement(key=key, kind=kind, provider=provider, reason=reason)
    _ANNOUNCED[key] = a
    return a


def announced() -> dict[str, Announcement]:
    if not _discovered:
        discover()
    return dict(_ANNOUNCED)


def _block_keys(node: object) -> Iterable[str]:
    if isinstance(node, dict):
        if isinstance(node.get("key"), str) and "version" in node:
            yield node["key"]
        for name, value in node.items():
            if name != "params":
                yield from _block_keys(value)
    elif isinstance(node, list):
        for value in node:
            yield from _block_keys(value)


def template_bricks(t: Template) -> list[str]:
    """Clés des briques des blocs de la définition, dans l'ordre, sans doublon."""
    return list(dict.fromkeys(_block_keys(t.definition)))


def usable(b: Brick) -> bool:
    return b.available() and (b.kind != "action" or b.run is not None)


def template_missing(t: Template, keys_open: Iterable[str]) -> list[tuple[str, str]]:
    """Briques du modèle qui manquent à une personne, avec la raison : « cut » (déclarée et utilisable mais pas
    ouverte pour elle), « announced » (prévue), « absent » (inconnue ou inutilisable). Liste vide : modèle utilisable.
    `keys_open` : clés des briques utilisables, autorisées et non coupées pour la personne."""
    opened = set(keys_open)
    declared = {b.key for b in catalog() if usable(b)}
    missing: list[tuple[str, str]] = []
    for key in template_bricks(t):
        if key in opened:
            continue
        if key in declared:
            missing.append((key, "cut"))
        elif key in _ANNOUNCED:
            missing.append((key, "announced"))
        else:
            missing.append((key, "absent"))
    return missing
