"""Zone temporaire des vidéos des comptes provisoires (parcours d'inscription, services/cm_provisional.py).

- Où : `<CM_MEDIA_DIR>/parcours/`, dans le même volume privé que les vidéos programmées (jamais servi par nginx,
  jamais sous UPLOAD_DIR). Fichiers en 0600, dossier en 0700.
- Place : CM_TEMP_POOL_GB pour TOUS les comptes provisoires ensemble (réservée à la création de la publication,
  avant l'envoi des octets, sous un verrou Postgres : deux départs simultanés ne dépassent jamais la place).
  Zone pleine : refus poli (507), la personne peut réessayer plus tard. Pour qu'une seule personne ne bloque pas
  les parcours de tous : une même adresse IP ne réserve pas plus de `ip_share()` (le quart de la zone, une vidéo
  au moins), et un envoi arrêté (vidéo pas entière, aucun morceau depuis STALE_AFTER) rend sa place (publication
  annulée).
- Une seule vidéo par compte provisoire, avec les limites habituelles (CM_MAX_UPLOAD_MB) ; en choisir une autre
  remplace la précédente.
- La vidéo est une `CmPost` ordinaire dont `media_path` est dans la zone : l'envoi par morceaux
  (PUT /api/cm/posts/{id}/parts/{n}) et la vérification du format (submit) sont ceux de toutes les publications.
- Finalisation : `move_to_media` sort la vidéo de la zone (vers CM_MEDIA_DIR, même volume : simple renommage) ;
  le rangement dans le Drive suit (cm_archive). Expiration : `discard`. Fichiers orphelins : `purge_orphans`.
"""
from __future__ import annotations

import logging
import os
import shutil
import time
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import and_, func, not_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import POST_CANCELLED, POST_RECEIVING, CmPost
from src.services import cm_service as cm

logger = logging.getLogger(__name__)

GB = 1024 ** 3
SUBDIR = "parcours"
_LOCK = 0x636D_7470        # pg_advisory_xact_lock : réservations de place une à la fois
ORPHAN_AFTER = 3600        # fichier sans publication depuis 1 h : supprimé
STALE_AFTER = timedelta(minutes=10)   # vidéo annoncée dont plus aucun morceau n'arrive : place rendue

FULL = ("L'espace d'essai est plein pour le moment. Réessayez dans un moment, ou créez votre compte sur "
        "cm.chapote.fr/inscription : vos vidéos iront alors directement dans votre Google Drive.")
IP_FULL = ("Trop de vidéos d'essai depuis cette connexion pour le moment. Réessayez dans un moment, ou créez votre "
           "compte sur cm.chapote.fr/inscription : vos vidéos iront alors directement dans votre Google Drive.")


def area() -> Path:
    p = Path(settings.CM_MEDIA_DIR) / SUBDIR
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def in_area(path: Optional[str]) -> bool:
    if not path:
        return False
    try:
        # Sans créer le dossier (appelé aussi par le ménage des vidéos publiées, cm_jobs.cleanup).
        return Path(path).resolve().parent == (Path(settings.CM_MEDIA_DIR) / SUBDIR).resolve()
    except OSError:
        return False


def pool_bytes() -> int:
    return max(0, settings.CM_TEMP_POOL_GB) * GB


