"""Photos envoyées pour les groupes cm (PUT /api/cm/groups/{id}/avatar), une par groupe : `<id>.<ext>`."""
from __future__ import annotations

from pathlib import Path

from src.services import cm_service as cm

TYPES = {"png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp"}


def directory() -> Path:
    """Sous-dossier du volume média : le ménage des fichiers orphelins ne regarde que les fichiers posés directement
    dans le volume."""
    d = cm.media_dir() / "groupes"
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def files(group_id: int) -> list[Path]:
    return [directory() / f"{group_id}.{ext}" for ext in TYPES]


def remove(group_id: int) -> None:
    for f in files(group_id):
        cm.unlink_quiet(str(f))
