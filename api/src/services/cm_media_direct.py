"""Envoi direct des médias de cm dans le bucket et lecture par plages : les fichiers ne passent pas par le disque du
serveur.

- Envoi direct (`create_upload`, CM_MEDIA_STORE=s3 et CM_DIRECT_UPLOAD) : le client dépose le fichier dans le bucket
  par un envoi multipart S3, avec des liens présignés part par part ; clé, type et taille de chaque part imposés par
  l'API (Content-Length signé dans le lien). La complétion lit les parts chez S3 (ListParts) : le client n'envoie pas
  les ETag. Une ligne `cm_media_uploads` suit l'envoi ; un envoi multipart créé sans ligne commitée est effacé par la
  règle de cycle de vie du bucket (envois inachevés).
- `open_range` : objet du magasin lu comme un fichier (seek, read), chaque lecture ne demandant au stockage que les
  octets voulus.
- Les journaux ne contiennent ni clé d'accès, ni lien présigné, ni clé d'objet, ni identifiant d'envoi.
"""
import asyncio
import io
import logging
from collections.abc import Awaitable, Callable
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm_media import UPLOAD_ABORTED, UPLOAD_COMPLETED, UPLOAD_PENDING, CmMediaUpload
from src.services.cm_media_store import MediaBackend, S3Backend, backend, object_key

logger = logging.getLogger(__name__)

MIB = 1024 ** 2
# Envoi multipart S3 : 10 000 parts au plus ; 16 Mio au moins par part pour limiter le nombre de liens à demander.
DIRECT_MIN_PART = 16 * MIB
DIRECT_MAX_PARTS = 10_000
PART_URL_TTL_SECONDS = 3600
PART_URLS_PER_BATCH = 100
RANGE_BUFFER = 256 * 1024


class IncompleteUpload(Exception):
    """Parts déposées dans le bucket différentes de celles annoncées (part manquante ou taille totale autre)."""

    def __init__(self, received_parts: int, received_bytes: int):
        super().__init__(f"{received_parts} parts, {received_bytes} octets reçus")
        self.received_parts = received_parts
        self.received_bytes = received_bytes


class RangeReader(io.RawIOBase):
    """Objet du magasin lu par plages : chaque `readinto` ne demande au stockage que les octets voulus."""

    def __init__(self, store: MediaBackend, key: str, size: int):
        super().__init__()
        self._store = store
        self._key = key
        self.size = size
        self._pos = 0
        self.bytes_fetched = 0
        self.requests = 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self._pos, io.SEEK_END: self.size}[whence]
        if base + offset < 0:
            raise ValueError("position négative")
        self._pos = base + offset
        return self._pos

    def readinto(self, buffer: Any) -> int:
        wanted = min(len(buffer), self.size - self._pos)
        if wanted <= 0:
            return 0
        view = memoryview(buffer).cast("B")
        got = 0
        self.requests += 1
        for block in self._store.iter_bytes(self._key, start=self._pos, end=self._pos + wanted - 1):
            block = block[:wanted - got]
            view[got:got + len(block)] = block
            got += len(block)
            if got >= wanted:
                break
        self._pos += got
        self.bytes_fetched += got
        return got


def open_range(key: str, size: Optional[int] = None, buffer_size: int = RANGE_BUFFER) -> io.BufferedReader:
    """Objet du magasin ouvert en lecture comme un fichier (seek, tell, read), avec un tampon de `buffer_size`
    octets ; `size` connue évite un HEAD. Le lecteur brut (`.raw`) compte les octets et les requêtes."""
    store = backend()
    if size is None:
        size = store.head(key)
        if size is None:
            raise FileNotFoundError("objet absent du magasin")
    return io.BufferedReader(RangeReader(store, key, size), buffer_size)


def direct_upload_enabled() -> bool:
    return settings.CM_MEDIA_STORE == "s3" and settings.CM_DIRECT_UPLOAD


def direct_max_bytes() -> int:
    return settings.CM_DIRECT_MAX_UPLOAD_MB * MIB


