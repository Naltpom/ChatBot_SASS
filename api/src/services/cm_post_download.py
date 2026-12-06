"""Téléchargement en tâche de fond du fichier d'une publication créée depuis une URL (`cm_post_receive`).

Le fichier est écrit à la place de réception de la publication (`media_path`, en `.part`) par `safe_fetch.download`.
Le démarrage tente 3 essais sur une erreur que `safe_fetch` dit réessayable, et pas de nouvel essai après 30 s depuis
le premier départ : un essai n'est lancé que si son délai de connexion (`CONNECT_TIMEOUT_S`) tient dans ces 30 s.
Le dernier essai peut dépasser 30 s : une fois connecté, seuls le délai de chaque lecture et le budget du départ
(`DOWNLOAD_MAX_MIN` pour le premier, le temps que l'étape attend encore pour le second), pour tout le transfert, le
bornent.
`heartbeat_at` de la tentative en cours (`attempts`) avance pendant le transfert ; figé depuis `STALE`, la tâche de
fond est tenue pour arrêtée. À la fin, la ligne `CmPostDownload` de la même tentative passe à `done`, ou à `failed`
avec `reason_code` (`url_refused:<raison>`, `download_failed:<raison>`) et sans fichier laissé ; une erreur
inattendue compte comme `download_failed:unreachable`.
L'appelant termine ensuite la publication (`cm_post_receive.finish` ou `drop`).
"""
from __future__ import annotations

import asyncio
import logging
import time
from contextlib import suppress
from datetime import timedelta
from typing import Awaitable, Callable, Optional, Sequence

from sqlalchemy import select, update

from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.models.cm import POST_KIND_IMAGE, POST_KIND_STORY, POST_KIND_VIDEO, POST_RECEIVING, CmPost
from src.models.cm_post_download import CmPostDownload
from src.services import cm_service as cm
from src.services.background import spawn_background
from src.services.safe_fetch import (
    FetchError, FetchTimeout, HostNotFound, HttpError, RedirectRefused, ResponseRefused, Unreachable, UrlRefused,
    download,
)

logger = logging.getLogger(__name__)

DOWNLOAD_MAX_MIN = 15
START_ATTEMPTS = 3
RETRY_PAUSES_S = (1, 2)
START_BUDGET_S = 30
CONNECT_TIMEOUT_S = 8
HEARTBEAT_S = 30
STALE = timedelta(minutes=2)

# Beaucoup d'hébergements de fichiers servent une vidéo ou une image sans type précis.
_ANY_FILE = ("application/octet-stream", "binary/octet-stream")
_ACCEPT = {POST_KIND_VIDEO: ("video/",), POST_KIND_IMAGE: ("image/",), POST_KIND_STORY: ("video/", "image/")}

_URL_REASONS = ("scheme", "credentials", "url", "not_public")
_RESPONSE_REASONS = {"content_type": "url_refused:content_type", "content_encoding": "url_refused:content_encoding",
                     "too_large": "download_failed:too_large"}


def accept_for(kind: str) -> tuple[str, ...]:
    """Types de fichier admis pour une publication de nature `kind` (vidéo, image ou story)."""
    if kind not in _ACCEPT:
        raise ValueError(f"nature non téléchargeable : {kind}")
    return _ACCEPT[kind] + _ANY_FILE


def reason_code(error: FetchError) -> str:
    """Raison d'échec stable de l'étape pour une erreur de `safe_fetch.download`."""
    if isinstance(error, UrlRefused):
        return f"url_refused:{error.reason if error.reason in _URL_REASONS else 'url'}"
    if isinstance(error, HostNotFound):
        return "url_refused:unresolvable"
    if isinstance(error, RedirectRefused):
        return "url_refused:redirect"
    if isinstance(error, ResponseRefused):
        return _RESPONSE_REASONS.get(error.reason, "url_refused:content_type")
    if isinstance(error, HttpError):
        return f"download_failed:http_{error.status}"
    if isinstance(error, FetchTimeout):
        return "download_failed:timeout"
    if isinstance(error, Unreachable):
        return "download_failed:unreachable"
    if error.reason == "disk":
        return "download_failed:disk"
    return "download_failed:unreachable"


