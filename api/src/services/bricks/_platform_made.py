"""Code commun aux briques tirées du registre des plateformes (`content`, `community`). Ignoré par
`cm_bricks.discover()` (nom en `_`).

Les briques sont relues à chaque `catalog()` : une plateforme ajoutée ou retirée de `platforms.ALL` (tests :
`platforms.registered`) change aussitôt les énumérations. Pour un même registre, ce sont les mêmes objets (le contrôle
des clés en double compare les briques par identité). Une brique qu'aucune plateforme n'offre n'est pas produite.
Déclarées sans `run` : `available` rend faux.

Les options de publication de chaque adaptateur (`options_schema`) sont mises à plat dans les paramètres :
`<plateforme>_<clé>`, montrées par `x-show-if`, restreintes par `unattended_options` (une automatisation publie sans
personne devant l'écran), booléens requis sans défaut en liste Non/Oui (contrat dans docs/CM_CHAIN_PLATFORMS.md).
"""
from __future__ import annotations

import functools
from typing import Any, Callable, Iterable, Optional

from src.services import cm_bricks as b
from src.services import platforms
from src.services.cm_chain_vars import _shown
from src.services.platforms.base import PlatformAdapter

Adapters = tuple[PlatformAdapter, ...]
COMMON_PARAMS = ("platform", "kind", "account", "source", "asset", "post", "media_url", "title", "caption", "when")
YES_NO = {"no": False, "yes": True}


def unavailable() -> bool:
    return False


def platform_param(adapters: Adapters) -> dict:
    labels = [a.label for a in adapters]
    return {"type": "string", "enum": [a.name for a in adapters], "title": "Plateforme", "title_en": "Platform",
            "x-labels": labels, "x-labels_en": labels}


def _prefixed(platform: str, cond: dict) -> dict:
    return {f"{platform}_{k}": v for k, v in cond.items()}


def _union(adapter: PlatformAdapter) -> tuple[dict[str, dict], dict[str, list[str]], set[str]]:
    """Options de toutes les natures d'une plateforme : schéma, natures où chacune existe, noms requis pour chacune
    de ces natures."""
    schemas = {k: adapter.options_schema(k) for k in adapter.kinds}
    found: dict[str, dict] = {}
    kinds_of: dict[str, list[str]] = {}
    for kind, schema in schemas.items():
        for name, sub in schema.get("properties", {}).items():
            found.setdefault(name, sub)
            kinds_of.setdefault(name, []).append(kind)
    required = {n for n in found if all(n in schemas[k].get("required", []) for k in kinds_of[n])}
    return found, kinds_of, required


def _restricted(adapter: PlatformAdapter, name: str, sub: dict) -> dict:
    allowed = adapter.unattended_options[name]
    keep = [i for i, v in enumerate(sub.get("enum") or []) if v in allowed]
    if not keep:
        raise ValueError(f"{adapter.name} : unattended_options[{name!r}] ne retient aucune valeur de la liste")
    out = {**sub, "enum": [sub["enum"][i] for i in keep]}
    out.update({w: [sub[w][i] for i in keep] for w in ("x-labels", "x-labels_en") if w in sub})
    if out.get("default") not in out["enum"]:
        out["default"] = out["enum"][0]
    return out


def _possible(cond: dict, adapter: PlatformAdapter, options: dict) -> bool:
    allowed = adapter.unattended_options
    return all(k in options and (k not in allowed or any(
        v in allowed[k] for v in (want if isinstance(want, list) else [want]))) for k, want in cond.items())


def _unattended(adapter: PlatformAdapter, found: dict[str, dict]) -> dict[str, dict]:
    """Options offertes à une exécution automatique : valeurs restreintes par `unattended_options`, sans les options
    dont la condition interne ne peut plus être vraie (ni celles qui dépendent d'une option retirée)."""
    out = {n: _restricted(adapter, n, s) if n in adapter.unattended_options else s for n, s in found.items()}
    while gone := [n for n, s in out.items() if not _possible(s.get("x-show-if", {}), adapter, out)]:
        for name in gone:
            del out[name]
    return out


def _yes_no(found: dict[str, dict], required: set[str]) -> set[str]:
    return {n for n in required if found[n].get("type") == "boolean" and "default" not in found[n]}


