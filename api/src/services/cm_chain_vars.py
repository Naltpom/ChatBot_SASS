"""Paramètres et variables `{{…}}` des automatisations : validation d'un bloc contre le schéma de sa brique,
compatibilité d'une variable avec un paramètre, rendu à l'exécution. Les gabarits sont lus par expression régulière et
remplacés par la valeur nommée : aucune évaluation de code.

Mêmes règles que `shared/cm-core/chain-form.ts` (genre d'un champ, types de variables acceptés)."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import HTTPException

from src.services import cm_bricks, platforms

VAR_RE = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")
WHOLE_VAR_RE = re.compile(r"^\{\{\s*([\w.]+)\s*\}\}$")
TEXT_VARS = ("text", "number", "integer", "bool", "datetime", "duration", "url", "platform")
SOURCE_VARS = {"accounts": ("account",), "groups": ("group",), "platforms": ("platform",), "chain.secrets": (),
               "library_sources": ()}
KINDS_PARAM = "kind"
VAR_MARK = "x-var"
_SCALARS = ("string", "number", "integer")

TYPE_TEXT = {
    "text": "texte", "number": "nombre", "integer": "entier", "bool": "oui/non", "datetime": "date",
    "duration": "durée", "url": "lien", "platform": "plateforme", "account": "compte", "group": "groupe",
    "post": "publication", "target": "cible", "video": "vidéo", "comment": "commentaire", "clip_job": "projet de clip",
    "clip": "clip", "file": "fichier", "json": "JSON",
}
MESSAGES = {
    "unknown_param": "Paramètre inconnu : {name}.",
    "required": "Champ obligatoire : {name}.",
    "to_fill": "Champ à compléter avant d'activer : {name}.",
    "type": "Valeur invalide pour {name}.",
    "enum": "Choix non proposé pour {name}.",
    "minimum": "{name} : au moins {limit}.",
    "maximum": "{name} : au plus {limit}.",
    "max_length": "{name} : {limit} caractères au plus.",
    "unknown_variable": "Variable inconnue dans {name} : {{{{{var}}}}}.",
    "variable_type": "La variable {{{{{var}}}}} ({type}) ne convient pas au champ {name}.",
}


def iso(at: Optional[datetime]) -> Optional[str]:
    """Instant UTC en ISO avec « Z », forme des dates rendues par Chain Maker (réponses, variables `datetime`)."""
    if at is None:
        return None
    if at.tzinfo is not None:
        at = at.astimezone(timezone.utc).replace(tzinfo=None)
    return at.isoformat() + "Z"


def parse_iso(text: str) -> datetime:
    """Instant ISO (avec ou sans fuseau) en datetime UTC naïf, comme les colonnes."""
    at = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return at.astimezone(timezone.utc).replace(tzinfo=None) if at.tzinfo else at


def invalid(code: str, message: str, path: Optional[str] = None) -> HTTPException:
    detail = {"code": code, "message": message}
    if path is not None:
        detail["path"] = path
    return HTTPException(422, detail)


def is_to_fill(value: Any) -> bool:
    return isinstance(value, dict) and value.get("x-fill") is True


def field_kind(schema: dict) -> tuple[str, bool, Optional[str]]:
    """(genre, plusieurs valeurs, genre d'un élément de liste) d'un paramètre ; « json » pour un schéma inconnu."""
    multiple = schema.get("type") == "array"
    one = schema.get("items") if multiple else schema
    if not isinstance(one, dict) or one.get("type") not in (*_SCALARS, "boolean"):
        return "json", False, None
    if schema.get("x-source") or one.get("x-source"):
        return ("json", False, None) if one["type"] == "boolean" else ("choice", multiple, None)
    if "enum" in one:
        return "enum", multiple, None
    if multiple:
        if one.get("format") or one["type"] == "boolean":
            return "json", False, None
        return "list", True, "text" if one["type"] == "string" else one["type"]
    if one["type"] == "string" and one.get("format") == "date-time":
        return "date", False, None
    if one["type"] == "integer" and one.get("format") == "duration":
        return "duration", False, None
    if one.get("format"):
        return "json", False, None
    return {"string": "text", "boolean": "boolean"}.get(one["type"], one["type"]), False, None


def pilots(props: dict) -> frozenset[str]:
    """Champs pilotes d'une brique : `kind`, un champ porteur d'`x-kinds`, un champ nommé dans le `x-show-if` d'un
    autre, ou un choix à une seule valeur. Leur valeur décide des champs montrés ou des valeurs permises : une variable
    les rendrait inconnus jusqu'à l'exécution. Le choix à une seule valeur couvre une option restreinte par
    `unattended_options` dont les options qu'elle commandait ont été retirées (`tiktok_mode`)."""
    named = {k for s in props.values() if isinstance(s.get("x-show-if"), dict) for k in s["x-show-if"]}
    return frozenset(name for name, s in props.items()
                     if name == KINDS_PARAM or s.get("x-kinds") or name in named or len(s.get("enum") or []) == 1)


def accepted_types(schema: dict) -> tuple[str, ...]:
    if schema.get(VAR_MARK) in cm_bricks.VAR_TYPES:
        return (schema[VAR_MARK],)
    kind, _, item = field_kind(schema)
    kind = item if kind == "list" else kind
    if kind == "choice":
        return SOURCE_VARS.get(schema.get("x-source") or schema.get("items", {}).get("x-source"), ("text",))
    if kind == "enum":
        values = (schema.get("items") if schema.get("type") == "array" else schema).get("enum") or []
        return ("platform", "text") if values and all(_is_platform(v) for v in values) else ("text",)
    return {"text": TEXT_VARS, "number": ("number", "integer"), "integer": ("integer",), "boolean": ("bool",),
            "date": ("datetime",), "duration": ("duration",)}.get(kind, tuple(cm_bricks.VAR_TYPES))


def _is_platform(value: Any) -> bool:
    return isinstance(value, str) and platforms.find(value) is not None


def variables(trigger: Optional[cm_bricks.Brick], steps: list[Optional[cm_bricks.Brick]],
              hook: Optional[dict[str, str]] = None) -> dict[str, str]:
    """Variables offertes à un bloc, par nom : sorties du déclencheur (`trigger.<sortie>`), des étapes déjà jouées
    (`steps.<n>.<sortie>`, n compté à partir de 1) et du webhook entrant (`hook.<nom>`)."""
    out = {f"trigger.{name}": t for name, t in (trigger.outputs if trigger else {}).items()}
    for n, brick in enumerate(steps, start=1):
        out.update({f"steps.{n}.{name}": t for name, t in (brick.outputs if brick else {}).items()})
    out.update({f"hook.{name}": t for name, t in (hook or {}).items()})
    return out


def _shown(name: str, props: dict, params: dict, seen: frozenset = frozenset()) -> bool:
    cond = props.get(name, {}).get("x-show-if")
    if not cond:
        return True
    if name in seen:
        return False
    return all(_shown(k, props, params, seen | {name}) and
               (params.get(k) in want if isinstance(want, list) else params.get(k) == want)
               for k, want in cond.items())


def _enum_values(name: str, one: dict, props: dict, params: dict) -> list:
    values = list(one.get("enum") or [])
    if name == KINDS_PARAM:
        for other, s in props.items():
            kinds, chosen = s.get("x-kinds"), params.get(other)
            if kinds and isinstance(chosen, str) and chosen in kinds:
                values = [v for v in values if str(v) in kinds[chosen]]
    return values


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _date(v: Any) -> bool:
    if not isinstance(v, str):
        return False
    try:
        datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


Error = Optional[tuple[str, dict]]


def _check_vars(text: str, kind: str, item: Optional[str], accepted: tuple[str, ...], known: dict[str, str]) -> Error:
    whole = WHOLE_VAR_RE.match(text)
    names = [whole.group(1)] if whole else VAR_RE.findall(text)
    if not whole and "text" not in (kind, item):
        return "type", {}
    for var in names:
        if var not in known:
            return "unknown_variable", {"var": var}
        vtype = known[var] if known[var] in cm_bricks.VAR_TYPES else "json"
        if vtype not in accepted:
            return "variable_type", {"var": var, "type": TYPE_TEXT[vtype]}
    return None


def _check_one(v: Any, kind: str, item: Optional[str], one: dict, enum: list, accepted: tuple[str, ...],
               known: dict[str, str]) -> Error:
    if isinstance(v, str) and VAR_RE.search(v):
        return _check_vars(v, kind, item, accepted, known)
    kind = item if kind == "list" else kind
    if kind == "text":
        if not isinstance(v, str):
            return "type", {}
        limit = one.get("maxLength")
        return ("max_length", {"limit": limit}) if limit is not None and len(v) > limit else None
    if kind in ("number", "integer", "duration"):
        ok = _number(v) if kind == "number" else isinstance(v, int) and not isinstance(v, bool)
        if not ok or (kind == "duration" and v < 0):
            return "type", {}
        if one.get("minimum") is not None and v < one["minimum"]:
            return "minimum", {"limit": one["minimum"]}
        if one.get("maximum") is not None and v > one["maximum"]:
            return "maximum", {"limit": one["maximum"]}
        return None
    if kind == "boolean":
        return None if isinstance(v, bool) else ("type", {})
    if kind == "date":
        return None if _date(v) else ("type", {})
    if kind == "enum":
        return None if v in enum else ("enum", {})
    if kind == "choice":
        return None if isinstance(v, str) or (isinstance(v, int) and not isinstance(v, bool)) else ("type", {})
    return None


def _object_vars(value: Any, known: dict[str, str]) -> Error:
    """Variables des textes d'un objet JSON, à toute profondeur : connues seulement, de tout type."""
    if isinstance(value, str):
        unknown = next((var for var in VAR_RE.findall(value) if var not in known), None)
        return ("unknown_variable", {"var": unknown}) if unknown else None
    children = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return next((e for e in (_object_vars(child, known) for child in children) if e), None)


def check_params(brick: cm_bricks.Brick, params: Any, known: dict[str, str], *, activating: bool,
                 path: str) -> None:
    """Paramètres d'un bloc contre le schéma de sa brique et les variables `known` ; 422 au premier écart. Un champ à
    compléter (`x-fill`) n'est refusé qu'à l'activation ; un champ masqué par `x-show-if` n'est pas vérifié. Un champ
    `object` est un objet JSON dont les textes peuvent citer toute variable connue, ou une variable seule. Un pilote
    (`pilots`) n'accepte aucune variable ; un champ marqué `"x-var": "<type>"` n'accepte que les variables de ce type."""
    if not isinstance(params, dict):
        raise invalid("type", MESSAGES["type"].format(name="params"), path)
    props = brick.params.get("properties", {})
    required = brick.params.get("required", [])
    fixed = pilots(props)
    for name in params:
        if name not in props:
            raise invalid("unknown_param", MESSAGES["unknown_param"].format(name=name), f"{path}.{name}")
    for name, schema in props.items():
        if not _shown(name, props, params):
            continue
        v = params.get(name)
        kind, multiple, item = field_kind(schema)
        one = schema.get("items", {}) if multiple else schema
        enum = _enum_values(name, one, props, params) if kind == "enum" else []
        accepted = () if name in fixed else accepted_types(schema)
        if is_to_fill(v):
            error = ("to_fill", {}) if activating else None
        elif v is None or v == "" or v == []:
            error = ("required", {}) if name in required else None
        elif schema.get("type") == "object" and not (isinstance(v, str) and VAR_RE.search(v)):
            error = _object_vars(v, known) if isinstance(v, dict) else ("type", {})
        elif multiple and not isinstance(v, list):
            templated = isinstance(v, str) and VAR_RE.search(v)
            error = _check_vars(v, kind, item, accepted, known) if templated else ("type", {})
        elif multiple:
            error = next((e for e in (_check_one(x, kind, item, one, enum, accepted, known) for x in v) if e), None)
        else:
            error = _check_one(v, kind, item, one, enum, accepted, known)
        if error:
            code, extra = error
            raise invalid(code, MESSAGES[code].format(name=name, **extra), f"{path}.{name}")


def render(value: Any, values: dict[str, Any]) -> Any:
    """Valeur d'un paramètre à l'exécution : `values` porte la valeur de chaque variable par nom complet
    (`trigger.post.id`). Un gabarit seul rend la valeur telle quelle ; dans un texte, sa forme texte (vide si
    absente). Listes et objets sont rendus élément par élément."""
    if isinstance(value, str):
        whole = WHOLE_VAR_RE.match(value)
        if whole:
            return values.get(whole.group(1))
        return VAR_RE.sub(lambda m: "" if values.get(m.group(1)) is None else str(values[m.group(1)]), value)
    if isinstance(value, list):
        return [render(v, values) for v in value]
    if isinstance(value, dict):
        return {k: render(v, values) for k, v in value.items()}
    return value
