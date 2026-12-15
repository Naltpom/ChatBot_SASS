from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

# Contrôlé par api/tests/cm/core/test_registry.py : mêmes id que src/cm/apps/registry.py (kind « app »).
APPS = ("content", "community", "clip", "chain")
ACCESS = "access"
FEATURE = "feature"


@dataclass(frozen=True)
class Feature:
    key: str
    label: str
    description: str
    auto_text: str                       # la règle automatique, en clair
    auto: Callable[[object], bool]       # la règle automatique (personne -> oui/non)
    group: Optional[str] = None
    label_en: Optional[str] = None
    description_en: Optional[str] = None
    app: str = field(kw_only=True)
    kind: str = field(default=FEATURE, kw_only=True)

    def __post_init__(self) -> None:
        if self.app not in APPS or self.kind not in (ACCESS, FEATURE):
            raise ValueError(f"fonctionnalité {self.key!r} : app {self.app!r} ou nature {self.kind!r} inconnue")


def everyone(user) -> bool:
    return True


def nobody(user) -> bool:
    return False


def cm_admin(user) -> bool:
    from src.services import memberships
    return memberships.is_admin(user, "cm")


def staff(user) -> bool:
    from src.cm.core import launch as cm_launch
    return cm_launch.is_staff(user)