async def _fetch(url: str, dest: str, accept: Sequence[str], budget_s: float,
                 sleep: Callable[[float], Awaitable[None]], clock: Callable[[], float]) -> Optional[FetchError]:
    start = clock()
    error: Optional[FetchError] = None
    for attempt in range(START_ATTEMPTS):
        remaining = budget_s - (clock() - start)
        try:
            await download(url, dest, max_bytes=cm.max_upload_bytes(), accept=accept, timeout=remaining,
                           connect_timeout=CONNECT_TIMEOUT_S)
            return None
        except FetchError as e:
            error = e
        if attempt + 1 >= START_ATTEMPTS or not error.retryable:
            break
        pause = RETRY_PAUSES_S[attempt]
        if clock() - start + pause + CONNECT_TIMEOUT_S > START_BUDGET_S:
            break
        await sleep(pause)
    return error


async def _heartbeat(post_id: int, attempt: int, session_factory: Callable) -> None:
    while True:
        await asyncio.sleep(HEARTBEAT_S)
        try:
            async with session_factory() as db:
                await db.execute(update(CmPostDownload).where(
                    CmPostDownload.post_id == post_id, CmPostDownload.state == "running",
                    CmPostDownload.attempts == attempt).values(heartbeat_at=utcnow()))
                await db.commit()
        except Exception:
            logger.warning("cm : signe de vie du téléchargement de la publication %s non écrit", post_id,
                           exc_info=True)


async def _record(post_id: int, attempt: int, dest: str, error: Optional[FetchError],
                  session_factory: Callable) -> None:
    async with session_factory() as db:
        post = (await db.execute(select(CmPost).where(CmPost.id == post_id).with_for_update())).scalar_one_or_none()
        row = await db.get(CmPostDownload, post_id) if post is not None else None
        if post is None or row is None or post.status != POST_RECEIVING or post.media_path != dest:
            cm.unlink_quiet(dest)
            await db.rollback()
            return
        if row.attempts != attempt:
            # Le fichier est aussi celui de la tentative suivante : il lui appartient.
            await db.rollback()
            return
        if error is None:
            row.state, row.reason_code = "done", None
        else:
            cm.unlink_quiet(dest)
            row.state, row.reason_code = "failed", reason_code(error)
        row.heartbeat_at = utcnow()
        await db.commit()


async def run(post_id: int, url: str, accept: Sequence[str], attempt: int, *,
              budget_s: float = DOWNLOAD_MAX_MIN * 60, session_factory: Callable = AsyncSessionLocal,
              sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
              clock: Callable[[], float] = time.monotonic) -> None:
    """Télécharge `url` à la place de réception de la publication `post_id`, puis note le résultat si la ligne en
    est encore à la tentative `attempt` (`CmPostDownload.attempts` au départ). `budget_s` borne tout le transfert,
    en secondes. Une annulation de la tâche ne note rien : la ligne reste `running` et l'étape relance."""
    async with session_factory() as db:
        post = await db.get(CmPost, post_id)
        dest = post.media_path if post is not None and post.status == POST_RECEIVING else None
    if not dest:
        return
    beat = asyncio.create_task(_heartbeat(post_id, attempt, session_factory))
    try:
        error = await _fetch(url, dest, accept, budget_s, sleep, clock)
    except Exception as e:
        # Le message d'une exception imprévue peut citer l'URL, qui n'est jamais écrite.
        logger.error("cm : téléchargement de la publication %s en erreur inattendue (%s)", post_id, type(e).__name__)
        error = FetchError("erreur inattendue")
    finally:
        beat.cancel()
        with suppress(asyncio.CancelledError):
            await beat
    await _record(post_id, attempt, dest, error, session_factory)


def start(post_id: int, url: str, accept: Sequence[str], attempt: int,
          budget_s: float = DOWNLOAD_MAX_MIN * 60) -> None:
    """Lance le téléchargement en tâche de fond pour la tentative `attempt` (`CmPostDownload.attempts`), borné à
    `budget_s` secondes."""
    spawn_background(run(post_id, url, accept, attempt, budget_s=budget_s),
                     error_label=f"cm : téléchargement de la publication {post_id} en échec")
