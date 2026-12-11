"""Magasin des médias des publications de cm : fichier principal, diapos d'un carrousel, couverture.

- Deux backends derrière la même interface (`CM_MEDIA_STORE`) : `local` (dossier CM_MEDIA_DIR/objects, dev et CI)
  et `s3` (bucket privé S3_BUCKET_MEDIA, production).
- Clé : `media/<tiroir>/<publication>/<rôle>-<uuid>.<ext>` (tiroir `o<org>` ou `u<personne>`, rôle `main`,
  `item<n>` ou `cover`) ; les chemins rangés en base valent `s3:<clé>`, un chemin local reste un fichier du volume.
- Le bucket n'a pas de versions : un objet n'est jamais écrasé (HEAD avant l'envoi, uuid dans la clé).
- `list_objects` parcourt le bucket (contrôle quotidien des objets sans ligne de registre).
- `store_file`, `delete_object` et `move_object` tiennent le registre (`cm_media_objects`) et écrivent l'événement du journal
  (`cm_media_events`) dans la même transaction : l'appelant commite.
- Un objet marqué effacé ne quitte le bucket qu'après le commit de sa ligne : un échec de la transaction ne perd
  jamais un média encore cité ; un échec de l'effacement laisse un objet sans ligne vivante, que le contrôle
  quotidien du bucket efface. La clé est retenue par la session, pas par le point de sauvegarde : un `delete_object`
  fait dans un `begin_nested` annulé serait quand même effacé au commit extérieur ; aucun appelant ne le fait.
- Quota d'un tiroir lu en base à chaque appel : exception de la personne (propriétaire pour une organisation),
  sinon quota par défaut ; nul ou 0 = sans limite.
- Les journaux ne contiennent ni clé d'accès, ni lien présigné, ni clé d'objet.
- `S3Backend` porte aussi les appels de l'envoi multipart que services/cm_media_direct.py fait faire au client.
- `forget_person` (suppression d'un compte) : registre, journal et totaux par jour perdent tout lien avec la
  personne ; un objet sans tiroir garde sa clé jusqu'à son effacement par le ménage, puis la perd (elle contient
  l'identifiant du tiroir) ; les envois directs de ses tiroirs sont supprimés.
"""
import asyncio
import logging
import os
import shutil
import tempfile
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from sqlalchemy import delete, event, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session
from sqlalchemy.util.concurrency import await_only, in_greenlet

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm_media import (
    KIND_DELETE,
    KIND_MOVE,
    KIND_UPLOAD,
    SETTINGS_ROW_ID,
    CmMediaDaily,
    CmMediaEvent,
    CmMediaObject,
    CmMediaSettings,
    CmMediaStorage,
    CmMediaUpload,
    CmMediaUserQuota,
)
from src.models.user import Organization

logger = logging.getLogger(__name__)
# En DEBUG, botocore écrit la requête canonique et la signature, l'identifiant de clé et les liens présignés.
for _name in ("boto3", "botocore", "s3transfer", "urllib3"):
    logging.getLogger(_name).setLevel(max(logging.INFO, logging.getLogger(_name).level))

GB = 1024 ** 3
PATH_PREFIX = "s3:"
PENDING_DELETES = "cm_media_pending_deletes"
KEY_PREFIX = "media"
LINK_TTL_SECONDS = 7200
LOCAL_SUBDIR = "objects"
TRANSIT_SUBDIR = "transit"
CHUNK = 1024 * 1024
_NOT_FOUND = {"404", "NoSuchKey", "NotFound"}


class ObjectExists(Exception):
    """La clé existe déjà dans le magasin : rien n'est écrasé."""


class MediaBackend(Protocol):
    def put_file(self, path: str, key: str, mime: Optional[str]) -> None: ...
    def head(self, key: str) -> Optional[int]: ...
    def delete(self, key: str) -> None: ...
    def presign_get(self, key: str, mime: Optional[str], ttl: int = LINK_TTL_SECONDS,
                    filename: Optional[str] = None) -> Optional[str]: ...
    def download(self, key: str, dest: str) -> None: ...
    def iter_bytes(self, key: str, chunk: int = CHUNK, start: Optional[int] = None,
                   end: Optional[int] = None) -> Iterator[bytes]: ...
    def list_objects(self, prefix: str) -> Iterator[tuple[str, int, datetime]]: ...


