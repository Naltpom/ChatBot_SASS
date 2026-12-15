import asyncio
import logging
import re
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from fastapi import status
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.models import youtube as yt_models
from src.models.cm import (
    T_DISPATCHING,
    T_DRAFT,
    T_FAILED,
    T_PAUSED,
    T_PUBLISHED,
    T_PUBLISHING,
    T_SCHEDULED,
    CmPost,
    CmTarget,
)
from src.models.youtube import (
    CAPTION_FAILED,
    CAPTION_PENDING,
    CAPTION_SENT,
    YouTubeAccount,
    YouTubeCaption,
    YouTubePost,
)
from src.services import cm_service as cm
from src.services import youtube_service as yt
from src.services import youtube_target
from src.services.rate_limit import RateLimiter
from src.cm.platforms.base import bad

logger = logging.getLogger(__name__)

RETRY_EVERY = timedelta(minutes=30)
VIEW_WINDOW = timedelta(days=30)
BATCH = 50
TOO_HEAVY = "Sous-titres trop lourds (2 Mo au plus)."
NO_TIMING = "Sous-titres refusés : fichier .srt ou .vtt sans horodatage."
YOUTUBE_ONLY = "Les sous-titres ne s'ajoutent qu'à une publication YouTube."
CLOSED = "Cette publication n'accepte plus de sous-titres."
RECONNECT = "YouTube : reconnectez la chaîne pour ajouter ou retirer des sous-titres."
NOT_FOUND = "Sous-titres introuvables."
FILE_LOST = "Fichier de sous-titres introuvable : ajoutez-le de nouveau."
BAD_LANGUAGE = "YouTube : langue invalide (code comme « fr », « en » ou « pt-BR »)."
# Ligne de temps d'un .srt (00:00:01,000 --> …) ou d'un .vtt (00:01.000 --> …, heures facultatives).
_TIMING = re.compile(rb"(?:\d+:)?\d{2}:\d{2}[.,]\d{3}[ \t]*-->")
_OPEN = (T_DRAFT, T_SCHEDULED, T_PAUSED, T_DISPATCHING, T_PUBLISHING, T_FAILED, T_PUBLISHED)
_SENDABLE = (T_SCHEDULED, T_DISPATCHING, T_PUBLISHING, T_PUBLISHED)
_daily_sends = RateLimiter("rl:ytcaptions:", settings.YOUTUBE_CAPTIONS_DAILY_MAX, 26 * 3600)
_TRANSIENT = ("quotaExceeded", "rateLimitExceeded", "userRateLimitExceeded", "backendError")


async def read_limited(chunks: AsyncIterator[bytes]) -> bytes:
    """Corps de la requête, refusé dès qu'il dépasse `yt.CAPTION_MAX_BYTES`."""
    data = bytearray()
    async for chunk in chunks:
        data += chunk
        if len(data) > yt.CAPTION_MAX_BYTES:
            raise bad(TOO_HEAVY)
    return bytes(data)


def _extension(data: bytes) -> str:
    return "vtt" if data.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"WEBVTT") else "srt"


def _view(rows: list[YouTubeCaption]) -> list[dict]:
    return [{"language": c.language, "name": c.name, "state": c.status, **({"error": c.error} if c.error else {})}
            for c in sorted(rows, key=lambda c: c.language)]


def _show(t: CmTarget, rows: list[YouTubeCaption]) -> None:
    """État des sous-titres dans `options.youtube_upload.captions` ; les autres clés de l'avancement sont gardées."""
    options = dict(t.options or {})
    upload = {k: v for k, v in (options.get(yt.UPLOAD_OPTION) or {}).items() if k != "captions"}
    if rows:
        upload["captions"] = _view(rows)
    if upload:
        options[yt.UPLOAD_OPTION] = upload
    else:
        options.pop(yt.UPLOAD_OPTION, None)
    if options != (t.options or {}):
        t.options = options


async def _rows(db: AsyncSession, target_id: int) -> list[YouTubeCaption]:
    return list((await db.execute(select(YouTubeCaption).where(YouTubeCaption.target_id == target_id))).scalars())


