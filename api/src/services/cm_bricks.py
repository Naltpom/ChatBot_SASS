"""Registre des briques de Chain Maker : déclencheurs, conditions et actions déclarés par les modules.

Un module déclare ses briques dans un fichier du paquet `services/bricks/`, à l'import, par `trigger(...)`,
`condition(...)` ou `action(...)`. `discover()` importe chaque fichier du paquet ; `catalog()` rend les briques ;
`check(brick)` liste les écarts d'une brique au contrat (clé, schéma des paramètres, sorties, libellés, fonctions).

Les mêmes modules déclarent leurs modèles d'automatisation par `template(...)`, et par `announce(...)` les briques
prévues que ces modèles citent déjà.
"""
from __future__ import annotations

import importlib
import logging
import pkgutil
import re
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Callable, Iterable, Literal, Optional, Union

from src.services import bricks as bricks_pkg
from src.services import memberships

logger = logging.getLogger(__name__)

Kind = Literal["trigger", "condition", "action"]
Effect = Literal["none", "notify", "write", "publish", "external"]

KINDS = ("trigger", "condition", "action")
EFFECTS = ("none", "notify", "write", "publish", "external")
VAR_TYPES = ("text", "number", "integer", "bool", "datetime", "duration", "url", "platform", "account", "group",
             "post", "target", "video", "comment", "clip_job", "clip", "file", "json")
X_SOURCES = ("platforms", "accounts", "groups", "flags", "ref_keys")
JOBS = ("video_creator", "streamer", "podcaster", "community_manager", "social_media_manager", "clipper", "agency")

_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*){2,}$")
_TEMPLATE_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
_OUTPUT_RE = re.compile(r"^[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)*$")
_SUMMARY_VAR_RE = re.compile(r"\{(\w+)\}")
_JSON_TYPES = ("object", "array", "string", "integer", "number", "boolean")
_SCHEMA_WORDS = ("type", "enum", "minimum", "maximum", "maxLength", "items", "required", "properties", "default",
                 "x-source", "x-show-if", "x-kinds")


def cm_admin(user) -> bool:
    return memberships.is_admin(user, "cm")


@dataclass(frozen=True)
class Cost:
    """Unités consommées par exécution, par ressource (youtube_upload, ig_publish, reply, dm, http_out…)."""
    units: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class Outbox:
    """Déclencheur nourri par les événements de cm_events dont la clé est celle de la brique."""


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
    """Modèle d'automatisation : `definition` est une automatisation pré-remplie dont chaque bloc est un dictionnaire
    portant `key` et `version` d'une brique ; un paramètre à compléter par la personne vaut `to_fill()`."""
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
_discovered = False


def _declared() -> Iterable[Brick]:
    return list(_BRICKS)


# Chaque producteur rend ses briques à chaque lecture du catalogue.
_PRODUCERS: list[Callable[[], Iterable[Brick]]] = [_declared]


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
    """Importe chaque module du paquet `services/bricks/` ; un module déjà importé ne déclare pas deux fois."""
    global _discovered
    for info in pkgutil.iter_modules(bricks_pkg.__path__):
        name = f"{bricks_pkg.__name__}.{info.name}"
        try:
            importlib.import_module(name)
        except Exception:  # noqa: BLE001 - un module de briques cassé ne doit pas empêcher l'API de démarrer
            logger.exception("Module de briques %s illisible", name)
    _discovered = True


def catalog() -> list[Brick]:
    if not _discovered:
        discover()
    return [b for produce in _PRODUCERS for b in produce()]


def _schema_errors(s: object, path: str, sources: set[str]) -> list[str]:
    if not isinstance(s, dict):
        return [f"{path} : schéma attendu"]
    errors = [f"{path} : mot-clé {w} hors du sous-ensemble" for w in s if w not in _SCHEMA_WORDS]
    t = s.get("type")
    if t not in _JSON_TYPES:
        errors.append(f"{path} : type {t!r} inconnu")
    if "enum" in s and not (isinstance(s["enum"], list) and s["enum"]):
        errors.append(f"{path} : enum vide")
    for w in ("minimum", "maximum"):
        if w in s and (isinstance(s[w], bool) or not isinstance(s[w], (int, float))):
            errors.append(f"{path} : {w} non numérique")
    if "maxLength" in s and not (type(s["maxLength"]) is int and s["maxLength"] >= 0):
        errors.append(f"{path} : maxLength invalide")
    if t == "array":
        errors += _schema_errors(s.get("items"), f"{path}[]", sources)
    elif "items" in s:
        errors.append(f"{path} : items hors d'un tableau")
    if t != "object" and ("properties" in s or "required" in s):
        errors.append(f"{path} : properties ou required hors d'un objet")
    props = s.get("properties", {})
    if not isinstance(props, dict):
        errors.append(f"{path} : properties invalide")
        props = {}
    for name, sub in props.items():
        errors += _schema_errors(sub, f"{path}.{name}", sources)
        show_if = sub.get("x-show-if") if isinstance(sub, dict) else None
        if show_if is not None and not (isinstance(show_if, dict) and set(show_if) <= set(props)):
            errors.append(f"{path}.{name} : x-show-if vise un paramètre absent")
    required = s.get("required", [])
    if not (isinstance(required, list) and all(isinstance(r, str) and r in props for r in required)):
        errors.append(f"{path} : required vise un paramètre absent")
    if "x-source" in s and s["x-source"] not in sources:
        errors.append(f"{path} : x-source {s['x-source']!r} inconnue")
    kinds = s.get("x-kinds")
    if kinds is not None and not (isinstance(kinds, dict) and all(
            isinstance(v, list) and all(isinstance(k, str) for k in v) for v in kinds.values())):
        errors.append(f"{path} : x-kinds invalide")
    return errors