def _naive_utc(at: datetime) -> datetime:
    return at.astimezone(timezone.utc).replace(tzinfo=None) if at.tzinfo else at


class LocalBackend:
    """Dossier local. Pas de lien présigné : la lecture passe par les liens signés de l'API."""

    def __init__(self, root: str):
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        root = self.root.resolve()
        p = (root / key).resolve()
        if root not in p.parents:
            raise ValueError("clé hors du magasin")
        return p

    def put_file(self, path: str, key: str, mime: Optional[str]) -> None:
        dest = self._path(key)
        if dest.exists():
            raise ObjectExists()
        dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        part = dest.with_name(dest.name + ".part")
        shutil.copyfile(path, part)
        os.replace(part, dest)

    def head(self, key: str) -> Optional[int]:
        p = self._path(key)
        return p.stat().st_size if p.is_file() else None

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def presign_get(self, key: str, mime: Optional[str], ttl: int = LINK_TTL_SECONDS,
                    filename: Optional[str] = None) -> Optional[str]:
        return None

    def download(self, key: str, dest: str) -> None:
        shutil.copyfile(self._path(key), dest)

    def iter_bytes(self, key: str, chunk: int = CHUNK, start: Optional[int] = None,
                   end: Optional[int] = None) -> Iterator[bytes]:
        """Contenu de l'objet, ou des octets `start` à `end` inclus."""
        with open(self._path(key), "rb") as f:
            f.seek(start or 0)
            left = None if end is None else end - (start or 0) + 1
            while left is None or left > 0:
                block = f.read(chunk if left is None else min(chunk, left))
                if not block:
                    return
                if left is not None:
                    left -= len(block)
                yield block

    def list_objects(self, prefix: str) -> Iterator[tuple[str, int, datetime]]:
        """(clé, octets, date UTC de dépôt) ; les envois inachevés (`.part`) ne sont pas des objets."""
        root = self.root.resolve()
        for p in sorted((root / prefix).rglob("*")) if (root / prefix).is_dir() else []:
            if p.is_file() and not p.name.endswith(".part"):
                st = p.stat()
                at = datetime.fromtimestamp(st.st_mtime, timezone.utc).replace(tzinfo=None)
                yield p.relative_to(root).as_posix(), st.st_size, at