def _check_target(t: CmTarget, acc: YouTubeAccount) -> None:
    if t.platform != "youtube":
        raise bad(YOUTUBE_ONLY)
    if t.status not in _OPEN or (t.status == T_PUBLISHED and t.youtube_post_id is None):
        raise bad(CLOSED, status.HTTP_409_CONFLICT)
    if not yt.has_scope(acc, yt.SCOPE_FORCE_SSL):
        raise bad(RECONNECT, status.HTTP_409_CONFLICT)


async def put(db: AsyncSession, t: CmTarget, acc: YouTubeAccount, language: str, name: Optional[str],
              data: bytes) -> None:
    """Fichier de sous-titres de la langue gardé (pas de commit) ; envoyé par `sync`."""
    _check_target(t, acc)
    language = (language or "").strip()
    if not cm.LANG.match(language):
        raise bad(BAD_LANGUAGE)
    if len(data) > yt.CAPTION_MAX_BYTES:
        raise bad(TOO_HEAVY)
    if not _TIMING.search(data):
        raise bad(NO_TIMING)
    path = cm.media_dir() / f"caption-{uuid.uuid4().hex}.{_extension(data)}"
    await asyncio.to_thread(path.write_bytes, data)
    row = (await db.execute(select(YouTubeCaption).where(
        YouTubeCaption.target_id == t.id, YouTubeCaption.language == language).with_for_update())).scalar_one_or_none()
    if row is None:
        row = YouTubeCaption(target_id=t.id, language=language)
        db.add(row)
    else:
        cm.unlink_quiet(row.path)
    row.name = (name or "").strip()[:yt.CAPTION_NAME_MAX] or None
    row.path, row.status, row.error = str(path), CAPTION_PENDING, None
    await db.flush()
    _show(t, await _rows(db, t.id))


async def remove(db: AsyncSession, t: CmTarget, acc: YouTubeAccount, language: str) -> None:
    """Sous-titres de la langue retirés (pas de commit) : supprimés chez YouTube d'abord s'ils y sont."""
    if t.platform != "youtube":
        raise bad(YOUTUBE_ONLY)
    row = (await db.execute(select(YouTubeCaption).where(
        YouTubeCaption.target_id == t.id, YouTubeCaption.language == language).with_for_update())).scalar_one_or_none()
    if row is None:
        raise bad(NOT_FOUND, status.HTTP_404_NOT_FOUND)
    if row.caption_id:
        if not yt.has_scope(acc, yt.SCOPE_FORCE_SSL):
            raise bad(RECONNECT, status.HTTP_409_CONFLICT)
        try:
            await yt.captions_delete(await yt.valid_access_token(db, acc), row.caption_id)
        except yt.ReconnectRequired:
            raise bad(RECONNECT, status.HTTP_409_CONFLICT) from None
        except yt.YouTubeError as e:
            logger.warning("YouTube : sous-titres de la cible %s pas supprimés (%s, HTTP %s)", t.id, e.code,
                           e.http_status)
            raise bad(e.describe(), status.HTTP_502_BAD_GATEWAY) from None
    cm.unlink_quiet(row.path)
    await db.delete(row)
    await db.flush()
    _show(t, await _rows(db, t.id))


async def _send(db: AsyncSession, c: YouTubeCaption, yp: YouTubePost, now: datetime) -> None:
    """Une piste envoyée à la vidéo `yp` : mise à jour si elle y est déjà, sinon ajoutée."""
    update = c.caption_id is not None and c.video_id == yp.video_id
    c.video_id, c.updated_at = yp.video_id, now
    acc = await db.get(YouTubeAccount, yp.youtube_account_id)
    if acc is None or not yt.has_scope(acc, yt.SCOPE_FORCE_SSL):
        c.status, c.error = CAPTION_PENDING, RECONNECT
        return
    try:
        data = await asyncio.to_thread(Path(c.path).read_bytes)
        token = await yt.valid_access_token(db, acc)
        if update:
            try:
                await yt.captions_update(token, c.caption_id, data)
            except yt.YouTubeError as e:
                if e.http_status != 404:
                    raise
                update = False
        if not update:
            c.caption_id = await yt.captions_insert(token, yp.video_id, c.language, c.name or c.language, data)
    except OSError:
        c.status, c.error = CAPTION_FAILED, FILE_LOST
    except yt.ReconnectRequired:
        c.status, c.error = CAPTION_PENDING, RECONNECT
    except yt.YouTubeError as e:
        logger.warning("YouTube : sous-titres %s de la cible %s pas envoyés (%s, HTTP %s)", c.language, c.target_id,
                       e.code, e.http_status)
        if e.code == "quotaExceeded":
            await yt.note_quota_exhausted()
        transient = e.code in _TRANSIENT or (e.http_status or 0) >= 500
        c.status, c.error = (CAPTION_PENDING if transient else CAPTION_FAILED), e.describe()
    else:
        c.status, c.error = CAPTION_SENT, None


