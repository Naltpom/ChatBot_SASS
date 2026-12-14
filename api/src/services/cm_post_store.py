"""Fichiers des publications dans le magasin de médias (CM_MEDIA_STORE=s3) : versement en `s3:<clé>` avec registre
et journal, retrait, remplacement après conversion, entrée de ffmpeg et réponse de lecture.

Lecture d'un objet : relayé par l'API en flux, en honorant `Range` (lecture et avance d'une vidéo), pour le site et
l'app (session ou en-tête Authorization, qui ne doivent pas partir vers le bucket) ; redirigé vers un lien présigné
seulement pour un lien de téléchargement signé (/dl), hors CM_MEDIA_PROXY.
"""
import asyncio
import logging
import os
import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import HTTPException, status
from fastapi.responses import FileResponse, RedirectResponse, Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.models.cm import CmPost
from src.models.cm_media import KIND_DELETE, CmMediaObject
from src.services import cm_media_store as store
from src.services import cm_service as cm

logger = logging.getLogger(__name__)

SOURCE_COMPOSER = "composer"
SOURCE_URL = "url"
SOURCE_CLIP = "clip"
SOURCE_LIBRARY = "library"
SOURCE_CONVERSION = "conversion"
SOURCE_JOURNEY = "journey"

RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")


def uses_store() -> bool:
    return settings.CM_MEDIA_STORE == "s3"


async def _store_one(db: AsyncSession, post: CmPost, local: str, role: str, mime: Optional[str], source: str,
                     user_id: Optional[int]) -> str:
    obj = await store.store_file(db, local, org_id=post.organization_id, owner_id=post.owner_user_id,
                                 post_id=post.id, role=role, mime=mime, source=source, user_id=user_id)
    return store.stored_path(obj.key)


def _local(path: Optional[str]) -> bool:
    return bool(path) and not store.is_stored(path) and os.path.exists(path)


async def store_cover(db: AsyncSession, post: CmPost, *, source: str,
                      user_id: Optional[int] = None) -> list[tuple[str, str]]:
    """Couverture locale versée dans le magasin (CM_MEDIA_STORE=s3) ; rend [(chemin local, chemin rangé)]."""
    if not uses_store() or not _local(post.cover_path):
        return []
    local = post.cover_path
    post.cover_path = await _store_one(db, post, local, "cover", cm.image_mime(local), source, user_id)
    return [(local, post.cover_path)]


async def store_post_files(db: AsyncSession, post: CmPost, *, source: str,
                           user_id: Optional[int] = None) -> list[tuple[str, str]]:
    """Fichiers locaux de la publication (principal, diapos, couverture) versés dans le magasin, avec leur ligne de
    registre et leur événement, quand CM_MEDIA_STORE=s3 ; rien sinon. Rend [(chemin local, chemin rangé)] :
    `drop_sources` après le commit, `undo_store` s'il échoue."""
    if not uses_store():
        return []
    done: list[tuple[str, str]] = []
    try:
        if _local(post.media_path):
            local = post.media_path
            post.media_path = await _store_one(db, post, local, "main", post.mime_type, source, user_id)
            done.append((local, post.media_path))
        if post.items:
            items = [dict(it) if isinstance(it, dict) else {} for it in post.items]
            for i, it in enumerate(items):
                if _local(it.get("path")):
                    local = it["path"]
                    it["path"] = await _store_one(db, post, local, f"item{i}", it.get("mime"), source, user_id)
                    done.append((local, it["path"]))
            post.items = items
        done += await store_cover(db, post, source=source, user_id=user_id)
    except BaseException:
        await undo_store(done)
        raise
    return done


def drop_sources(stored: list[tuple[str, str]]) -> None:
    """Copies locales effacées une fois leur version rangée commitée."""
    for local, _ in stored:
        cm.unlink_quiet(local)


async def undo_store(stored: list[tuple[str, str]]) -> None:
    """Objets versés dont la transaction n'a pas abouti : retirés du magasin (ils n'ont pas de ligne de registre)."""
    for _, path in stored:
        try:
            await asyncio.to_thread(store.backend().delete, store.key_of(path))
        except Exception as e:      # noqa: BLE001 — l'erreur d'origine compte plus que ce ménage
            logger.warning("cm : objet versé non retiré du magasin (%s)", type(e).__name__)


