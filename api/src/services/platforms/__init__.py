"""Registre des plateformes de Chapote CM.

    from src.services import platforms
    platforms.get("instagram").account_label     # « Compte Instagram »
    for a in platforms.ALL: ...                   # ordre : tiktok, youtube, instagram, threads, facebook
    platforms.NAMES                               # ("tiktok", "youtube", "instagram", "threads", "facebook")
    platform: platforms.PlatformName              # Literal pour FastAPI / Pydantic (mêmes 422 qu'avant)

L'ORDRE du registre est celui de l'ancien `cm_service.MODELS` et de `models.cm.PLATFORMS` : il fixe l'ordre de
tenant_accounts(), des relevés du planificateur (cm_jobs.sync_due, lots de 10), des clés JSON (/health, /config,
post_kinds…), des alias de l'assistant et des messages 422. Ne pas le changer.

Ajouter une plateforme : un module adaptateur ici (classe `Adapter`, sous-classe de `base.PlatformAdapter`),
ajouté à `_MODULES` ci-dessous, + une entrée dans le site (cm/), une dans l'app (mobile/) et une migration (table
du compte). Le test tests/test_platforms_registry.py vérifie que l'adaptateur est complet.

Lire les attributs de ce module par `platforms.ALL` / `platforms.NAMES` (pas `from platforms import ALL`) :
`register()` (tests) les remplace. `PlatformName` est figé à l'import (les routes FastAPI sont déclarées une fois).

Ce paquet n'importe ni cm_service, ni cm_jobs, ni cm_inbox, ni les routeurs au niveau module (cycles d'import).
"""
from __future__ import annotations

import contextlib
from typing import Iterator, Literal, Optional

from src.services.platforms import base
from src.services.platforms import facebook as _facebook
from src.services.platforms import instagram as _instagram
from src.services.platforms import threads as _threads
from src.services.platforms import tiktok as _tiktok
from src.services.platforms import youtube as _youtube
from src.services.platforms.base import KNOWN_KINDS, PlatformAdapter

__all__ = [
    "base", "ALL", "NAMES", "INBOX", "PlatformName", "PlatformAdapter", "UnknownPlatform",
    "get", "find", "by_model", "mapping", "labels", "kind_platforms", "register", "unregister", "registered",
]

# Ordre du registre (= ancien cm_service.MODELS).
_MODULES = (_tiktok, _youtube, _instagram, _threads, _facebook)

# TRANSITION (Phase 1 du refactoring) : les adaptateurs sont encore des squelettes, sans les méthodes abstraites.
# Tant que ce drapeau est vrai, un adaptateur incomplet est quand même instancié (marqué `_incomplete`) pour que
# le registre se charge ; tests/test_platforms_registry.py échoue tant qu'il en reste un. À passer à False (ou à
# supprimer avec `_instantiate`) dès que les cinq adaptateurs sont complets : un adaptateur incomplet doit alors
# empêcher l'application de démarrer.
_ALLOW_INCOMPLETE = True


class UnknownPlatform(KeyError, ValueError):
    """Nom de plateforme absent du registre (KeyError comme l'ancien `SERVICES[platform]`)."""


def _instantiate(cls: type) -> PlatformAdapter:
    missing = tuple(sorted(getattr(cls, "__abstractmethods__", ()) or ()))
    if missing and _ALLOW_INCOMPLETE:
        stub = type(cls.__name__, (cls,), {"__module__": cls.__module__, "_incomplete": missing})
        stub.__abstractmethods__ = frozenset()
        return stub()
    return cls()


def _adapter_of(module) -> PlatformAdapter:
    """Chaque module adaptateur expose sa classe sous le nom `Adapter` ; le registre en fait l'instance unique."""
    return _instantiate(module.Adapter)


_REGISTRY: dict[str, PlatformAdapter] = {}
for _m in _MODULES:
    _a = _adapter_of(_m)
    _REGISTRY[_a.name] = _a
del _m, _a