def check(brick: Brick) -> list[str]:
    """Écarts de `brick` au contrat du registre, un message par écart ; liste vide si la brique est valide."""
    key = brick.key
    errors: list[str] = []
    if not (isinstance(key, str) and _KEY_RE.match(key)) or not key.startswith(f"{brick.provider}."):
        errors.append("clé hors du format « <fournisseur>.<objet>.<verbe> »")
    if any(b.key == key and b is not brick for b in catalog()):
        errors.append("clé en double")
    if brick.kind not in KINDS:
        errors.append(f"type {brick.kind!r} inconnu")
    if not (type(brick.version) is int and brick.version >= 1):
        errors.append("version invalide")
    if type(brick.version) is int and brick.version > 1 and brick.migrate is None:
        errors.append("migrate manquant pour une version au-delà de 1")
    if brick.effect not in EFFECTS:
        errors.append(f"effet {brick.effect!r} inconnu")
    for name in ("label", "label_en", "summary", "summary_en"):
        if not (isinstance(getattr(brick, name), str) and getattr(brick, name).strip()):
            errors.append(f"{name} vide")
    if not isinstance(brick.params, dict) or brick.params.get("type") != "object":
        errors.append("params : objet attendu")
    else:
        errors += _schema_errors(brick.params, "params", {*X_SOURCES, *brick.choices})
    props = brick.params.get("properties", {}) if isinstance(brick.params, dict) else {}
    for name in ("summary", "summary_en"):
        for var in _SUMMARY_VAR_RE.findall(str(getattr(brick, name))):
            if not isinstance(props, dict) or var not in props:
                errors.append(f"{name} : variable {{{var}}} absente des paramètres")
    if not isinstance(brick.outputs, dict):
        errors.append("outputs : dictionnaire attendu")
    else:
        for name, vtype in brick.outputs.items():
            if not (isinstance(name, str) and _OUTPUT_RE.match(name)) or vtype not in VAR_TYPES:
                errors.append(f"sortie {name!r} : nom ou type {vtype!r} invalide")
    if any(not isinstance(n, (int, float)) or isinstance(n, bool) or n < 0 for n in brick.cost.units.values()):
        errors.append("coût négatif ou non numérique")
    if brick.kind == "trigger":
        if not isinstance(brick.source, (Outbox, Poll, Clock, Hook)):
            errors.append("source manquante pour un déclencheur")
        elif isinstance(brick.source, Poll) and not (
                isinstance(brick.source.every, timedelta) and brick.source.every > timedelta(0)
                and callable(brick.source.fn)):
            errors.append("source Poll invalide")
    elif brick.source is not None:
        errors.append("source réservée aux déclencheurs")
    if brick.kind == "condition" and brick.evaluate is None:
        errors.append("evaluate manquant pour une condition")
    if brick.kind == "action" and brick.run is None and brick.available():
        errors.append("run manquant pour une action disponible")
    return errors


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


def template_missing(t: Template, keys_open: Iterable[str]) -> list[tuple[str, str]]:
    """Briques du modèle qui manquent à une personne, avec la raison : « cut » (déclarée et disponible mais pas
    ouverte pour elle), « announced » (prévue), « absent » (inconnue ou indisponible). Liste vide : modèle utilisable.
    `keys_open` : clés des briques disponibles, autorisées et non coupées pour la personne."""
    opened = set(keys_open)
    declared = {b.key for b in catalog() if b.available()}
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


def check_template(t: Template) -> list[str]:
    """Écarts de `t` au contrat des modèles, un message par écart ; liste vide si le modèle est valide."""
    errors: list[str] = []
    if not (isinstance(t.key, str) and _TEMPLATE_KEY_RE.match(t.key)) or not t.key.startswith(f"{t.provider}."):
        errors.append("clé hors du format « <fournisseur>.<nom> »")
    if any(o.key == t.key and o is not t for o in templates()):
        errors.append("clé en double")
    if not t.jobs or any(job not in JOBS for job in t.jobs):
        errors.append(f"métiers {t.jobs!r} hors de la liste")
    for name in ("title", "title_en", "description", "description_en", "gain", "gain_en"):
        if not (isinstance(getattr(t, name), str) and getattr(t, name).strip()):
            errors.append(f"{name} vide")
    keys = template_bricks(t) if isinstance(t.definition, dict) else []
    if not keys:
        errors.append("définition sans brique")
    known = {b.key for b in catalog()} | set(_ANNOUNCED)
    errors += [f"brique {key} ni déclarée ni annoncée" for key in keys if key not in known]
    return errors