async def release_paths(db: AsyncSession, paths: list[Optional[str]], reason: str, kind: str = KIND_DELETE) -> None:
    """Lignes du registre de ces chemins marquées effacées et événements écrits (commit par l'appelant) ; les
    objets quittent le magasin au commit."""
    keys = [store.key_of(p) for p in paths if store.is_stored(p)]
    if not keys:
        return
    for obj in (await db.execute(select(CmMediaObject).where(
            CmMediaObject.key.in_(keys), CmMediaObject.deleted_at.is_(None)))).scalars().all():
        await store.delete_object(db, obj, reason=reason, kind=kind)


async def release_cover(db: AsyncSession, post: CmPost, reason: str) -> None:
    await release_paths(db, [post.cover_path], reason)
    cm.remove_cover(post)


async def release_media(db: AsyncSession, post: CmPost, reason: str, kind: str = KIND_DELETE) -> None:
    """Tous les fichiers de la publication retirés (magasin et local), chemins retirés ; commit par l'appelant."""
    await release_paths(db, [post.media_path, post.cover_path, *cm.item_paths(post)], reason, kind)
    cm.remove_media(post)


async def replace_file(db: AsyncSession, post: CmPost, old: str, new_local: str, role: str, mime: str,
                       reason: str) -> str:
    """Fichier local `new_local` qui remplace `old` (conversion), rangé là où était l'ancien : rend son chemin."""
    if not store.is_stored(old):
        cm.unlink_quiet(old)
        return new_local
    path = await _store_one(db, post, new_local, role, mime, SOURCE_CONVERSION, None)
    await release_paths(db, [old], reason)
    cm.unlink_quiet(new_local)
    return path


async def copy_media_to(path: str, dest: str) -> None:
    await asyncio.to_thread(store.copy_to, path, dest)


@asynccontextmanager
async def ffmpeg_input(path: str) -> AsyncIterator[str]:
    """Entrée de ffmpeg : fichier local, lien présigné d'un objet (lecture partielle), sinon copie temporaire."""
    link = None
    if store.is_stored(path):
        link = await asyncio.to_thread(store.backend().presign_get, store.key_of(path), None,
                                       int(cm.MEDIA_LINK_TTL.total_seconds()))
    if link:
        yield link
        return
    async with cm.local_file(path) as local:
        yield local


def _byte_range(header: Optional[str], size: int) -> Optional[tuple[int, int]]:
    """(début, fin incluse) d'un en-tête `Range` à une seule plage ; None : pas de plage lisible, ou plage inversée
    (réponse entière). Début au-delà du fichier : 416."""
    m = RANGE_RE.fullmatch((header or "").strip())
    if m is None or (not m.group(1) and not m.group(2)):
        return None
    if m.group(1):
        start = int(m.group(1))
        if m.group(2) and int(m.group(2)) < start:
            return None
        end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
    else:
        start, end = max(size - int(m.group(2)), 0), size - 1
    if start >= size:
        raise HTTPException(status.HTTP_416_RANGE_NOT_SATISFIABLE, "Plage hors du fichier",
                            headers={"Content-Range": f"bytes */{size}"})
    return start, end


async def file_response(path: str, mime: str, filename: Optional[str] = None, headers: Optional[dict] = None, *,
                        redirect: bool = False, byte_range: Optional[str] = None) -> Response:
    """Réponse d'un fichier : local tel quel ; objet du magasin redirigé vers son lien présigné (`redirect` : lien /dl
    signé, hors CM_MEDIA_PROXY), sinon relayé en flux avec la plage `byte_range`."""
    key = store.key_of(path)
    if key is None:
        return FileResponse(path, media_type=mime, filename=filename, headers=headers)
    if redirect and not settings.CM_MEDIA_PROXY:
        link = await asyncio.to_thread(store.backend().presign_get, key, mime,
                                       int(cm.MEDIA_LINK_TTL.total_seconds()), filename)
        if link:
            return RedirectResponse(link, status_code=status.HTTP_302_FOUND, headers=headers)
    size = await asyncio.to_thread(store.backend().head, key)
    if size is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fichier introuvable")
    out = {**(headers or {}), "Accept-Ranges": "bytes"}
    if filename:
        out["Content-Disposition"] = f'attachment; filename="{filename}"'
    part = _byte_range(byte_range, size) if size else None
    if part is None:
        out["Content-Length"] = str(size)
        return StreamingResponse(store.backend().iter_bytes(key), media_type=mime, headers=out)
    start, end = part
    out["Content-Length"] = str(end - start + 1)
    out["Content-Range"] = f"bytes {start}-{end}/{size}"
    return StreamingResponse(store.backend().iter_bytes(key, start=start, end=end), media_type=mime, headers=out,
                             status_code=status.HTTP_206_PARTIAL_CONTENT)


