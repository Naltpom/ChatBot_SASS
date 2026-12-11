"""Envoi direct des médias de cm dans le bucket et lecture par plages : les fichiers ne passent pas par le disque du
serveur.

- Envoi direct (`create_upload`) : multipart S3, liens présignés par part (taille signée), complétion d'après
  ListParts. Un multipart sans ligne commitée est effacé par le cycle de vie du bucket.
- Les journaux ne contiennent ni clé d'accès, ni lien présigné, ni clé d'objet, ni identifiant d'envoi.
"""
import asyncio
import io
import logging
import re
import time
from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager, nullcontext
from typing import Any, BinaryIO, Optional, Union

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from urllib3.exceptions import ProtocolError, ReadTimeoutError

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm_media import UPLOAD_ABORTED, UPLOAD_COMPLETED, UPLOAD_PENDING, CmMediaUpload
from src.services.cm_media_store import MediaBackend, ObjectExists, S3Backend, backend, key_of, object_key

logger = logging.getLogger(__name__)

MIB = 1024 ** 2
# Envoi multipart S3 : 10 000 parts au plus ; 16 Mio au moins par part pour limiter le nombre de liens à demander.
DIRECT_MIN_PART = 16 * MIB
DIRECT_MAX_PARTS = 10_000
PART_URL_TTL_SECONDS = 3600
PART_URLS_PER_BATCH = 100
RANGE_BUFFER = 256 * 1024
# botocore ne rejoue pas une lecture coupée au milieu du corps d'un GetObject.
READ_ATTEMPTS = 3
READ_RETRIED = (BotoCoreError, ClientError, ProtocolError, ReadTimeoutError)
READ_RETRY_DELAY = 0.5
EXT = re.compile(r"[a-z0-9]{1,8}")

Source = Union[str, BinaryIO]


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
        bases = {io.SEEK_SET: 0, io.SEEK_CUR: self._pos, io.SEEK_END: self.size}
        if whence not in bases:
            raise ValueError("whence inconnu")
        base = bases[whence]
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
        for attempt in range(1, READ_ATTEMPTS + 1):
            self.requests += 1
            try:
                for block in self._store.iter_bytes(self._key, start=self._pos + got, end=self._pos + wanted - 1):
                    block = block[:wanted - got]
                    view[got:got + len(block)] = block
                    got += len(block)
                    if got >= wanted:
                        break
                break
            except READ_RETRIED as e:
                if attempt == READ_ATTEMPTS or not _transient(e):
                    raise
                logger.warning("cm : lecture du magasin coupée (%s), reprise %s/%s", type(e).__name__, attempt,
                               READ_ATTEMPTS - 1)
                time.sleep(READ_RETRY_DELAY * attempt)
        self._pos += got
        self.bytes_fetched += got
        return got


def _transient(e: Exception) -> bool:
    # Une 4xx (NoSuchKey, AccessDenied, InvalidRange) ne passera pas mieux au deuxième essai.
    if isinstance(e, ClientError):
        return e.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 500) >= 500
    return True


def open_range(key: str, size: Optional[int] = None, buffer_size: int = RANGE_BUFFER) -> io.BufferedReader:
    """Objet du magasin ouvert en lecture comme un fichier (seek, tell, read), avec un tampon de `buffer_size`
    octets ; `size` connue évite un HEAD. Le lecteur brut (`.raw`) compte les octets et les requêtes."""
    store = backend()
    if size is None:
        size = store.head(key)
        if size is None:
            raise FileNotFoundError("objet absent du magasin")
    return io.BufferedReader(RangeReader(store, key, size), buffer_size)


def open_media(path: str) -> BinaryIO:
    """Média d'une publication lu sans copie (objet du magasin lu par plages). Bloquant (HEAD) ; FileNotFoundError
    si le média manque."""
    key = key_of(path)
    return open(path, "rb") if key is None else open_range(key)


def opened(source: Source) -> AbstractContextManager[BinaryIO]:
    """Chemin ouvert ici et refermé en sortie, ou fichier déjà ouvert, que l'appelant ferme."""
    return open(source, "rb") if isinstance(source, str) else nullcontext(source)


async def read_at(f: BinaryIO, offset: int, size: int) -> bytes:
    """`size` octets lus à `offset`, hors de la boucle d'événements."""
    def read() -> bytes:
        f.seek(offset)
        return f.read(size)
    return await asyncio.to_thread(read)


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
    """Ouvre l'envoi direct (ligne à commiter par l'appelant). `check_space` vient de l'appelant : le magasin
    n'importe pas les règles de quota."""
    if not direct_upload_enabled():
        raise _unavailable()
    store = _s3()
    ext = ext.lstrip(".").lower()
    if not EXT.fullmatch(ext):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {
            "code": "invalid_ext", "message": "Extension du fichier invalide."})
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
    upload_id = await asyncio.to_thread(_create_multipart, store, key, mime)
    now = utcnow()
    upload = CmMediaUpload(
        upload_id=upload_id, key=key, organization_id=org_id if org_id else None,
        owner_user_id=None if org_id else owner_id, post_id=post_id, role=role, mime=mime, bytes=size,
        part_size=part_size, part_count=part_count, state=UPLOAD_PENDING, created_at=now, active_at=now)
    db.add(upload)
    await db.flush()
    logger.info("cm : envoi direct ouvert (publication %s, %s, %s octets, %s parts)", post_id, role, size, part_count)
    return upload


