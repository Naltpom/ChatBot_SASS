"""Code commun aux briques tirées du registre des plateformes (`content`, `community`). Ignoré par
`cm_bricks.discover()` (nom en `_`).

Les briques sont relues à chaque `catalog()` : une plateforme ajoutée ou retirée de `platforms.ALL` (tests :
`platforms.registered`) change aussitôt les énumérations. Pour un même registre, ce sont les mêmes objets (le contrôle
des clés en double compare les briques par identité). Une brique qu'aucune plateforme n'offre n'est pas produite.
Celles de `community`, déclarées sans `run` : `available` rend faux.

Les options de publication de chaque adaptateur (`options_schema`) sont mises à plat dans les paramètres :
`<plateforme>_<clé>`, montrées par `x-show-if`, restreintes par `unattended_options` (une automatisation publie sans
personne devant l'écran), booléens requis sans défaut en liste Non/Oui (contrat dans docs/CM_CHAIN_PLATFORMS.md).
"""
from __future__ import annotations

import functools
from typing import Any, Callable, Iterable, Optional

from src.models.cm import POST_KIND_LONG_TEXT, POST_KIND_POLL, POST_KIND_THREAD
from src.services import cm_bricks as b
from src.services import platforms
from src.services.cm_chain_vars import _shown
from src.services.platforms.base import PlatformAdapter

Adapters = tuple[PlatformAdapter, ...]
# Noms réservés aux paramètres communs de la brique : aucune option à plat ne doit se lire comme l'un d'eux.
COMMON_PARAMS = ("platform", "kind", "account", "source", "asset", "post", "media_url", "title", "caption", "when",
                 "delay_minutes", "scheduled_at")
YES_NO = {"no": False, "yes": True}
# Natures hors de la brique « Publier » : les choix d'un sondage, le texte long et les suites d'un fil n'ont pas de
# paramètre de brique.
UNPUBLISHED_KINDS = (POST_KIND_POLL, POST_KIND_LONG_TEXT, POST_KIND_THREAD)
WORDS = {False: "no", True: "yes"}


def unavailable() -> bool:
    return False


def publish_kinds(adapter: PlatformAdapter) -> tuple[str, ...]:
    """Natures de l'adaptateur offertes par la brique « Publier »."""
    return tuple(k for k in adapter.kinds if k not in UNPUBLISHED_KINDS)


def platform_param(adapters: Adapters) -> dict:
    labels = [a.label for a in adapters]
    return {"type": "string", "enum": [a.name for a in adapters], "title": "Plateforme", "title_en": "Platform",
            "x-labels": labels, "x-labels_en": labels}


def _prefixed(platform: str, cond: dict) -> dict:
    return {f"{platform}_{k}": v for k, v in cond.items()}


def _union(adapter: PlatformAdapter) -> tuple[dict[str, dict], dict[str, list[str]], set[str]]:
    """Options de toutes les natures de la brique pour une plateforme : schéma, natures où chacune existe, noms requis
    pour chacune de ces natures."""
    schemas = {k: adapter.options_schema(k) for k in publish_kinds(adapter)}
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


def _word(value: Any) -> Any:
    if isinstance(value, list):
        return [_word(v) for v in value]
    return WORDS[value] if isinstance(value, bool) else value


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
        if len(kinds_of[name]) < len(publish_kinds(adapter)):
            cond["kind"] = kinds_of[name]
        inner = sub.get("x-show-if", {})
        cond.update(_prefixed(p, {k: _word(v) if k in yes_no else v for k, v in inner.items()}))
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
    noms identiques une fois les `_` retirés (entre plateformes, ou avec un nom réservé de `COMMON_PARAMS`) lèvent
    ValueError : `you` + `tube_title` se lirait comme `youtube` + `title`."""
    owners = {_squeezed(n): f"le nom réservé au paramètre commun {n!r}" for n in COMMON_PARAMS}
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


def _kept(adapter: PlatformAdapter, props: dict, options: dict[str, dict], values: dict, refuse: bool) -> dict:
    """`values` (noms de l'adaptateur) sans les options que `unattended_options` rend impossibles ni celles que leurs
    conditions masquent. Option restreinte absente ou hors de la restriction : sa valeur permise par défaut, ou
    ValueError si `refuse` et qu'elle était donnée hors de la restriction et reste montrée."""
    restricted = {n: a for n, a in adapter.unattended_options.items() if n in props and n in options}
    # Toutes les valeurs permises sont posées avant de juger ce qui est montré : une option restreinte peut en
    # montrer une autre, et la décision ne doit pas dépendre de l'ordre de `unattended_options`.
    forbidden = {n: values[n] for n, allowed in restricted.items() if n in values and values[n] not in allowed}
    for name in restricted:
        if name not in values or name in forbidden:
            values[name] = options[name]["default"]
    for name, value in forbidden.items():
        if refuse and _shown(name, props, values):
            raise ValueError(f"{adapter.name} : {name} = {value!r} refusé pour une publication automatique")
    return {name: v for name, v in values.items() if name in options and _shown(name, props, values)}


def options_from_params(platform: str, params: dict) -> dict:
    """Options d'une cible tirées des paramètres à plat : les `<platform>_<clé>` offerts à une exécution
    automatique pour la nature `params["kind"]`, sans le préfixe, Non/Oui rendus en booléen (autre valeur : None,
    refusée par `normalize_options`), seulement ceux que leurs conditions internes montrent. Une option restreinte
    par `unattended_options` absente prend sa valeur permise par défaut. Plateforme inconnue, nature hors de
    `publish_kinds` ou valeur montrée hors de la restriction : ValueError."""
    adapter = platforms.get(platform)
    if params.get("kind") not in publish_kinds(adapter):
        raise ValueError(f"{platform} : nature {params.get('kind')!r} hors de {publish_kinds(adapter)}")
    props = adapter.options_schema(params.get("kind"))["properties"]
    found, _, required = _union(adapter)
    options = _unattended(adapter, found)
    yes_no = _yes_no(found, required)
    prefix = f"{platform}_"
    values = {name: _answer(params[prefix + name]) if name in yes_no else params[prefix + name]
              for name in props if name in options and prefix + name in params}
    return _kept(adapter, props, options, values, refuse=True)


def unattended_reused(platform: str, kind: str, reused: dict) -> dict:
    """Réglages repris d'une cible précédente ramenés à ce qu'une exécution automatique peut publier : valeur
    absente ou hors de `unattended_options` remplacée par la valeur permise par défaut, options que la restriction
    rend impossibles ou que leurs conditions masquent retirées. Nature hors de `publish_kinds` : options de toutes les
    natures de la brique (la cible sera refusée par `add_targets` ou par le contrôle de la brique)."""
    adapter = platforms.get(platform)
    found, _, _ = _union(adapter)
    props = adapter.options_schema(kind)["properties"] if kind in publish_kinds(adapter) else found
    return _kept(adapter, props, _unattended(adapter, found), dict(reused), refuse=False)


def producer(make: Callable[[Adapters], Iterable[Optional[b.Brick]]]) -> Callable[[Adapters], tuple[b.Brick, ...]]:
    """Inscrit au catalogue les briques que `make` tire de `platforms.ALL` (None : brique non produite)."""
    @functools.lru_cache(maxsize=8)
    def made(adapters: Adapters) -> tuple[b.Brick, ...]:
        return tuple(brick for brick in make(adapters) if brick is not None)

    b.producer(lambda: made(platforms.ALL))
    return made