def _png_to_jpeg(src: str, dest: str) -> None:
    from PIL import Image
    from src.services.cm_post_preview import MAX_PIXELS
    with Image.open(src) as im:
        if im.size[0] * im.size[1] > MAX_PIXELS:
            raise ValueError("image trop grande")
        im.load()
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, (255, 255, 255))     # transparence -> fond blanc
            bg.paste(im, mask=im.getchannel("A"))
            im = bg
        elif im.mode != "RGB":
            im = im.convert("RGB")
        im.save(dest, "JPEG", quality=90, optimize=True)


async def ensure_jpeg_cover(db, post: CmPost) -> None:
    """Couverture PNG convertie en JPEG (format exigé par Instagram pour cover_url). Sans effet si la
    couverture est déjà en JPEG ; une image illisible est retirée (Instagram prend alors une image de la vidéo)."""
    path = post.cover_path
    if not path or not cm.has_file(path):
        return
    dest = str(cm.media_dir() / f"{uuid.uuid4().hex}.jpg")
    async with cm.local_file(path) as src:
        with open(src, "rb") as f:
            if cm.image_kind(f.read(16)) == "jpeg":
                return
        try:
            await asyncio.to_thread(_png_to_jpeg, src, dest)
            if os.path.getsize(dest) > cm.COVER_MAX_BYTES:
                raise ValueError("couverture trop lourde")
        except Exception as e:      # la couverture ne doit jamais bloquer la publication
            cm.unlink_quiet(dest)
            logger.info("cm : couverture de la publication %s non convertie (%s)", post.id, e)
            await release_cover(db, post, "unreadable")
            await db.commit()
            return
    os.chmod(dest, 0o600)
    post.cover_path = await replace_file(db, post, path, dest, "cover", "image/jpeg", "converted")
    await db.commit()


def _to_jpeg_file(path: str) -> Optional[str]:
    """Copie JPEG d'une image PNG ou WebP (dossier des médias, nouveau nom) ; None si elle l'est déjà."""
    with open(path, "rb") as f:
        if cm.image_kind(f.read(16)) == "jpeg":
            return None
    dest = str(cm.media_dir() / f"{uuid.uuid4().hex}.jpg")
    try:
        _png_to_jpeg(path, dest)          # Pillow lit aussi le WebP ; transparence -> fond blanc
    except Exception:
        cm.unlink_quiet(dest)
        raise
    os.chmod(dest, 0o600)
    return dest


async def _jpeg_of(path: str) -> Optional[str]:
    async with cm.local_file(path) as src:
        return await asyncio.to_thread(_to_jpeg_file, src)


async def ensure_jpeg_media(db, post: CmPost) -> None:
    """Instagram n'accepte que le JPEG : l'image de la publication (photo, story) et les images d'un carrousel sont
    converties en JPEG s'il le faut, à la place du fichier reçu (Threads et Facebook acceptent aussi le JPEG). Sans
    effet si tout est déjà en JPEG. Lève une exception si une image est illisible (l'envoi échoue alors)."""
    changed = False
    if post.media_path and (post.mime_type or "").startswith("image/") and post.mime_type != "image/jpeg":
        dest = await _jpeg_of(post.media_path)
        if dest:
            size = os.path.getsize(dest)
            post.media_path = await replace_file(db, post, post.media_path, dest, "main", "image/jpeg", "converted")
            post.mime_type = "image/jpeg"
            post.video_size = post.received_bytes = size
            changed = True
    if post.items:
        items = [dict(it) for it in post.items if isinstance(it, dict)]
        for i, it in enumerate(items):
            if it.get("path") and (it.get("mime") or "").startswith("image/") and it.get("mime") != "image/jpeg":
                dest = await _jpeg_of(it["path"])
                if dest:
                    n = os.path.getsize(dest)
                    path = await replace_file(db, post, it["path"], dest, f"item{i}", "image/jpeg", "converted")
                    it.update(path=path, mime="image/jpeg", size=n, received=n)
                    changed = True
        if changed:
            post.items = items
    if changed:
        await db.commit()