async def _views(db: AsyncSession, now: datetime) -> None:
    """État remis dans les options des cibles récentes qui l'ont perdu (avancement retiré après un échec)."""
    rows = (await db.execute(
        select(YouTubeCaption, CmTarget).join(CmTarget, CmTarget.id == YouTubeCaption.target_id)
        .where(CmTarget.updated_at >= now - VIEW_WINDOW)
    )).all()
    by_target: dict[int, tuple[CmTarget, list]] = {}
    for c, t in rows:
        by_target.setdefault(t.id, (t, []))[1].append(c)
    for t, captions in by_target.values():
        if ((t.options or {}).get(yt.UPLOAD_OPTION) or {}).get("captions") != _view(captions):
            _show(t, captions)
    await db.commit()


async def sync(db: AsyncSession, now: datetime) -> None:
    await _send_due(db, now)
    await _views(db, now)


async def _send_due(db: AsyncSession, now: datetime) -> None:
    """Pistes à envoyer, `settings.YOUTUBE_CAPTIONS_DAILY_MAX` par jour du quota au plus ; plus rien une fois le
    quota épuisé : les suivantes attendent le jour suivant au lieu d'être refusées une à une."""
    ids = (await db.execute(
        select(YouTubeCaption.id).join(CmTarget, CmTarget.id == YouTubeCaption.target_id)
        .join(YouTubePost, YouTubePost.id == CmTarget.youtube_post_id)
        .where(CmTarget.platform == "youtube", CmTarget.status.in_(_SENDABLE), YouTubeCaption.path.is_not(None),
               YouTubePost.video_id.is_not(None), YouTubePost.status != yt_models.POST_FAILED,
               or_(YouTubePost.upload_status.is_(None), YouTubePost.upload_status != "deleted"),
               or_(YouTubeCaption.video_id.is_distinct_from(YouTubePost.video_id),
                   and_(YouTubeCaption.status == CAPTION_PENDING,
                        or_(YouTubeCaption.error.is_(None), YouTubeCaption.updated_at <= now - RETRY_EVERY))))
        .order_by(YouTubeCaption.id).limit(BATCH)
    )).scalars().all()
    for caption_id in ids:
        if await yt.quota_exhausted() or not await _daily_sends.check(yt.quota_day(now)):
            return
        try:
            c = await db.get(YouTubeCaption, caption_id)
            t = await db.get(CmTarget, c.target_id)
            await _send(db, c, await db.get(YouTubePost, t.youtube_post_id), now)
            await db.flush()
            _show(t, await _rows(db, t.id))
            await youtube_target.keep_options(db, t)
            await db.commit()
        except Exception:
            logger.exception("YouTube : sous-titres %s en échec", caption_id)
            await db.rollback()


async def live_paths(db: AsyncSession) -> set[str]:
    """Fichiers de sous-titres à garder (voir l'en-tête du module)."""
    return set((await db.execute(
        select(YouTubeCaption.path).join(CmTarget, CmTarget.id == YouTubeCaption.target_id)
        .join(CmPost, CmPost.id == CmTarget.post_id)
        .where(YouTubeCaption.path.is_not(None),
               or_(CmPost.media_path.is_not(None),
                   and_(CmTarget.status == T_PUBLISHED, YouTubeCaption.status != CAPTION_SENT)))
    )).scalars())
