from __future__ import annotations

from src.cm.apps import admin, chain, clip, community, content, espace
from src.cm.apps.define import CmApp, resolve
from src.cm.core.feature import Feature

APPS: tuple[CmApp, ...] = (content.APP, community.APP, clip.APP, chain.APP, espace.APP, admin.APP)
BY_ID = {a.id: a for a in APPS}


def launcher_apps() -> tuple[CmApp, ...]:
    return tuple(a for a in APPS if a.kind == "app")


def routers() -> list:
    return [resolve(ref) for a in APPS for ref in a.routers]


def features() -> tuple[Feature, ...]:
    return tuple(f for a in APPS for f in a.features)


def jobs() -> list:
    return [resolve(ref) for a in APPS for ref in a.jobs]


def notif_kinds() -> tuple[str, ...]:
    return tuple(k for a in APPS for k in a.notif_kinds)


def model_modules() -> tuple[str, ...]:
    return tuple(m for a in APPS for m in a.model_modules)
