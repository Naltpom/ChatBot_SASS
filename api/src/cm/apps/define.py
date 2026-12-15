from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Literal

from src.cm.core.feature import Feature


def resolve(ref: str):
    """« module:attribut » → l'objet. Les apps nomment leurs routeurs et tâches sans les importer : le registre est lu
    par features.py, que ces modules importent."""
    module, attr = ref.split(":")
    return getattr(importlib.import_module(module), attr)


@dataclass(frozen=True)
class CmApp:
    id: str
    kind: Literal["app", "zone"]
    routers: tuple[str, ...] = ()
    features: tuple[Feature, ...] = ()
    access: Literal["all", "cm_admins"] = "all"
    model_modules: tuple[str, ...] = ()
    jobs: tuple[str, ...] = ()
    notif_kinds: tuple[str, ...] = ()

    @property
    def access_feature(self) -> str | None:
        return next((f.key for f in self.features if f.kind == "access"), None)