ALL: tuple[PlatformAdapter, ...] = tuple(_REGISTRY.values())
NAMES: tuple[str, ...] = tuple(_REGISTRY)
# Boîte de réception (cm_inbox.INBOX_MODELS) : plateformes à commentaires, dans l'ordre de `inbox_rank`
# (instagram, youtube, threads, facebook), différent de l'ordre du registre.
INBOX: tuple[PlatformAdapter, ...] = tuple(sorted((a for a in ALL if a.has_inbox), key=lambda a: a.inbox_rank))

# Literal["tiktok", "youtube", "instagram", "threads", "facebook"] : annotation de paramètre de route ou de champ
# Pydantic. typing.Literal[tuple] équivaut à Literal[a, b, …] : mêmes valeurs, même ordre, donc même schéma
# OpenAPI et même message 422 que l'ancien Literal écrit à la main.
PlatformName = Literal[NAMES]  # type: ignore[valid-type]


def _rebuild() -> None:
    global ALL, NAMES, INBOX
    ALL = tuple(_REGISTRY.values())
    NAMES = tuple(_REGISTRY)
    INBOX = tuple(sorted((a for a in ALL if a.has_inbox), key=lambda a: a.inbox_rank))


def get(name: str) -> PlatformAdapter:
    """Adaptateur de `name` ; lève UnknownPlatform (KeyError et ValueError) si la plateforme est inconnue."""
    try:
        return _REGISTRY[name]
    except (KeyError, TypeError):
        raise UnknownPlatform(name) from None


def find(name: Optional[str]) -> Optional[PlatformAdapter]:
    """Adaptateur de `name`, ou None (remplace `MODELS.get(platform)`, `PLATFORM_NAME.get(p, p)`…)."""
    try:
        return _REGISTRY.get(name)  # type: ignore[arg-type]
    except TypeError:
        return None


def by_model(model: type) -> PlatformAdapter:
    """Adaptateur dont `model` est la classe de compte ; UnknownPlatform sinon."""
    for a in ALL:
        if a.model is model:
            return a
    raise UnknownPlatform(getattr(model, "__name__", str(model)))


def mapping(attr: str, adapters=None) -> dict:
    """{nom: getattr(adaptateur, attr)} dans l'ordre du registre (ou de `adapters`). Sert aux ré-exports de
    compatibilité : MODELS = mapping("model"), ACCOUNT_LABEL = mapping("account_label"), EXT_KEY = mapping("ext_key"),
    LABEL (cm_access) = mapping("access_label"), PLATFORM_NAME = mapping("label"), SERVICES = mapping("service")."""
    return {a.name: getattr(a, attr) for a in (ALL if adapters is None else adapters)}


def labels() -> dict[str, str]:
    """{nom: « TikTok »…} dans l'ordre du registre."""
    return mapping("label")


def kind_platforms() -> dict[str, tuple[str, ...]]:
    """Équivalent de models.cm.KIND_PLATFORMS calculé depuis `kinds` : {nature: (plateformes…)}, natures dans
    l'ordre KNOWN_KINDS, plateformes dans l'ordre du registre."""
    return {k: tuple(a.name for a in ALL if k in a.kinds) for k in KNOWN_KINDS}


def register(adapter: PlatformAdapter, *, replace: bool = False) -> PlatformAdapter:
    """Ajoute un adaptateur (tests : plateforme factice), à la fin de l'ordre. Ne touche ni PlatformName ni
    les dictionnaires de compatibilité déjà construits (MODELS de cm_service…)."""
    if not isinstance(adapter, PlatformAdapter):
        raise TypeError("adaptateur attendu")
    if not adapter.name:
        raise ValueError("adaptateur sans nom")
    if adapter.name in _REGISTRY and not replace:
        raise ValueError(f"plateforme déjà enregistrée : {adapter.name}")
    _REGISTRY[adapter.name] = adapter
    _rebuild()
    return adapter


def unregister(name: str) -> None:
    _REGISTRY.pop(name, None)
    _rebuild()


@contextlib.contextmanager
def registered(adapter: PlatformAdapter) -> Iterator[PlatformAdapter]:
    """`with platforms.registered(FakeAdapter()):` : plateforme factice le temps d'un test."""
    previous = _REGISTRY.get(adapter.name)
    register(adapter, replace=True)
    try:
        yield adapter
    finally:
        if previous is None:
            unregister(adapter.name)
        else:
            _REGISTRY[adapter.name] = previous
            _rebuild()

