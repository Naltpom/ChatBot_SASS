"""Code commun aux briques tirées du registre des plateformes (`content`, `community`). Ignoré par
`cm_bricks.discover()` (nom en `_`).

Les briques sont relues à chaque `catalog()` : une plateforme ajoutée ou retirée de `platforms.ALL` (tests :
`platforms.registered`) change aussitôt les énumérations. Pour un même registre, ce sont les mêmes objets (le contrôle
des clés en double compare les briques par identité). Une brique qu'aucune plateforme n'offre n'est pas produite.
Déclarées sans `run` : `available` rend faux.
"""
from __future__ import annotations

import functools
from typing import Callable, Iterable, Optional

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


def producer(make: Callable[[Adapters], Iterable[Optional[b.Brick]]]) -> Callable[[Adapters], tuple[b.Brick, ...]]:
    """Inscrit au catalogue les briques que `make` tire de `platforms.ALL` (None : brique non produite)."""
    @functools.lru_cache(maxsize=8)
    def made(adapters: Adapters) -> tuple[b.Brick, ...]:
        return tuple(brick for brick in make(adapters) if brick is not None)

    b.producer(lambda: made(platforms.ALL))
    return made