def _create_multipart(store: S3Backend, key: str, mime: Optional[str]) -> str:
    if store.head(key) is not None:
        raise ObjectExists()
    extra = {"ContentType": mime} if mime else {}
    return store.client.create_multipart_upload(Bucket=store.bucket, Key=key, **extra)["UploadId"]


def _presign_part(store: S3Backend, upload: CmMediaUpload, part_number: int, size: int) -> str:
    """Lien de dépôt d'une part ; la taille est signée : S3 refuse une part d'une autre taille."""
    return store.client.generate_presigned_url("upload_part", Params={
        "Bucket": store.bucket, "Key": upload.key, "UploadId": upload.upload_id, "PartNumber": part_number,
        "ContentLength": size}, ExpiresIn=PART_URL_TTL_SECONDS)


def _list_parts(store: S3Backend, upload: CmMediaUpload) -> list[tuple[int, int, str]]:
    """Parts déposées (numéro, octets, ETag), dans l'ordre des numéros."""
    params: dict[str, Any] = {"Bucket": store.bucket, "Key": upload.key, "UploadId": upload.upload_id}
    parts: list[tuple[int, int, str]] = []
    while True:
        page = store.client.list_parts(**params)
        parts += [(int(p["PartNumber"]), int(p["Size"]), p["ETag"]) for p in page.get("Parts") or []]
        if not page.get("IsTruncated"):
            return sorted(parts)
        params["PartNumberMarker"] = page["NextPartNumberMarker"]


def _complete_multipart(store: S3Backend, upload: CmMediaUpload, parts: list[tuple[int, int, str]]) -> None:
    store.client.complete_multipart_upload(
        Bucket=store.bucket, Key=upload.key, UploadId=upload.upload_id,
        MultipartUpload={"Parts": [{"PartNumber": n, "ETag": etag} for n, _, etag in parts]})


def _abort_multipart(store: S3Backend, upload: CmMediaUpload) -> None:
    """Un envoi déjà fini ou abandonné ne change rien."""
    try:
        store.client.abort_multipart_upload(Bucket=store.bucket, Key=upload.key, UploadId=upload.upload_id)
    except ClientError as e:
        if str(e.response.get("Error", {}).get("Code", "")) not in {"NoSuchUpload", "404"}:
            raise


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
                      "url": _presign_part(store, upload, n, size)})
    upload.active_at = utcnow()
    return links


async def list_parts(upload: CmMediaUpload) -> list[tuple[int, int, str]]:
    """Parts déjà déposées dans le bucket (numéro, octets, ETag)."""
    return await asyncio.to_thread(_list_parts, _s3(), upload)


async def complete_upload(upload: CmMediaUpload) -> int:
    """Assemble l'objet à partir des parts lues chez S3 et rend sa taille dans le bucket (somme des parts si le
    HEAD ne la donne pas) ; ligne passée à completed (à commiter par l'appelant). Part manquante ou taille totale
    différente de l'annonce : IncompleteUpload, rien n'est assemblé (l'appelant décide de l'abandon)."""
    _pending(upload)
    store = _s3()
    parts = await list_parts(upload)
    received = sum(size for _, size, _ in parts)
    if [n for n, _, _ in parts] != list(range(1, upload.part_count + 1)) or received != upload.bytes:
        raise IncompleteUpload(len(parts), received)
    await asyncio.to_thread(_complete_multipart, store, upload, parts)
    size = await asyncio.to_thread(store.head, upload.key)
    if size is None:
        size = received
    upload.state = UPLOAD_COMPLETED
    upload.finished_at = utcnow()
    logger.info("cm : envoi direct assemblé (publication %s, %s, %s octets)", upload.post_id, upload.role, size)
    return size


async def abort_upload(upload: CmMediaUpload) -> None:
    """Abandonne l'envoi et efface ses parts du bucket ; ligne passée à aborted (à commiter par l'appelant). Un
    envoi déjà terminé ne change pas."""
    if upload.state != UPLOAD_PENDING:
        return
    await asyncio.to_thread(_abort_multipart, _s3(), upload)
    upload.state = UPLOAD_ABORTED
    upload.finished_at = utcnow()
    logger.info("cm : envoi direct abandonné (publication %s, %s)", upload.post_id, upload.role)
