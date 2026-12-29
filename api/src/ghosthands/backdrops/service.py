"""Fond dessiné d'un morceau du catalogue ou d'une publication qui n'a pas de fond à elle : rendu au premier appel, puis
gardé sur disque. `VERSION` change le nom des fichiers et l'URL quand le dessin change."""
import os
import zlib
from pathlib import Path
from typing import Literal, Optional

from src.core.config import settings
from src.ghosthands.backdrops import art

VERSION = 1
Kind = Literal["sheet", "post"]
DECORS = ("winter", "haunted", "candy", "canyon", "jungle", "reef", "neon", "volcano", "space", "lac", "sakura")
CHOICES = {"basic", "photo", *DECORS}


def feed_look(snapshot: dict) -> tuple[str, Optional[str]]:
    """Fond d'une publication dans le feed : `photo`, `basic` ou `ride` avec son décor (aucun = décor tiré par l'app).
    Choisi par un créateur, il est figé à l'envoi ; une publication plus ancienne que ce choix garde sa photo."""
    choice = snapshot.get("backdrop")
    if choice is None:
        choice = "photo" if snapshot.get("background") else "auto"
    if choice == "photo" and not snapshot.get("background"):
        choice = "auto"
    if choice in ("photo", "basic"):
        return choice, None
    return "ride", choice if choice in DECORS else None


def url_of(kind: Kind, item_id: int) -> str:
    return f"/api/music/app/backdrops/{kind}/{item_id}.jpg?v={VERSION}"


def path_of(kind: Kind, item_id: int, title: str, instrument: Optional[str]) -> Path:
    """Le fichier existe à la sortie : il est écrit sous un nom provisoire puis renommé, deux appels simultanés ne
    laissent jamais une image à moitié écrite."""
    folder = Path(settings.MUSIC_DIR) / "gh-backdrops"
    path = folder / f"{kind}-{item_id}-v{VERSION}.jpg"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_bytes(art.render(zlib.crc32(f"{title}|{item_id}".encode()), art.scene_of(instrument)))
        tmp.replace(path)
    return path