def ip_share() -> int:
    """Place qu'une même adresse IP peut réserver : le quart de la zone, et toujours au moins une vidéo."""
    return max(pool_bytes() // 4, cm.max_upload_bytes())


def _in_area_cond():
    return CmPost.media_path.like(f"{area()}{os.sep}%")


def _stale_cond():
    """Envoi arrêté : vidéo pas entièrement reçue, aucun morceau depuis STALE_AFTER. (Une vidéo reçue mais pas encore
    programmée garde sa place : la personne connecte ses comptes.)"""
    return and_(CmPost.status == POST_RECEIVING, CmPost.received_bytes < CmPost.video_size,
                CmPost.updated_at < utcnow() - STALE_AFTER)


def _holding_cond():
    """Publications de la zone qui tiennent leur place : ni annulées, ni un envoi arrêté (rendu tout de suite,
    même avant que `release_stale` ne passe)."""
    return (_in_area_cond(), CmPost.status != POST_CANCELLED, not_(_stale_cond()))


async def used_bytes(db: AsyncSession) -> int:
    """Octets réservés dans la zone (vidéos annoncées, même pas encore reçues)."""
    return int((await db.execute(select(func.coalesce(func.sum(CmPost.video_size), 0)).where(
        *_holding_cond()))).scalar() or 0)


async def video_of(db: AsyncSession, user_id: int) -> Optional[CmPost]:
    """La vidéo (publication) d'un compte provisoire, ou None."""
    return (await db.execute(select(CmPost).where(CmPost.owner_user_id == user_id, CmPost.organization_id.is_(None),
                                                  CmPost.status != POST_CANCELLED)
                             .order_by(CmPost.id.desc()).limit(1))).scalar_one_or_none()


async def release_stale(db: AsyncSession) -> int:
    """Vidéos de la zone pas entièrement reçues, où plus rien n'arrive depuis STALE_AFTER : publication annulée, fichier
    supprimé, place rendue (l'envoi ne peut plus reprendre : il faut choisir la vidéo de nouveau). Pas de commit."""
    rows = (await db.execute(select(CmPost).where(_in_area_cond(), _stale_cond()))).scalars().all()
    for post in rows:
        post.status = POST_CANCELLED
        discard(post)
    if rows:
        await db.flush()
    return len(rows)


async def _used_by_ip(db: AsyncSession, ip_hash: str) -> int:
    from src.models.cm_journey import CmProvisional
    return int((await db.execute(select(func.coalesce(func.sum(CmPost.video_size), 0))
                                 .join(CmProvisional, CmProvisional.user_id == CmPost.owner_user_id)
                                 .where(*_holding_cond(), CmProvisional.ip_hash == ip_hash))).scalar() or 0)


async def reserve(db: AsyncSession, size: int, ip_hash: Optional[str] = None) -> Path:
    """Réserve `size` octets dans la zone et crée le fichier vide (.part, 0600). À appeler dans la transaction qui
    crée la publication : le verrou tient jusqu'à son commit. 413 trop gros, 507 zone pleine (ou part de cette
    adresse IP atteinte : `ip_hash`, celle du compte provisoire), 503 disque plein."""
    if size <= 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choisissez une vidéo.")
    if size > cm.max_upload_bytes():
        raise HTTPException(413, f"Vidéo trop volumineuse ({settings.CM_MAX_UPLOAD_MB} Mo maximum).")
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK})
    await release_stale(db)
    if await used_bytes(db) + size > pool_bytes():
        raise HTTPException(status.HTTP_507_INSUFFICIENT_STORAGE, {"code": "temp_full", "message": FULL})
    if ip_hash and await _used_by_ip(db, ip_hash) + size > ip_share():
        raise HTTPException(status.HTTP_507_INSUFFICIENT_STORAGE, {"code": "temp_ip_full", "message": IP_FULL})
    folder = area()
    if shutil.disk_usage(folder).free < size + cm.DISK_MARGIN:
        logger.error("cm : disque plein pour la zone temporaire (%s octets demandés)", size)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Envoi impossible pour le moment (capacité temporairement atteinte). Réessayez plus tard.")
    path = folder / f"{uuid.uuid4().hex}.part"
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    return path


def discard(post: CmPost) -> None:
    """Supprime la vidéo (et la couverture) d'une publication, où qu'elle soit. Pas de commit."""
    cm.remove_media(post)


def move_to_media(post: CmPost) -> None:
    """Finalisation : la vidéo quitte la zone temporaire pour le dossier des vidéos programmées. Pas de commit."""
    if not in_area(post.media_path):
        return
    dest = cm.media_dir() / Path(post.media_path).name
    try:
        os.replace(post.media_path, dest)
    except OSError:                              # autre volume (réglage inhabituel) : copie puis suppression
        shutil.move(post.media_path, dest)
    post.media_path = str(dest)


async def purge_orphans(db: AsyncSession) -> None:
    """Envois arrêtés (`release_stale`, committé), puis fichiers de la zone qui n'appartiennent plus à aucune
    publication (depuis 1 h) : supprimés."""
    if await release_stale(db):
        await db.commit()
    live = set((await db.execute(select(CmPost.media_path).where(_in_area_cond()))).scalars())
    now = time.time()
    for f in area().iterdir():
        try:
            if f.is_file() and str(f) not in live and now - f.stat().st_mtime > ORPHAN_AFTER:
                f.unlink(missing_ok=True)
        except OSError:
            pass
