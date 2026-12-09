"""Registre des briques de Chain Maker : déclencheurs, conditions et actions déclarés par les modules.

Un module déclare ses briques dans un fichier du paquet `services/bricks/`, à l'import, par `trigger(...)`,
`condition(...)` ou `action(...)`. `discover()` importe chaque fichier du paquet sauf ceux dont le nom commence par
`_` (code partagé) ; `catalog()` rend les briques.
Le contrôle des briques et des modèles est dans `cm_bricks_check`.

Les mêmes modules déclarent leurs modèles d'automatisation par `template(...)`, par `announce(...)` les briques
prévues que ces modèles citent déjà, et par `source(...)` les résolveurs des listes de choix `x-source`.

Chaque brique du catalogue est une fonctionnalité dynamique `brick.<clé>` de `cm_features` (exception par personne,
réglage global, plan de la personne), avec la règle `auto` de la brique.
"""
from __future__ import annotations

import importlib
import inspect
import logging
import pkgutil
import re
import sys
from dataclasses import dataclass, field
from datetime import timedelta
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Callable, Iterable, Literal, Optional, Union, get_args

from src.services import bricks as bricks_pkg
from src.services import cm_features, memberships

if TYPE_CHECKING:
    from src.models.cm_events import CmEvent
    from src.models.user import User
    from src.services.cm_tenant import Tenant

logger = logging.getLogger(__name__)

Kind = Literal["trigger", "condition", "action"]
Effect = Literal["none", "notify", "write", "publish", "external"]
Status = Literal["ok", "skipped", "failed", "waiting"]

KINDS = get_args(Kind)
EFFECTS = get_args(Effect)
STATUSES = get_args(Status)
COST_RESOURCES = ("youtube_upload", "ig_publish", "reply", "dm", "http_out", "claude_eur", "clip_job")
VAR_TYPES = ("text", "number", "integer", "bool", "datetime", "duration", "url", "platform", "account", "group",
             "post", "target", "video", "comment", "clip_job", "clip", "file", "json")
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
    """Déclencheur scruté : toutes les `every`, `await fn(db, since, until)` rend les `Emitted` de la fenêtre."""
    every: timedelta
    fn: Callable


@dataclass(frozen=True)
class Clock:
    """Déclencheur à heure fixe, réglé par les paramètres de la brique."""


@dataclass(frozen=True)
class Hook:
    """Déclencheur nourri par un webhook entrant."""


Source = Union[Outbox, Poll, Clock, Hook]


class Reason(StrEnum):
    ALREADY_PRESENT = "already_present"
    REMOVED = "removed"
    ACCESS_REMOVED = "access_removed"
    NOT_FOUND = "not_found"
    NO_POST = "no_post"
    NO_TARGET = "no_target"
    NOT_DRAFT = "not_draft"
    NOTHING_TO_SCHEDULE = "nothing_to_schedule"
    SCHEDULE_PASSED = "schedule_passed"
    NOT_FAILED = "not_failed"
    ALREADY_RETRIED = "already_retried"
    NO_FREE_SLOT = "no_free_slot"
    STORAGE_REQUIRED = "storage_required"          # lu dans les exécutions enregistrées
    OPTIONS_MISSING = "options_missing"
    OPTIONS_REFUSED = "options_refused"
    CANNOT_PUBLISH = "cannot_publish"
    TARGET_REFUSED = "target_refused"
    INVALID = "invalid"
    UNKNOWN_REFERENCE = "unknown_reference"
    BRICK_CUT = "brick_cut"
    BRICK_MISSING = "brick_missing"
    BRICK_OUTDATED = "brick_outdated"
    QUOTA = "quota"
    TIMEOUT = "timeout"
    DEPTH_MAX = "depth_max"
    HOURLY_CAP = "hourly_cap"
    PLAN_LIMIT = "plan_limit"
    OWN_COMMENT = "own_comment"
    ALREADY_REPLIED = "already_replied"
    REPLY_BLOCKED_BY_FLAG = "reply_blocked_by_flag"
    KEYWORD_RULE = "keyword_rule"
    NOT_SUPPORTED = "not_supported"
    FLAG_LOCKED = "flag_locked"
    FLAGS_OFF = "flags_off"
    DM_WINDOW_CLOSED = "dm_window_closed"
    PRIVATE_REPLY_EXPIRED = "private_reply_expired"
    PLATFORM_REFUSED = "platform_refused"
    SEND_UNCERTAIN = "send_uncertain"
    CLIP_BLOCKED = "clip_blocked"


