"""Code commun aux briques tirées du registre des plateformes (`content`, `community`). Ignoré par
`cm_bricks.discover()` (nom en `_`).

Les briques sont relues à chaque `catalog()` : une plateforme ajoutée ou retirée de `platforms.ALL` (tests :
`platforms.registered`) change aussitôt les énumérations. Pour un même registre, ce sont les mêmes objets (le contrôle
des clés en double compare les briques par identité). Une brique qu'aucune plateforme n'offre n'est pas produite.
Déclarées sans `run` : `available` rend faux.

Les options de publication de chaque adaptateur (`options_schema`) sont mises à plat dans les paramètres :
`<plateforme>_<clé>`, montrées par `x-show-if` (contrat dans docs/CM_CHAIN_PLATFORMS.md).
"""
from __future__ import annotations

import functools
from typing import Any, Callable, Iterable, Optional

from src.services import cm_bricks as b
from src.services import platforms
from src.services.platforms.base import PlatformAdapter

Adapters = tuple[PlatformAdapter, ...]


def unavailable() -> bool:
    return False


def platform_param(adapters: Adapters) -> dict:
    labels = [a.label for a in adapters]
    return {"type": "string", "enum": [a.name for a in adapters], "title": "Plateforme", "title_en": "Platform",
            "x-labels": labels, "x-labels_en": labels}


def _prefixed(platform: str, cond: dict) -> dict:
    return {f"{platform}_{k}": v for k, v in cond.items()}


def _flat(adapter: PlatformAdapter) -> tuple[dict, list[str]]:
    p = adapter.name
    schemas = {k: adapter.options_schema(k) for k in adapter.kinds}
    found: dict[str, dict] = {}
    kinds_of: dict[str, list[str]] = {}
    for kind, schema in schemas.items():
        for name, sub in schema.get("properties", {}).items():
            found.setdefault(name, sub)
            kinds_of.setdefault(name, []).append(kind)
    pilots = {k for sub in found.values() for k in sub.get("x-show-if", {})}
    props: dict[str, dict] = {}
    required: list[str] = []
    for name, sub in found.items():
        cond: dict[str, Any] = {"platform": p}
        if len(kinds_of[name]) < len(adapter.kinds):
            cond["kind"] = kinds_of[name]
        cond.update(_prefixed(p, sub.get("x-show-if", {})))
        props[f"{p}_{name}"] = {**sub, "x-show-if": cond}
        # Un pilote absent masquerait les options qu'il commande (`x-show-if` ne lit pas les défauts) : il est requis.
        if name in pilots or all(name in schemas[k].get("required", []) for k in kinds_of[name]):
            required.append(f"{p}_{name}")
    return props, required


def platform_options(adapters: Adapters) -> tuple[dict, list[str]]:
    """Options de publication de chaque plateforme à plat, `<plateforme>_<clé>` : propriétés et noms requis."""
    props: dict[str, dict] = {}
    required: list[str] = []
    for adapter in adapters:
        more, needed = _flat(adapter)
        props.update(more)
        required += needed
    return props, required


def options_from_params(platform: str, params: dict) -> dict:
    """Options d'une cible tirées des paramètres à plat : les `<platform>_<clé>` du schéma de la plateforme pour la
    nature `params["kind"]`, sans le préfixe. Plateforme inconnue ou nature hors de ses `kinds` : ValueError."""
    known = platforms.get(platform).options_schema(params.get("kind"))["properties"]
    prefix = f"{platform}_"
    return {name: params[prefix + name] for name in known if prefix + name in params}


def producer(make: Callable[[Adapters], Iterable[Optional[b.Brick]]]) -> Callable[[Adapters], tuple[b.Brick, ...]]:
    """Inscrit au catalogue les briques que `make` tire de `platforms.ALL` (None : brique non produite)."""
    @functools.lru_cache(maxsize=8)
    def made(adapters: Adapters) -> tuple[b.Brick, ...]:
        return tuple(brick for brick in make(adapters) if brick is not None)

    b.producer(lambda: made(platforms.ALL))
    return made
