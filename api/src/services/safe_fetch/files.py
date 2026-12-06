"""Telechargement d'un fichier distant ecrit en flux sur le disque."""
import asyncio
import errno
import os
import tempfile
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence, Union

import httpx

from .address import _check_download_url
from .errors import FetchError, FetchTimeout, HttpError, RedirectRefused, ResponseRefused
from .fetch import _pinned_stream


DOWNLOAD_TOTAL_S = 300.0


@dataclass(frozen=True)
class Downloaded:
    size: int
    content_type: str


def _accepted(content_type: str, accept: Sequence[str]) -> bool:
    return bool(content_type) and any(
        content_type.startswith(a.lower()) if a.endswith("/") else content_type == a.lower() for a in accept)


def _checked_download(resp: httpx.Response, max_bytes: int, accept: Sequence[str]) -> str:
    if 300 <= resp.status_code < 400:
        raise RedirectRefused("Redirection refusée par sécurité")
    if resp.status_code != 200:
        raise HttpError(resp.status_code)
    if resp.headers.get("content-encoding", "").strip().lower() not in ("", "identity"):
        raise ResponseRefused("Encodage de contenu refusé", reason="content_encoding")
    content_type = resp.headers.get("content-type", "").split(";")[0].strip().lower()
    if not _accepted(content_type, accept):
        raise ResponseRefused("Type de fichier refusé", reason="content_type")
    length = resp.headers.get("content-length", "").strip()
    if length.isdigit() and int(length) > max_bytes:
        raise ResponseRefused("Fichier trop volumineux", reason="too_large")
    return content_type


@contextmanager
def _disk_errors():
    try:
        yield
    except OSError as exc:
        raise FetchError("Écriture du fichier impossible", reason="disk",
                         retryable=exc.errno == errno.ENOSPC) from exc


async def download(url: str, dest: Union[str, os.PathLike], max_bytes: int, accept: Sequence[str], *,
                   timeout: float = DOWNLOAD_TOTAL_S, connect_timeout: float = 10,
                   read_timeout: float = 30) -> Downloaded:
    """GET d'un fichier distant ecrit en flux dans `dest`, rend `Downloaded(size, content_type)`.

    `accept` : types admis, un element finissant par `/` est un prefixe (`"video/"`), sinon un type exact
    (`"application/pdf"`), compare au `Content-Type` sans ses parametres. `timeout` borne tout le
    telechargement, `connect_timeout` et `read_timeout` chaque connexion et chaque lecture.
    Un `Content-Encoding` autre que `identity` est refuse et le corps est lu brut : aucun decodeur ne tourne.
    Ecrit dans un fichier temporaire (0600) du dossier de `dest`, synchronise sur le disque puis renomme en `dest`
    seulement en cas de succes : en cas d'erreur, rien ne reste sur le disque. Leve TypeError si `accept` est une
    chaine, UrlRefused (`scheme`, `credentials`, `url`, `not_public` avant toute connexion), HostNotFound,
    RedirectRefused (3xx, corps non lu), HttpError, ResponseRefused (`content_type`, `content_encoding`,
    `too_large`), FetchTimeout, Unreachable ou FetchError `disk` (ecriture impossible, reessayable si disque plein)."""
    if isinstance(accept, str):
        raise TypeError("accept doit être une suite de types, pas une chaîne")
    _check_download_url(url)
    target = Path(dest)
    tmp: Optional[str] = None
    try:
        async with asyncio.timeout(timeout):
            async with _pinned_stream(
                "GET", url, headers={"User-Agent": "Chapote/1.0", "Accept-Encoding": "identity"},
                timeout=httpx.Timeout(read_timeout, connect=connect_timeout),
            ) as resp:
                content_type = _checked_download(resp, max_bytes, accept)
                size = 0
                with _disk_errors():
                    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".part")
                    with os.fdopen(fd, "wb") as out:
                        async for chunk in resp.aiter_raw():
                            size += len(chunk)
                            if size > max_bytes:
                                raise ResponseRefused("Fichier trop volumineux", reason="too_large")
                            out.write(chunk)
                        out.flush()
                        os.fsync(out.fileno())
        with _disk_errors():
            os.replace(tmp, target)
        tmp = None
    except TimeoutError:
        raise FetchTimeout("délai dépassé")
    finally:
        if tmp is not None:
            with suppress(FileNotFoundError):
                os.unlink(tmp)
    return Downloaded(size, content_type)