class S3Backend:
    def __init__(self, client: Any, bucket: str):
        self.client = client
        self.bucket = bucket

    def put_file(self, path: str, key: str, mime: Optional[str]) -> None:
        if self.head(key) is not None:
            raise ObjectExists()
        extra = {"ContentType": mime} if mime else {}
        # upload_file passe seul en envoi multipart au-delà de son seuil.
        self.client.upload_file(path, self.bucket, key, ExtraArgs=extra)

    def head(self, key: str) -> Optional[int]:
        try:
            return int(self.client.head_object(Bucket=self.bucket, Key=key)["ContentLength"])
        except ClientError as e:
            if str(e.response.get("Error", {}).get("Code", "")) in _NOT_FOUND:
                return None
            raise

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def presign_get(self, key: str, mime: Optional[str], ttl: int = LINK_TTL_SECONDS,
                    filename: Optional[str] = None) -> Optional[str]:
        """Lien de lecture ; `filename` : le stockage répond en téléchargement sous ce nom."""
        params = {"Bucket": self.bucket, "Key": key}
        if mime:
            params["ResponseContentType"] = mime
        if filename:
            params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
        return self.client.generate_presigned_url("get_object", Params=params, ExpiresIn=ttl)

    def download(self, key: str, dest: str) -> None:
        self.client.download_file(self.bucket, key, dest)

    def iter_bytes(self, key: str, chunk: int = CHUNK, start: Optional[int] = None,
                   end: Optional[int] = None) -> Iterator[bytes]:
        """Contenu de l'objet, ou des octets `start` à `end` inclus (lecture partielle côté stockage)."""
        extra = {} if start is None else {"Range": f"bytes={start}-{'' if end is None else end}"}
        body = self.client.get_object(Bucket=self.bucket, Key=key, **extra)["Body"]
        try:
            yield from body.iter_chunks(chunk)
        finally:
            body.close()

    def create_multipart(self, key: str, mime: Optional[str]) -> str:
        """Ouvre un envoi multipart ; rend son identifiant chez S3."""
        if self.head(key) is not None:
            raise ObjectExists()
        extra = {"ContentType": mime} if mime else {}
        return self.client.create_multipart_upload(Bucket=self.bucket, Key=key, **extra)["UploadId"]

    def presign_part(self, key: str, upload_id: str, part_number: int, size: int, ttl: int) -> str:
        """Lien de dépôt d'une part ; la taille est signée : S3 refuse une part d'une autre taille."""
        return self.client.generate_presigned_url("upload_part", Params={
            "Bucket": self.bucket, "Key": key, "UploadId": upload_id, "PartNumber": part_number,
            "ContentLength": size}, ExpiresIn=ttl)

    def list_parts(self, key: str, upload_id: str) -> list[tuple[int, int, str]]:
        """Parts déposées (numéro, octets, ETag), dans l'ordre des numéros."""
        params: dict[str, Any] = {"Bucket": self.bucket, "Key": key, "UploadId": upload_id}
        parts: list[tuple[int, int, str]] = []
        while True:
            page = self.client.list_parts(**params)
            parts += [(int(p["PartNumber"]), int(p["Size"]), p["ETag"]) for p in page.get("Parts") or []]
            if not page.get("IsTruncated"):
                return sorted(parts)
            params["PartNumberMarker"] = page["NextPartNumberMarker"]

    def complete_multipart(self, key: str, upload_id: str, parts: list[tuple[int, int, str]]) -> None:
        self.client.complete_multipart_upload(
            Bucket=self.bucket, Key=key, UploadId=upload_id,
            MultipartUpload={"Parts": [{"PartNumber": n, "ETag": etag} for n, _, etag in parts]})

    def abort_multipart(self, key: str, upload_id: str) -> None:
        """Abandon de l'envoi et de ses parts ; un envoi déjà fini ou abandonné ne change rien."""
        try:
            self.client.abort_multipart_upload(Bucket=self.bucket, Key=key, UploadId=upload_id)
        except ClientError as e:
            if str(e.response.get("Error", {}).get("Code", "")) not in {"NoSuchUpload", "404"}:
                raise

    def list_objects(self, prefix: str) -> Iterator[tuple[str, int, datetime]]:
        params = {"Bucket": self.bucket, "Prefix": prefix}
        while True:
            page = self.client.list_objects_v2(**params)
            for o in page.get("Contents") or []:
                yield o["Key"], int(o["Size"]), _naive_utc(o["LastModified"])
            if not page.get("IsTruncated"):
                return
            params["ContinuationToken"] = page["NextContinuationToken"]


def s3_client() -> Any:
    if not (settings.S3_ENDPOINT and settings.S3_BUCKET_MEDIA and settings.S3_MEDIA_ACCESS_KEY_ID
            and settings.S3_MEDIA_SECRET_ACCESS_KEY):
        raise RuntimeError("magasin de médias S3 incomplet : S3_ENDPOINT, S3_BUCKET_MEDIA et clés requis")
    return boto3.client(
        "s3",
        endpoint_url=settings.S3_ENDPOINT,
        region_name=settings.S3_REGION or None,
        aws_access_key_id=settings.S3_MEDIA_ACCESS_KEY_ID,
        aws_secret_access_key=settings.S3_MEDIA_SECRET_ACCESS_KEY,
        # Sommes de contrôle seulement quand l'opération l'exige : les stockages compatibles S3 n'acceptent pas
        # tous celles que boto3 ajoute d'office.
        config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"},
                      retries={"max_attempts": 3, "mode": "standard"},
                      request_checksum_calculation="when_required",
                      response_checksum_validation="when_required"),
    )