@dataclass(frozen=True)
class Emitted:
    """Événement d'un déclencheur, mêmes champs que `cm_events.emit` : rendu par `Poll.fn` et `history`, et passé
    à `evaluate` et `run` d'un déclencheur."""
    key: str
    drawer: tuple[Optional[int], Optional[int]]
    subject: Optional[tuple[str, int]] = None
    data: dict = field(default_factory=dict)
    dedup: Optional[str] = None

    @classmethod
    def from_row(cls, row: CmEvent) -> Emitted:
        subject = (row.subject_kind, row.subject_id) if row.subject_kind else None
        return cls(key=row.key, drawer=(row.organization_id, row.owner_user_id), subject=subject,
                   data=dict(row.data or {}), dedup=row.dedup)


def in_drawer(tenant: Tenant, event: Emitted) -> bool:
    """Vrai si l'événement est du tiroir `tenant` : même organisation, sinon même personne hors organisation."""
    org_id, owner_user_id = event.drawer
    if tenant.org_id:
        return org_id == tenant.org_id
    return org_id is None and owner_user_id == tenant.owner_user_id


@dataclass
class RunContext:
    """Exécution d'une automatisation : `owner` est la personne à qui elle appartient, `depth` le nombre d'automatisations
    enchaînées avant elle, `vars` les variables du déclencheur et des étapes déjà jouées, `dry` vrai pendant un
    essai, `deadline` l'échéance du tick (`time.monotonic()`, None hors du tick), `again` l'état qu'une action
    rejouée avait rendu dans `Outcome.again`, `path` le chemin de l'action jouée dans la définition (`(0,)`,
    `(2, "then", 0)`, `(1, "steps", 3, 0)`), vide hors d'une exécution."""
    db: Any
    tenant: Tenant
    owner: User
    rule_id: Optional[int]
    run_id: Optional[int]
    depth: int = 0
    vars: dict = field(default_factory=dict)
    dry: bool = False
    deadline: Optional[float] = None
    again: Optional[dict] = None
    path: tuple = ()


@dataclass(frozen=True)
class Outcome:
    """Résultat d'une action : `output` porte ses sorties déclarées, `produced` les objets créés `(type, id)`. Un
    `waiting` avec `again` rejoue l'action à la reprise, `again` passé dans `ctx.again`. `attempts` : essais faits
    pendant cet appel, comptés au journal de l'étape."""
    status: Status
    reason: Optional[str] = None
    output: dict = field(default_factory=dict)
    produced: tuple[tuple[str, int], ...] = ()
    again: Optional[dict] = None
    attempts: int = 1

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(f"statut {self.status!r} hors de {STATUSES}")


@dataclass(frozen=True)
class Brick:
    """Fonctions d'exécution, toutes des coroutines :
    - déclencheur : `evaluate(ctx, params, event) -> bool` filtre l'`Emitted`, `run(ctx, params, event) -> dict`
      rend ses variables ;
    - condition : `evaluate(ctx, params) -> bool` ;
    - action : `run(ctx, params) -> Outcome`, et `dry_run(ctx, params) -> Outcome` qui décrit sans rien écrire ;
    - `history(db, since, until) -> list[Emitted]` : événements passés, pour l'essai.
    `validate(params) -> (champ, message) | None`, fonction ordinaire facultative : contrôle propre à la brique, appelé
    à l'enregistrement d'une règle après le contrôle des paramètres contre le schéma."""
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
    validate: Optional[Callable[[dict], Optional[tuple[str, str]]]] = None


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
_SOURCES: dict[str, Callable] = {}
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
    """Importe chaque module du paquet `services/bricks/`, sauf ceux en `_…`. Un module déjà importé ne déclare pas
    deux fois ; un module qui lève ne garde aucune de ses déclarations et n'est plus réimporté."""
    global _discovered
    for info in pkgutil.iter_modules(bricks_pkg.__path__):
        name = f"{bricks_pkg.__name__}.{info.name}"
        if info.name.startswith("_") or name in _FAILED:
            continue
        n_bricks, n_templates, n_producers = len(_BRICKS), len(_TEMPLATES), len(_PRODUCERS)
        announced, registered = dict(_ANNOUNCED), dict(_SOURCES)
        loaded = set(sys.modules)
        try:
            importlib.import_module(name)
        except Exception:  # noqa: BLE001 - un module de briques cassé ne doit pas empêcher l'API de démarrer
            logger.exception("Module de briques %s illisible", name)
            # Un module de briques importé par celui qui lève perd ses déclarations : il sera réimporté à son tour.
            for other in set(sys.modules) - loaded:
                if other.startswith(f"{bricks_pkg.__name__}."):
                    del sys.modules[other]
            del _BRICKS[n_bricks:], _TEMPLATES[n_templates:], _PRODUCERS[n_producers:]
            _ANNOUNCED.clear()
            _ANNOUNCED.update(announced)
            _SOURCES.clear()
            _SOURCES.update(registered)
            _FAILED.add(name)
    _discovered = True