def part_size_for(size: int) -> int:
    """Taille d'une part : de quoi tenir en DIRECT_MAX_PARTS parts, arrondie au Mio, DIRECT_MIN_PART au moins."""
    per_part = -(-size // DIRECT_MAX_PARTS)
    return max(DIRECT_MIN_PART, -(-per_part // MIB) * MIB)


def _unavailable() -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, {
        "code": "direct_upload_unavailable",
        "message": "Envoi direct indisponible : le fichier passe par le serveur de cm."})


def _s3() -> S3Backend:
    """Backend S3, sans regarder CM_DIRECT_UPLOAD : un envoi ouvert se termine même si l'interrupteur est éteint
    entre-temps."""
    store = backend()
    if not isinstance(store, S3Backend):
        raise _unavailable()
    return store


async def create_upload(db: AsyncSession, *, org_id: Optional[int], owner_id: Optional[int],
                        post_id: Optional[int], ext: str, mime: Optional[str], size: int,
                        check_space: Callable[[int], Awaitable[None]], role: str = "main") -> CmMediaUpload:
    """Ouvre l'envoi direct d'un fichier de `size` octets annoncés et rend sa ligne (à commiter par l'appelant).
    Refus lisible par le client : 409 direct_upload_unavailable (magasin local ou CM_DIRECT_UPLOAD éteint), 400
    invalid_size, 413 file_too_large (au-delà de CM_DIRECT_MAX_UPLOAD_MB). `check_space` contrôle la place du tiroir
    pour la taille annoncée (cm_media_quota.check_deposit) avant toute écriture dans le bucket : les règles de quota
    dépendent du magasin, le magasin ne les importe pas."""
    if not direct_upload_enabled():
        raise _unavailable()
    store = _s3()
    if size <= 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {
            "code": "invalid_size", "message": "Taille du fichier manquante."})
    if size > direct_max_bytes():
        mb = settings.CM_DIRECT_MAX_UPLOAD_MB
        limit = f"{mb // 1024} Go" if mb >= 1024 else f"{mb} Mo"
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, {
            "code": "file_too_large", "max_bytes": direct_max_bytes(),
            "message": f"Fichier trop lourd : {limit} au plus."})
    await check_space(size)
    part_size = part_size_for(size)
    part_count = -(-size // part_size)
    key = object_key(org_id, owner_id, post_id, role, ext)
    upload_id = await asyncio.to_thread(store.create_multipart, key, mime)
    now = utcnow()
    upload = CmMediaUpload(
        upload_id=upload_id, key=key, organization_id=org_id if org_id else None,
        owner_user_id=None if org_id else owner_id, post_id=post_id, role=role, mime=mime, bytes=size,
        part_size=part_size, part_count=part_count, state=UPLOAD_PENDING, created_at=now, active_at=now)
    db.add(upload)
    await db.flush()
    logger.info("cm : envoi direct ouvert (publication %s, %s, %s octets, %s parts)", post_id, role, size, part_count)
    return upload


def _pending(upload: CmMediaUpload) -> None:
    if upload.state != UPLOAD_PENDING:
        raise HTTPException(status.HTTP_409_CONFLICT, {
            "code": "upload_finished", "message": "Cet envoi est déjà terminé."})


def part_bytes(upload: CmMediaUpload, part_number: int) -> int:
    """Taille imposée de la part `part_number` (la dernière prend le reste)."""
    if part_number < upload.part_count:
        return int(upload.part_size)
    return int(upload.bytes) - int(upload.part_size) * (upload.part_count - 1)


def presign_parts(upload: CmMediaUpload, part_numbers: list[int]) -> list[dict]:
    """Liens de dépôt d'un lot de parts (PART_URLS_PER_BATCH au plus), valables PART_URL_TTL_SECONDS ; marque
    l'envoi actif (à commiter par l'appelant). Chaque lien n'accepte que la taille rendue avec lui."""
    _pending(upload)
    numbers = sorted(set(part_numbers))
    if not numbers or len(numbers) > PART_URLS_PER_BATCH or numbers[0] < 1 or numbers[-1] > upload.part_count:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {
            "code": "invalid_parts",
            "message": f"Parts demandées invalides : de 1 à {upload.part_count}, {PART_URLS_PER_BATCH} par lot."})
    store = _s3()
    links = []
    for n in numbers:
        size = part_bytes(upload, n)
        links.append({"part_number": n, "bytes": size,
                      "url": store.presign_part(upload.key, upload.upload_id, n, size, PART_URL_TTL_SECONDS)})
    upload.active_at = utcnow()
    return links


async def list_parts(upload: CmMediaUpload) -> list[tuple[int, int, str]]:
    """Parts déjà déposées dans le bucket (numéro, octets, ETag)."""
    return await asyncio.to_thread(_s3().list_parts, upload.key, upload.upload_id)


async def complete_upload(upload: CmMediaUpload) -> Optional[int]:
    """Assemble l'objet à partir des parts lues chez S3 et rend sa taille dans le bucket ; ligne passée à
    completed (à commiter par l'appelant). Part manquante ou taille totale différente de l'annonce :
    IncompleteUpload, rien n'est assemblé (l'appelant décide de l'abandon)."""
    _pending(upload)
    store = _s3()
    parts = await list_parts(upload)
    received = sum(size for _, size, _ in parts)
    if [n for n, _, _ in parts] != list(range(1, upload.part_count + 1)) or received != upload.bytes:
        raise IncompleteUpload(len(parts), received)
    await asyncio.to_thread(store.complete_multipart, upload.key, upload.upload_id, parts)
    size = await asyncio.to_thread(store.head, upload.key)
    upload.state = UPLOAD_COMPLETED
    upload.finished_at = utcnow()
    logger.info("cm : envoi direct assemblé (publication %s, %s, %s octets)", upload.post_id, upload.role, size)
    return size


async def abort_upload(upload: CmMediaUpload) -> None:
    """Abandonne l'envoi et efface ses parts du bucket ; ligne passée à aborted (à commiter par l'appelant). Un
    envoi déjà terminé ne change pas."""
    if upload.state != UPLOAD_PENDING:
        return
    await asyncio.to_thread(_s3().abort_multipart, upload.key, upload.upload_id)
    upload.state = UPLOAD_ABORTED
    upload.finished_at = utcnow()
    logger.info("cm : envoi direct abandonné (publication %s, %s)", upload.post_id, upload.role)