_backends: dict[tuple, MediaBackend] = {}


def backend() -> MediaBackend:
    """Backend du réglage courant, gardé tant que le réglage ne change pas."""
    if settings.CM_MEDIA_STORE == "s3":
        cache_key: tuple = ("s3", settings.S3_ENDPOINT, settings.S3_REGION, settings.S3_BUCKET_MEDIA,
                            settings.S3_MEDIA_ACCESS_KEY_ID, settings.S3_MEDIA_SECRET_ACCESS_KEY)
        if cache_key not in _backends:
            _backends[cache_key] = S3Backend(s3_client(), settings.S3_BUCKET_MEDIA)
    else:
        cache_key = ("local", settings.CM_MEDIA_DIR)
        if cache_key not in _backends:
            _backends[cache_key] = LocalBackend(os.path.join(settings.CM_MEDIA_DIR, LOCAL_SUBDIR))
    return _backends[cache_key]


# --------------------------------------------------------------------------
# Clés et chemins
# --------------------------------------------------------------------------

def tenant_segment(org_id: Optional[int], owner_id: Optional[int]) -> str:
    if org_id:
        return f"o{int(org_id)}"
    if owner_id:
        return f"u{int(owner_id)}"
    raise ValueError("tiroir inconnu")


def object_key(org_id: Optional[int], owner_id: Optional[int], post_id: Optional[int], role: str, ext: str) -> str:
    ext = ext.lstrip(".").lower() or "bin"
    post = int(post_id) if post_id else 0
    return f"{KEY_PREFIX}/{tenant_segment(org_id, owner_id)}/{post}/{role}-{uuid.uuid4().hex}.{ext}"


def stored_path(key: str) -> str:
    return PATH_PREFIX + key


def is_stored(path: Optional[str]) -> bool:
    return bool(path) and str(path).startswith(PATH_PREFIX)


def key_of(path: Optional[str]) -> Optional[str]:
    return str(path)[len(PATH_PREFIX):] if is_stored(path) else None


def has_file(path: Optional[str]) -> bool:
    """Fichier présent : objet du magasin (tenu pour présent, sans appel au stockage) ou fichier local."""
    return is_stored(path) or (bool(path) and os.path.exists(str(path)))


def copy_to(path: str, dest: str) -> None:
    """Copie locale `dest` d'un média, rangé dans le magasin ou fichier local."""
    key = key_of(path)
    if key is None:
        shutil.copyfile(path, dest)
    else:
        backend().download(key, dest)


def media_type(mime: Optional[str]) -> str:
    major = (mime or "").split("/", 1)[0].lower()
    return major if major in ("video", "image", "audio") else "other"


@contextmanager
def local_copy(path: str, suffix: str = "") -> Iterator[str]:
    """Fichier local d'un média : le chemin tel quel s'il est déjà local, sinon une copie temporaire du magasin,
    effacée à la sortie."""
    key = key_of(path)
    if key is None:
        yield path
        return
    folder = Path(settings.CM_MEDIA_DIR) / TRANSIT_SUBDIR
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=folder, suffix=suffix or Path(key).suffix)
    os.close(fd)
    try:
        backend().download(key, tmp)
        yield tmp
    finally:
        Path(tmp).unlink(missing_ok=True)


@asynccontextmanager
async def local_file(path: str) -> AsyncIterator[str]:
    """`local_copy` sans bloquer la boucle : le téléchargement et l'effacement passent par un fil à part."""
    if not is_stored(path):
        yield path
        return
    copy = local_copy(path)
    tmp = await asyncio.to_thread(copy.__enter__)
    try:
        yield tmp
    finally:
        await asyncio.to_thread(copy.__exit__, None, None, None)


# --------------------------------------------------------------------------
# Registre et journal
# --------------------------------------------------------------------------

