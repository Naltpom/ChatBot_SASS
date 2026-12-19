"""Vidéo TikTok avec la couverture importée, préparée à la demande pour la fiche : la fusion réencode toute la vidéo,
trop long pour une seule requête ; la page redemande jusqu'à ce que le fichier soit prêt. Le ménage des fichiers
orphelins (cm_jobs) l'efface au bout d'une heure."""
import asyncio
import hashlib
import logging
import os
import time
from pathlib import Path
from typing import Optional

from src.cm.platforms import tiktok_cover
from src.models.cm import CmPost
from src.services import cm_service as cm
from src.services.background import spawn_background

logger = logging.getLogger(__name__)

PREFIX = "tiktok-cover-"
STALE_PART_S = tiktok_cover.MERGE_TIMEOUT_S + 60
# Une fusion à la fois par processus : elle prend tout un cœur pendant de longues secondes.
_one_at_a_time = asyncio.Semaphore(1)


def _key(post: CmPost) -> str:
    return hashlib.sha256(f"{post.media_path}\0{post.cover_path}".encode()).hexdigest()[:16]


def path_of(post: CmPost) -> Path:
    return cm.media_dir() / f"{PREFIX}{post.id}-{_key(post)}.mp4"


def ready_file(post: CmPost) -> Optional[str]:
    p = path_of(post)
    return str(p) if p.exists() else None


def _sweep(post: CmPost, keep: Path) -> None:
    """Efface les vidéos de cette publication préparées avec une autre vidéo ou une autre image."""
    for f in cm.media_dir().glob(f"{PREFIX}{post.id}-*.mp4"):
        if f != keep:
            f.unlink(missing_ok=True)


async def _render(media: str, cover: str, final: Path, part: Path) -> None:
    try:
        async with _one_at_a_time:
            await tiktok_cover.render(media, cover, str(part))
        os.replace(part, final)
    except tiktok_cover.CoverMergeError as e:
        logger.warning("cm : vidéo TikTok avec couverture non préparée (%s)", e)
    finally:
        cm.unlink_quiet(str(part))


def start(post: CmPost) -> bool:
    """True si la vidéo est prête ; sinon sa préparation est lancée (une seule à la fois pour une publication)."""
    final = path_of(post)
    if final.exists():
        return True
    part = final.with_suffix(".part")
    try:
        if time.time() - part.stat().st_mtime < STALE_PART_S:
            return False
    except FileNotFoundError:
        pass
    _sweep(post, final)
    part.touch()
    spawn_background(_render(post.media_path, post.cover_path, final, part),
                     error_label="cm : préparation de la vidéo TikTok avec couverture")
    return False