def _produced(produce: Callable[[], Iterable[Brick]]) -> list[Brick]:
    try:
        return list(produce())
    except Exception:  # noqa: BLE001 - un producteur cassé ne retire que ses briques
        logger.exception("Producteur de briques %s illisible", getattr(produce, "__qualname__", produce))
        return []


def catalog() -> list[Brick]:
    if not _discovered:
        discover()
    return [b for produce in _PRODUCERS for b in _produced(produce)]


FEATURE_PREFIX = cm_features.BRICK_PREFIX
_SUMMARY_VAR_RE = re.compile(r"\{\w+\}")
_feature_index: tuple[tuple[Brick, ...], dict[str, cm_features.Feature]] = ((), {})


def _description(summary: str) -> str:
    text = _SUMMARY_VAR_RE.sub("…", summary)
    return text[:1].upper() + text[1:]


@cm_features.source
def _features() -> dict[str, cm_features.Feature]:
    """Fonctionnalités `brick.<clé>`, refaites seulement quand le catalogue change (comparé brique par brique, par
    identité)."""
    global _feature_index
    bricks = tuple(catalog())
    made, index = _feature_index
    if len(made) == len(bricks) and all(a is b for a, b in zip(made, bricks)):
        return index
    index = {f"{FEATURE_PREFIX}{b.key}": cm_features.Feature(
        key=f"{FEATURE_PREFIX}{b.key}", label=b.label, description=_description(b.summary), label_en=b.label_en,
        description_en=_description(b.summary_en), group=b.provider, auto=b.auto,
        auto_text="Admins de CM" if b.auto is cm_admin else "Règle de la brique", app="chain",
    ) for b in bricks}
    _feature_index = (bricks, index)
    return index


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


def source(name: str, fn: Callable) -> Callable:
    """Enregistre le résolveur de la source `x-source` `name` : `fn(db, tenant)`, fonction ou coroutine, rend les
    choix de la personne, `[{"value": …, "label": …}]`. Un nom déjà enregistré lève `ValueError`."""
    if name in _SOURCES:
        raise ValueError(f"source {name!r} déjà enregistrée")
    _SOURCES[name] = fn
    return fn


def sources() -> dict[str, Callable]:
    if not _discovered:
        discover()
    return dict(_SOURCES)


async def choices_for(name: str, db: Any, tenant: Tenant) -> list[dict]:
    """Choix de la source `name` pour le tiroir : résolveur enregistré, sinon `choices` de la première brique qui la
    déclare. Source inconnue : `KeyError`."""
    fn = sources().get(name) or next((b.choices[name] for b in catalog() if name in b.choices), None)
    if fn is None:
        raise KeyError(name)
    result = fn(db, tenant)
    return list(await result if inspect.isawaitable(result) else result)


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


def definition_bricks(definition: object) -> list[str]:
    """Clés des briques des blocs d'une définition (déclencheur, conditions, étapes et sous-étapes), dans l'ordre, sans
    doublon."""
    return list(dict.fromkeys(_block_keys(definition)))


def template_bricks(t: Template) -> list[str]:
    return definition_bricks(t.definition)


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