def _record_event(db: AsyncSession, obj: CmMediaObject, kind: str, size: int, user_id: Optional[int],
                  source: Optional[str] = None) -> None:
    db.add(CmMediaEvent(
        user_id=user_id, organization_id=obj.organization_id, owner_user_id=obj.owner_user_id, object_id=obj.id,
        kind=kind, bytes=size, media_type=media_type(obj.mime), mime=obj.mime, source=source or obj.source,
        created_at=utcnow().replace(microsecond=0)))


async def store_file(db: AsyncSession, path: str, *, org_id: Optional[int], owner_id: Optional[int],
                     post_id: Optional[int], role: str, mime: Optional[str], source: Optional[str],
                     user_id: Optional[int] = None, kind: str = KIND_UPLOAD) -> CmMediaObject:
    """Verse un fichier local dans le magasin, avec sa ligne de registre et son événement (à commiter par
    l'appelant). Le fichier local n'est pas effacé : l'appelant le retire une fois la transaction commitée."""
    size = os.path.getsize(path)
    key = object_key(org_id, owner_id, post_id, role, Path(path).suffix)
    await asyncio.to_thread(backend().put_file, path, key, mime)
    obj = CmMediaObject(organization_id=org_id if org_id else None, owner_user_id=None if org_id else owner_id,
                        post_id=post_id, role=role, key=key, bytes=size, mime=mime, source=source)
    db.add(obj)
    await db.flush()
    _record_event(db, obj, kind, size, user_id)
    logger.info("cm : média versé dans le magasin (publication %s, %s, %s octets)", post_id, role, size)
    return obj


async def delete_object(db: AsyncSession, obj: CmMediaObject, *, reason: str, kind: str = KIND_DELETE,
                        user_id: Optional[int] = None) -> None:
    """Marque la ligne effacée et écrit l'événement (à commiter par l'appelant) ; l'objet quitte le magasin au
    commit. Un objet déjà effacé ne change pas."""
    if obj.deleted_at is not None:
        return
    db.sync_session.info.setdefault(PENDING_DELETES, []).append(obj.key)
    obj.deleted_at = utcnow()
    obj.deleted_reason = reason
    _record_event(db, obj, kind, -int(obj.bytes), user_id)
    if obj.organization_id is None and obj.owner_user_id is None:
        obj.key = forgotten_key(obj.id)
    logger.info("cm : média retiré du magasin (publication %s, %s, %s)", obj.post_id, obj.role, reason)


def _delete_keys(keys: list[str]) -> None:
    for key in keys:
        try:
            backend().delete(key)
        except Exception as e:  # noqa: BLE001 — repris par le contrôle quotidien du bucket
            logger.warning("cm : objet effacé au registre pas retiré du magasin (%s)", type(e).__name__)


@event.listens_for(Session, "after_commit")
def _delete_committed(session: Session) -> None:
    keys = session.info.pop(PENDING_DELETES, None)
    if not keys:
        return
    if in_greenlet():
        await_only(asyncio.to_thread(_delete_keys, keys))
    else:
        _delete_keys(keys)


@event.listens_for(Session, "after_rollback")
def _keep_on_rollback(session: Session) -> None:
    session.info.pop(PENDING_DELETES, None)


def move_object(db: AsyncSession, obj: CmMediaObject, *, org_id: Optional[int], owner_id: Optional[int],
                user_id: Optional[int] = None) -> None:
    """Objet compté dans un autre tiroir : retrait dans l'ancien et ajout dans le nouveau au journal, pour que la
    somme du journal d'un tiroir reste égale à son registre (à commiter par l'appelant)."""
    if obj.deleted_at is not None:
        return
    size = int(obj.bytes)
    _record_event(db, obj, KIND_MOVE, -size, user_id, source="move")
    obj.organization_id, obj.owner_user_id = (org_id, None) if org_id else (None, owner_id)
    _record_event(db, obj, KIND_MOVE, size, user_id, source="move")


