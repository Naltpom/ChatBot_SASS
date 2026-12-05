"""Contrôle du registre de `cm_bricks` : écarts d'une brique, d'une annonce ou d'un modèle au contrat, un message par
écart ; liste vide si l'objet est valide."""
from __future__ import annotations

import re
from datetime import timedelta
from typing import Iterable

from src.models.cm_admin import CmFeatureDefault, CmUserFeature
from src.services import cm_bricks
from src.services.cm_bricks import (
    COST_RESOURCES, EFFECTS, JOBS, KINDS, VAR_TYPES,
    Announcement, Brick, Clock, Cost, Hook, Outbox, Poll, Template,
)

_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*){2,}$")
_TEMPLATE_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
_PARAM_RE = re.compile(r"^[a-z_][a-z0-9_]*$")
_OUTPUT_RE = re.compile(r"^[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)*$")
_SUMMARY_VAR_RE = re.compile(r"\{(\w+)\}")
KEY_MAX = min(CmFeatureDefault.key.type.length, CmUserFeature.key.type.length) - len(cm_bricks.FEATURE_PREFIX)
_JSON_TYPES = ("object", "array", "string", "integer", "number", "boolean")
_SCHEMA_WORDS = ("type", "enum", "minimum", "maximum", "maxLength", "items", "required", "properties", "default",
                 "title", "title_en", "format", "x-source", "x-show-if", "x-kinds", "x-labels", "x-labels_en", "x-var",
                 "x-filter")
_LABEL_PAIRS = (("title", "title_en"), ("x-labels", "x-labels_en"))
_FORMATS = ("date-time", "duration")


def _is_number(n: object) -> bool:
    return isinstance(n, (int, float)) and not isinstance(n, bool)


def _is_text(v: object) -> bool:
    return isinstance(v, str) and bool(v.strip())


def _label_errors(s: dict, path: str) -> list[str]:
    errors = [f"{path} : {fr} et {en} vont ensemble" for fr, en in _LABEL_PAIRS if (fr in s) != (en in s)]
    errors += [f"{path} : {w} vide" for w in ("title", "title_en") if w in s and not _is_text(s[w])]
    for w in ("x-labels", "x-labels_en"):
        if w not in s:
            continue
        enum = s.get("enum")
        if not isinstance(enum, list):
            errors.append(f"{path} : {w} sans enum")
        elif not (isinstance(s[w], list) and len(s[w]) == len(enum) and all(_is_text(x) for x in s[w])):
            errors.append(f"{path} : {w} doit donner un texte par valeur de enum")
    return errors


def _schema_errors(s: object, path: str, sources: set[str]) -> list[str]:
    if not isinstance(s, dict):
        return [f"{path} : schéma attendu"]
    errors = [f"{path} : mot-clé {w} hors du sous-ensemble" for w in s if w not in _SCHEMA_WORDS]
    errors += _label_errors(s, path)
    if "format" in s and s["format"] not in _FORMATS:
        errors.append(f"{path} : format {s['format']} inconnu ({', '.join(_FORMATS)})")
    t = s.get("type")
    if t not in _JSON_TYPES:
        errors.append(f"{path} : type {t!r} inconnu")
    if "enum" in s and not (isinstance(s["enum"], list) and s["enum"]):
        errors.append(f"{path} : enum vide")
    for w in ("minimum", "maximum"):
        if w in s and not _is_number(s[w]):
            errors.append(f"{path} : {w} non numérique")
    if _is_number(s.get("minimum")) and _is_number(s.get("maximum")) and s["minimum"] > s["maximum"]:
        errors.append(f"{path} : minimum au-delà de maximum")
    if "maxLength" in s and not (type(s["maxLength"]) is int and s["maxLength"] >= 0):
        errors.append(f"{path} : maxLength invalide")
    if t == "array":
        errors += _schema_errors(s.get("items"), f"{path}[]", sources)
        if isinstance(s.get("items"), dict) and "x-var" in s["items"]:
            errors.append(f"{path}[] : x-var réservé à un champ entier")
    elif "items" in s:
        errors.append(f"{path} : items hors d'un tableau")
    if t != "object" and ("properties" in s or "required" in s):
        errors.append(f"{path} : properties ou required hors d'un objet")
    props = s.get("properties", {})
    if not isinstance(props, dict):
        errors.append(f"{path} : properties invalide")
        props = {}
    for name, sub in props.items():
        if not (isinstance(name, str) and _PARAM_RE.match(name)):
            errors.append(f"{path} : nom de paramètre {name!r} invalide")
        errors += _schema_errors(sub, f"{path}.{name}", sources)
        show_if = sub.get("x-show-if") if isinstance(sub, dict) else None
        if show_if is not None and not (isinstance(show_if, dict) and set(show_if) <= set(props)):
            errors.append(f"{path}.{name} : x-show-if vise un paramètre absent")
        for where in (sub, sub.get("items")) if isinstance(sub, dict) else ():
            by = where.get("x-filter") if isinstance(where, dict) else None
            if by is not None and not (isinstance(by, str) and by in props and by != name):
                errors.append(f"{path}.{name} : x-filter vise un paramètre absent")
    required = s.get("required", [])
    if not (isinstance(required, list) and all(isinstance(r, str) and r in props for r in required)):
        errors.append(f"{path} : required vise un paramètre absent")
    if "x-source" in s and s["x-source"] not in sources:
        errors.append(f"{path} : x-source {s['x-source']!r} inconnue")
    if "x-var" in s and (s["x-var"] not in VAR_TYPES or t != "integer"):
        errors.append(f"{path} : x-var doit être un type de variable, sur un champ entier")
    if "x-filter" in s and s.get("x-source") != "accounts":
        errors.append(f"{path} : x-filter réservé à un choix de comptes (x-source accounts)")
    kinds = s.get("x-kinds")
    if kinds is not None and not (isinstance(kinds, dict) and all(
            isinstance(v, list) and all(isinstance(k, str) for k in v) for v in kinds.values())):
        errors.append(f"{path} : x-kinds invalide")
    return errors


