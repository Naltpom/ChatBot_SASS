"""Miniature d'une vidéo longue YouTube (`yt_options.is_long`) envoyée par cm : la couverture du post
(PUT /posts/{id}/cover).

`thumbnail(db, t, post, yp)` (suivi de la cible, report avant et après la sortie) : posée par `thumbnails.set` dès que
YouTube a l'id de la vidéo (envoyée à l'avance comme à l'heure), reposée si la couverture est plus récente que
`thumbnail_set_at`. Pas de miniature pour un Short. Refus de YouTube (chaîne non vérifiée) ou couverture illisible :
notice, sauf si la cible en a déjà une autre, la vidéo continue ; erreur passagère : retentée après `RETRY_EVERY`
(`options.youtube_upload.thumbnail_retry_at`).
"""
import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models import youtube as yt_models
from src.models.cm import CmPost, CmTarget
from src.models.cm_media import CmMediaObject
from src.models.youtube import YouTubeAccount, YouTubePost
from src.services import cm_diffusion
from src.services import cm_media_store as store
from src.services import cm_service as cm
from src.services import youtube_service as yt
from src.services.platforms import youtube_options as yt_options

logger = logging.getLogger(__name__)

RETRY_EVERY = timedelta(minutes=30)
RETRY_KEY = "thumbnail_retry_at"
THUMB_REFUSED = ("YouTube a refusé la miniature personnalisée (chaîne à vérifier sur youtube.com/verify) : la vidéo "
                 "garde celle choisie par YouTube.")
_REFUSALS = (400, 403, 413)


def _waiting(t: CmTarget) -> bool:
    retry_at = ((t.options or {}).get(yt.UPLOAD_OPTION) or {}).get(RETRY_KEY)
    return bool(retry_at) and datetime.fromisoformat(retry_at.rstrip("Z")) > utcnow()


async def _cover_time(db: AsyncSession, path: str) -> Optional[datetime]:
    """Heure du fichier de couverture (objet du magasin de médias : son rangement), comparée à `thumbnail_set_at`."""
    key = store.key_of(path)
    if key is None:
        stamp = os.path.getmtime(path)
        return datetime.fromtimestamp(stamp, timezone.utc).replace(tzinfo=None)
    return (await db.execute(select(CmMediaObject.created_at).where(CmMediaObject.key == key))).scalar_one_or_none()


def _refused(t: CmTarget, yp: YouTubePost) -> None:
    yp.thumbnail_status = "refused"
    if not t.notice:
        t.notice = THUMB_REFUSED


def pending(t: CmTarget) -> bool:
    """Miniature à reposer plus tard (erreur passagère de YouTube)."""
    return _waiting(t)


async def thumbnail(db: AsyncSession, t: CmTarget, post: Optional[CmPost], yp: YouTubePost) -> None:
    """Couverture posée en miniature d'une vidéo longue dont YouTube a l'id (pas de commit). Une miniature déjà posée
    ou refusée n'est reposée que si la couverture est plus récente."""
    if (post is None or not yp.video_id or yp.status == yt_models.POST_FAILED or not cm.has_file(post.cover_path)
            or not yt_options.is_long(t.options, post.duration_sec) or _waiting(t)):
        return
    changed = await _cover_time(db, post.cover_path)
    if yp.thumbnail_set_at is not None and (changed is None or changed <= yp.thumbnail_set_at):
        return
    acc = await db.get(YouTubeAccount, yp.youtube_account_id)
    if acc is None:
        return
    try:
        async with cm.local_file(post.cover_path) as local:
            data = await asyncio.to_thread(Path(local).read_bytes)
        await yt.set_thumbnail(await yt.valid_access_token(db, acc), yp.video_id, data)
    except yt.ReconnectRequired:
        return
    except yt.YouTubeError as e:
        if e.http_status not in _REFUSALS:
            logger.warning("YouTube : miniature du post %s pas posée (%s, HTTP %s)", yp.id, e.code, e.http_status)
            upload = {**((t.options or {}).get(yt.UPLOAD_OPTION) or {}),
                      RETRY_KEY: cm_diffusion.iso(utcnow() + RETRY_EVERY)}
            t.options = {**(t.options or {}), yt.UPLOAD_OPTION: upload}
            return
        _refused(t, yp)
    except (OSError, ValueError):
        logger.warning("YouTube : couverture du post %s illisible pour la miniature", yp.id)
        _refused(t, yp)
    else:
        yp.thumbnail_status = "set"
        if t.notice == THUMB_REFUSED:
            t.notice = None
    yp.thumbnail_set_at = utcnow()