FORGOTTEN_PREFIX = "forgotten"


def forgotten_key(object_id: int) -> str:
    return f"{FORGOTTEN_PREFIX}/{object_id}"


async def forget_person(db: AsyncSession, user_id: int, org_ids: list[int]) -> None:
    """Suppression d'un compte (services/account_purge.py) : la personne disparaît des lignes où elle a agi, et son
    tiroir et ceux de ses équipes deviennent anonymes (chiffres gardés pour les totaux globaux) ; états, alertes et
    envois directs de ces tiroirs supprimés (un envoi multipart encore ouvert est effacé du bucket par sa règle de
    cycle de vie). Dans la transaction de l'appelant."""
    for model in (CmMediaEvent, CmMediaDaily):
        await db.execute(update(model).where(model.user_id == user_id).values(user_id=None)
                         .execution_options(synchronize_session=False))
    for model in (CmMediaObject, CmMediaEvent, CmMediaDaily):
        mine = model.owner_user_id == user_id
        cond = or_(mine, model.organization_id.in_(org_ids)) if org_ids else mine
        await db.execute(update(model).where(cond).values(owner_user_id=None, organization_id=None)
                         .execution_options(synchronize_session=False))
    await db.execute(update(CmMediaObject).where(
        CmMediaObject.owner_user_id.is_(None), CmMediaObject.organization_id.is_(None),
        CmMediaObject.deleted_at.is_not(None), ~CmMediaObject.key.startswith(FORGOTTEN_PREFIX + "/"))
        .values(key=func.concat(FORGOTTEN_PREFIX + "/", CmMediaObject.id))
        .execution_options(synchronize_session=False))
    for model in (CmMediaStorage, CmMediaUpload):
        mine = model.owner_user_id == user_id
        await db.execute(delete(model).where(or_(mine, model.organization_id.in_(org_ids)) if org_ids else mine))


async def used_bytes(db: AsyncSession, org_id: Optional[int], owner_id: Optional[int]) -> int:
    """Octets des objets encore présents dans le magasin pour ce tiroir."""
    cond = (CmMediaObject.organization_id == org_id) if org_id else (CmMediaObject.owner_user_id == owner_id)
    return int((await db.execute(select(func.coalesce(func.sum(CmMediaObject.bytes), 0)).where(
        cond, CmMediaObject.deleted_at.is_(None)))).scalar() or 0)


async def total_used_bytes(db: AsyncSession) -> int:
    return int((await db.execute(select(func.coalesce(func.sum(CmMediaObject.bytes), 0)).where(
        CmMediaObject.deleted_at.is_(None)))).scalar() or 0)


# --------------------------------------------------------------------------
# Quotas
# --------------------------------------------------------------------------

def _limit(value: Optional[int]) -> Optional[int]:
    return int(value) if value else None


async def default_quota_bytes(db: AsyncSession) -> Optional[int]:
    """Quota par défaut d'un tiroir (None = sans limite)."""
    return _limit((await db.execute(select(CmMediaSettings.default_quota_bytes).where(
        CmMediaSettings.id == SETTINGS_ROW_ID))).scalar_one_or_none())


async def quota_bytes(db: AsyncSession, org_id: Optional[int], owner_id: Optional[int]) -> Optional[int]:
    """Quota effectif d'un tiroir (None = sans limite), relu en base à chaque appel."""
    person = owner_id
    if org_id:
        person = (await db.execute(select(Organization.owner_user_id).where(
            Organization.id == org_id))).scalar_one_or_none()
    if person:
        exception = (await db.execute(select(CmMediaUserQuota.quota_bytes).where(
            CmMediaUserQuota.user_id == person))).first()
        if exception is not None:
            return _limit(exception[0])
    return await default_quota_bytes(db)


def global_max_bytes() -> Optional[int]:
    """Plafond de tout le magasin (None = sans plafond)."""
    return settings.CM_MEDIA_GLOBAL_MAX_GB * GB if settings.CM_MEDIA_GLOBAL_MAX_GB > 0 else None