def _key_errors(key: object, provider: object) -> list[str]:
    if not (isinstance(key, str) and _KEY_RE.match(key)) or not key.startswith(f"{provider}."):
        return ["clé hors du format « <fournisseur>.<objet>.<verbe> »"]
    if len(key) > KEY_MAX:
        return [f"clé de {len(key)} caractères, {KEY_MAX} au plus ({cm_bricks.FEATURE_PREFIX}<clé> doit tenir dans "
                f"la colonne key des fonctionnalités)"]
    return []


def _cost_errors(cost: object) -> list[str]:
    if not (isinstance(cost, Cost) and isinstance(cost.units, dict)):
        return ["cost : Cost attendu"]
    errors = [f"coût : ressource {r!r} inconnue" for r in cost.units if r not in COST_RESOURCES]
    if any(not _is_number(n) or n < 0 for n in cost.units.values()):
        errors.append("coût négatif ou non numérique")
    return errors


def check(brick: Brick) -> list[str]:
    key = brick.key
    errors = _key_errors(key, brick.provider)
    if any(b.key == key and b is not brick for b in cm_bricks.catalog()):
        errors.append("clé en double")
    registered = cm_bricks.sources()
    errors += [f"choices : source {name!r} déjà enregistrée" for name in brick.choices if name in registered]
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
        errors += _schema_errors(brick.params, "params", {*registered, *brick.choices})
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
    errors += _cost_errors(brick.cost)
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
    if brick.kind == "action" and brick.run is not None and brick.effect != "none" and brick.dry_run is None:
        errors.append(f"dry_run manquant pour une action d'effet {brick.effect}")
    return errors


def check_announcement(a: Announcement) -> list[str]:
    errors = _key_errors(a.key, a.provider)
    if a.kind not in KINDS:
        errors.append(f"type {a.kind!r} inconnu")
    if not (isinstance(a.reason, str) and a.reason.strip()):
        errors.append("reason vide")
    if any(b.key == a.key for b in cm_bricks.catalog()):
        errors.append("annonce déjà déclarée")
    return errors


def _blocks(node: object) -> Iterable[dict]:
    if isinstance(node, dict):
        if "key" in node:
            yield node
        for name, value in node.items():
            if name != "params":
                yield from _blocks(value)
    elif isinstance(node, list):
        for value in node:
            yield from _blocks(value)


def _block_errors(block: dict, bricks: dict[str, Brick], announced: dict[str, Announcement]) -> list[str]:
    key, version = block.get("key"), block.get("version")
    if not (type(version) is int and version >= 1):
        return [f"bloc {key!r} : version entière ≥ 1 attendue"]
    if not isinstance(key, str):
        return [f"bloc {key!r} : clé texte attendue"]
    brick = bricks.get(key)
    if brick is None:
        return [] if key in announced else [f"brique {key} ni déclarée ni annoncée"]
    errors: list[str] = []
    if type(brick.version) is int and version > brick.version:
        errors.append(f"brique {key} : version {version} au-delà de {brick.version}")
    params = block.get("params", {})
    props = brick.params.get("properties", {}) if isinstance(brick.params, dict) else {}
    if not isinstance(params, dict):
        errors.append(f"brique {key} : params dictionnaire attendu")
    else:
        errors += [f"brique {key} : paramètre {name!r} absent de la brique" for name in params if name not in props]
    return errors


def check_template(t: Template) -> list[str]:
    errors: list[str] = []
    if not (isinstance(t.key, str) and _TEMPLATE_KEY_RE.match(t.key)) or not t.key.startswith(f"{t.provider}."):
        errors.append("clé hors du format « <fournisseur>.<nom> »")
    if any(o.key == t.key and o is not t for o in cm_bricks.templates()):
        errors.append("clé en double")
    if not t.jobs or any(job not in JOBS for job in t.jobs):
        errors.append(f"métiers {t.jobs!r} hors de la liste")
    for name in ("title", "title_en", "description", "description_en", "gain", "gain_en"):
        if not (isinstance(getattr(t, name), str) and getattr(t, name).strip()):
            errors.append(f"{name} vide")
    definition = t.definition if isinstance(t.definition, dict) else {}
    if not (definition and cm_bricks.template_bricks(t)):
        errors.append("définition sans brique")
    bricks = {b.key: b for b in cm_bricks.catalog()}
    announced = cm_bricks.announced()
    for block in _blocks(definition):
        errors += _block_errors(block, bricks, announced)
    trigger = definition.get("trigger")
    tkey = trigger.get("key") if isinstance(trigger, dict) else None
    if not isinstance(tkey, str):
        errors.append("trigger : bloc attendu")
    else:
        kind = bricks[tkey].kind if tkey in bricks else announced[tkey].kind if tkey in announced else None
        if kind not in (None, "trigger"):
            errors.append(f"trigger : {tkey} n'est pas un déclencheur")
    return list(dict.fromkeys(errors))