def _as_yes_no(sub: dict) -> dict:
    # Une case à cocher vaut « non » sans que personne l'ait choisi : une liste sans défaut oblige à répondre.
    return {**sub, "type": "string", "enum": list(YES_NO), "x-labels": ["Non", "Oui"], "x-labels_en": ["No", "Yes"]}


def _flat(adapter: PlatformAdapter) -> tuple[dict, list[str]]:
    p = adapter.name
    found, kinds_of, required = _union(adapter)
    options = _unattended(adapter, found)
    yes_no = _yes_no(found, required)
    pilots = {k for sub in options.values() for k in sub.get("x-show-if", {})}
    props: dict[str, dict] = {}
    needed: list[str] = []
    for name, sub in options.items():
        cond: dict[str, Any] = {"platform": p}
        if len(kinds_of[name]) < len(adapter.kinds):
            cond["kind"] = kinds_of[name]
        cond.update(_prefixed(p, sub.get("x-show-if", {})))
        props[f"{p}_{name}"] = {**(_as_yes_no(sub) if name in yes_no else sub), "x-show-if": cond}
        # Un pilote absent masquerait les options qu'il commande (`x-show-if` ne lit pas les défauts) ; une option
        # restreinte absente prendrait le défaut de l'adaptateur, hors de la restriction.
        if name in pilots or name in required or name in adapter.unattended_options:
            needed.append(f"{p}_{name}")
    return props, needed


def _squeezed(name: str) -> str:
    return name.replace("_", "")


def platform_options(adapters: Adapters) -> tuple[dict, list[str]]:
    """Options de publication de chaque plateforme à plat, `<plateforme>_<clé>` : propriétés et noms requis. Deux
    noms identiques une fois les `_` retirés (entre plateformes, ou avec un paramètre commun `COMMON_PARAMS`) lèvent
    ValueError : `you` + `tube_title` se lirait comme `youtube` + `title`."""
    owners = {_squeezed(n): f"le paramètre commun {n!r}" for n in COMMON_PARAMS}
    props: dict[str, dict] = {}
    required: list[str] = []
    for adapter in adapters:
        more, needed = _flat(adapter)
        for name in more:
            if _squeezed(name) in owners:
                raise ValueError(f"option à plat {name!r} ({adapter.name}) confondue avec {owners[_squeezed(name)]}")
            owners[_squeezed(name)] = f"{name!r} ({adapter.name})"
        props.update(more)
        required += needed
    return props, required


def _answer(value: Any) -> Any:
    return value if isinstance(value, bool) else YES_NO.get(value)


def options_from_params(platform: str, params: dict) -> dict:
    """Options d'une cible tirées des paramètres à plat : les `<platform>_<clé>` offerts à une exécution automatique
    pour la nature `params["kind"]`, sans le préfixe, seulement ceux que leurs conditions internes montrent ; Non/Oui
    rendus en booléen (autre valeur : None, refusée par `normalize_options`). Une option restreinte par
    `unattended_options` absente prend sa valeur permise par défaut. Plateforme inconnue, nature hors de ses `kinds`
    ou valeur hors de la restriction : ValueError."""
    adapter = platforms.get(platform)
    props = adapter.options_schema(params.get("kind"))["properties"]
    found, _, required = _union(adapter)
    options = _unattended(adapter, found)
    yes_no = _yes_no(found, required)
    prefix = f"{platform}_"
    values = {name: params[prefix + name] for name in props if name in options and prefix + name in params}
    for name, allowed in adapter.unattended_options.items():
        if name in props and name in options and values.setdefault(name, options[name]["default"]) not in allowed:
            raise ValueError(f"{platform} : {name} = {values[name]!r} refusé pour une publication automatique")
    return {name: _answer(v) if name in yes_no else v for name, v in values.items() if _shown(name, props, values)}


def producer(make: Callable[[Adapters], Iterable[Optional[b.Brick]]]) -> Callable[[Adapters], tuple[b.Brick, ...]]:
    """Inscrit au catalogue les briques que `make` tire de `platforms.ALL` (None : brique non produite)."""
    @functools.lru_cache(maxsize=8)
    def made(adapters: Adapters) -> tuple[b.Brick, ...]:
        return tuple(brick for brick in make(adapters) if brick is not None)

    b.producer(lambda: made(platforms.ALL))
    return made
