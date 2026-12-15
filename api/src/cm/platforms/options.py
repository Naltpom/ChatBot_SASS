"""Constructeurs des schémas d'options d'une cible (`PlatformAdapter.options_schema`), dans le sous-ensemble des
paramètres de brique accepté par `cm_bricks_check`. Le schéma décrit les options ; `normalize_options` reste la
seule validation."""
from __future__ import annotations

from typing import Any, Iterable, Mapping, Optional

Choice = tuple[str, str, str]


def _option(type_: str, title: str, title_en: str, default: Any = None) -> dict:
    out: dict[str, Any] = {"type": type_, "title": title, "title_en": title_en}
    if default is not None:
        out["default"] = default
    return out


def text(title: str, title_en: str, max_length: Optional[int] = None) -> dict:
    out = _option("string", title, title_en)
    if max_length is not None:
        out["maxLength"] = max_length
    return out


def flag(title: str, title_en: str, default: Optional[bool] = None) -> dict:
    return _option("boolean", title, title_en, default)


def choice(title: str, title_en: str, values: Iterable[Choice], default: Optional[str] = None) -> dict:
    values = tuple(values)
    return {**_option("string", title, title_en, default), "enum": [v for v, _, _ in values],
            "x-labels": [fr for _, fr, _ in values], "x-labels_en": [en for _, _, en in values]}


def labelled(values: Iterable[str], labels: Mapping[str, tuple[str, str]]) -> tuple[Choice, ...]:
    """Valeurs d'une constante du service avec leurs libellés : une valeur sans libellé lève KeyError."""
    return tuple((v, *labels[v]) for v in values)


def integer(title: str, title_en: str, minimum: int = 0) -> dict:
    return {**_option("integer", title, title_en), "minimum": minimum}


def texts(title: str, title_en: str, item_max: Optional[int] = None) -> dict:
    items: dict[str, Any] = {"type": "string"}
    if item_max is not None:
        items["maxLength"] = item_max
    return {**_option("array", title, title_en), "items": items}


def when(condition: dict, **props: dict) -> dict:
    """Options montrées seulement quand d'autres options de la même plateforme ont la valeur donnée."""
    return {name: {**schema, "x-show-if": condition} for name, schema in props.items()}


def assemble(kind: str, kinds: tuple[str, ...], properties: dict, required: Iterable[str] = (),
             only: Optional[Mapping[str, Iterable[str]]] = None) -> dict:
    """Schéma objet des options pour une nature ; `only` restreint une option à certaines natures."""
    if kind not in kinds:
        raise ValueError(f"nature {kind!r} hors de {kinds}")
    only = only or {}
    props = {name: s for name, s in properties.items() if kind in tuple(only.get(name, kinds))}
    return {"type": "object", "properties": props, "required": [r for r in required if r in props]}
