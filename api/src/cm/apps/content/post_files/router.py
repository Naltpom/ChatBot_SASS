"""Lecture des fichiers d'une publication : vidéo, éléments, aperçu, vignette, couverture, liens signés."""
import asyncio
import hmac
import os
import re
from datetime import timedelta
from typing import Literal, Optional

from fastapi import Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm import (
    POST_KIND_AUDIO,
    POST_KIND_CAROUSEL,
    POST_KIND_DOCUMENT,
    POST_KIND_IMAGE,
    POST_KIND_STORY,
    POST_KIND_VIDEO,
    POST_READY,
    T_PUBLISHING,
    TEXT_POST_KINDS,
    CmPost,
    CmTarget,
    CmVideo,
)
from src.models.user import User
from src.cm import platforms
from src.cm.apps.content.library import service as cm_library
from src.cm.apps.content.post_files import tiktok_video
from src.cm.apps.content.posts import preview as cm_post_preview
from src.cm.apps.content.posts import store as cm_post_store
from src.cm.apps.content.posts import service as cm_posts
from src.services import cm_service as cm
from src.services import gdrive_service as gd
from src.cm.core.deps import cm_router, get_cm_user
from src.services.media_cmd import media_cmd
from src.cm.apps.content.posts.access import _get_post, _visible_targets

router = cm_router()


async def _main_file(db: AsyncSession, post: CmPost, request: Request, redirect: bool = False) -> Response:
    post_id, kind = post.id, post.kind
    if post.status != POST_READY or kind in TEXT_POST_KINDS or kind == POST_KIND_CAROUSEL:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vidéo indisponible")
    try:
        if not cm.has_file(post.media_path):
            post = await cm_library.ensure_file(db, post_id)
        path, mime = post.media_path, post.mime_type or "video/mp4"
    except cm_library.MediaError as e:
        sound = await cm_library.episode_audio(db, post_id) if kind == POST_KIND_AUDIO else None
        if sound is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, e.message)
        path, mime = sound
    return await cm_post_store.file_response(path, mime, f"cm-{post_id}.{cm_library.file_ext(mime)}",
                                             redirect=redirect, byte_range=request.headers.get("range"))


async def _item_file(db: AsyncSession, post: CmPost, index: int, request: Request,
                     headers: Optional[dict] = None, redirect: bool = False) -> Response:
    """Diapo `index` (0 = la première) d'un carrousel, relue depuis l'archive du Drive si elle n'est plus sur le
    serveur ; 404 hors bornes, perdue partout ou publication pas prête."""
    post_id = post.id
    if post.status != POST_READY:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Élément indisponible")
    items = post.items or []
    it = items[index] if 0 <= index < len(items) and isinstance(items[index], dict) else {}
    path, mime = it.get("path"), it.get("mime")
    try:
        if post.kind != POST_KIND_CAROUSEL or not cm.has_file(path):
            path, mime = await cm_library.ensure_item(db, post_id, index)
    except cm_library.MediaError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, e.message)
    mime = mime or "application/octet-stream"
    return await cm_post_store.file_response(path, mime, f"cm-{post_id}-{index + 1:02d}.{cm_library.file_ext(mime)}",
                                             headers, redirect=redirect, byte_range=request.headers.get("range"))


@router.get("/posts/{post_id}/video")
async def post_video(post_id: int, request: Request, db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_cm_user)):
    """Fichier principal de la publication (vidéo, image, son), avec sa vraie extension."""
    post, tenant = await _get_post(db, user, post_id)
    await _visible_targets(db, tenant, post)
    return await _main_file(db, post, request)


@router.get("/posts/{post_id}/items/{index}")
async def post_item(post_id: int, index: int, request: Request, db: AsyncSession = Depends(get_db),
                    user: User = Depends(get_cm_user)):
    """Fichier de la diapo `index` (0 = la première) d'un carrousel."""
    post, tenant = await _get_post(db, user, post_id)
    await _visible_targets(db, tenant, post)
    return await _item_file(db, post, index, request, {"Cache-Control": "private, max-age=300"})


@router.get("/posts/{post_id}/preview")
async def post_preview(post_id: int, request: Request, v: Optional[int] = Query(None),
                       db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Miniature en base (WebP), faite tout de suite si elle manque et qu'une source existe. Adresse versionnée
    (`v` = `preview.url` des publications) : gardée en cache tant que `v` est le bon, sinon revalidée par ETag."""
    post, tenant = await _get_post(db, user, post_id)
    await _visible_targets(db, tenant, post)
    row = await cm_post_preview.ensure(db, post)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pas de miniature")
    tag = cm_post_preview.etag(row)
    current = v is not None and v == cm_post_preview.version(row.updated_at)
    headers = {"ETag": tag, "Cache-Control": "private, max-age=31536000, immutable" if current else "private, no-cache"}
    asked = request.headers.get("if-none-match") or ""
    if any(t.strip().removeprefix("W/") in (tag, "*") for t in asked.split(",") if t.strip()):
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    return Response(content=row.data, media_type=row.mime, headers=headers)


def _chosen_ms(targets: list[CmTarget]) -> Optional[int]:
    """Instant de la miniature choisi dans la vidéo : la même règle que la miniature en base."""
    return cm_post_preview.chosen_ms(targets)


async def _thumbnail_file(db: AsyncSession, post: CmPost, targets: list[CmTarget]) -> Optional[str]:
    """Miniature de la publication : la couverture envoyée, sinon l'image de la vidéo à l'instant choisi
    (extraite par ffmpeg, gardée une heure sur le serveur). None : miniature choisie par la plateforme."""
    if cm.has_file(post.cover_path):
        return post.cover_path
    # Image (Instagram, Threads, Facebook) ou story en photo : l'image elle-même ; carrousel : sa première image.
    if (post.kind == POST_KIND_IMAGE or post.kind == POST_KIND_STORY and (post.mime_type or "").startswith("image/")) \
            and cm.has_file(post.media_path):
        return post.media_path
    if post.kind == POST_KIND_CAROUSEL:
        first = next((it for it in post.items or [] if (it.get("mime") or "").startswith("image/")
                      and cm.has_file(it.get("path"))), None)
        return first["path"] if first else None
    if post.kind in TEXT_POST_KINDS or post.kind == POST_KIND_DOCUMENT:
        return None
    # Publiée et archivée : la couverture n'est plus sur le serveur, on la reprend dans le Drive
    # (copie de passage, effacée par le nettoyage au bout d'une heure).
    cover_id = (post.archive or {}).get("cover_id")
    if cover_id and gd.is_enabled():
        cached = str(cm.media_dir() / f"thumb-{post.id}-cover.jpg")
        if os.path.exists(cached):
            return cached
        try:
            await gd.download(cover_id, cached, cm.COVER_MAX_BYTES)
            if os.path.getsize(cached) > 0:
                return cached
        except gd.DriveError:
            pass
        try:
            os.unlink(cached)
        except OSError:
            pass
    ms = _chosen_ms(targets)
    if ms is None or post.status != POST_READY:
        return None
    out = str(cm.media_dir() / f"thumb-{post.id}-{ms}.jpg")
    if os.path.exists(out):
        return out
    if not cm.has_file(post.media_path):
        try:
            post = await cm_library.ensure_media(db, post.id)
        except cm_library.MediaError:
            return None
    try:
        async with cm_post_store.ffmpeg_input(post.media_path) as source:
            proc = await asyncio.create_subprocess_exec(
                *media_cmd("ffmpeg", "-v", "error", "-y", "-ss", f"{ms / 1000:.3f}", "-i", source, "-frames:v", "1",
                           "-q:v", "3", out), stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            await asyncio.wait_for(proc.wait(), 60)
    except (OSError, asyncio.TimeoutError):
        return None
    return out if os.path.exists(out) and os.path.getsize(out) > 0 else None


async def _platform_thumbnail(db: AsyncSession, targets: list[CmTarget]) -> Optional[str]:
    """Miniature de la vidéo publiée, telle que la plateforme l'affiche (choisie par elle)."""
    ids = [t.id for t in targets]
    if not ids:
        return None
    return (await db.execute(select(CmVideo.thumbnail_url).where(
        CmVideo.target_id.in_(ids), CmVideo.thumbnail_url.is_not(None)).limit(1))).scalar_one_or_none()


@router.get("/posts/{post_id}/thumbnail")
async def post_thumbnail(post_id: int, request: Request, db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_cm_user)):
    """Miniature de la publication (image affichée à la place de la vidéo, téléchargeable)."""
    post, tenant = await _get_post(db, user, post_id)
    targets = await _visible_targets(db, tenant, post)
    path = await _thumbnail_file(db, post, targets)
    if not path:
        url = await _platform_thumbnail(db, targets)
        if url:
            return RedirectResponse(url, status_code=status.HTTP_302_FOUND)
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Miniature choisie par la plateforme")
    return await cm_post_store.file_response(path, cm.image_mime(path),
                                             f"cm-{post.id}-miniature.{path.rsplit('.', 1)[-1]}",
                                             {"Cache-Control": "private, max-age=300"},
                                             byte_range=request.headers.get("range"))


def _sign_download(post_id: int, kind: str, exp: int) -> str:
    msg = f"cm-dl:{post_id}:{kind}:{exp}".encode()
    return hmac.new(settings.JWT_SECRET_KEY.encode(), msg, "sha256").hexdigest()[:40]


DL_ITEM_RE = re.compile(r"item-(\d{1,4})")


@router.post("/posts/{post_id}/tiktok-video")
async def post_tiktok_video(post_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Vidéo telle qu'envoyée à TikTok avec la couverture importée (l'image en dernière image) : `ready` faux tant
    qu'elle se prépare (redemander) ; prête, son lien de téléchargement signé (10 minutes)."""
    post, tenant = await _get_post(db, user, post_id)
    await _visible_targets(db, tenant, post)
    cm_posts.refuse_removed_media(post)
    if post.status != POST_READY or post.kind not in (None, POST_KIND_VIDEO) or not cm.has_file(post.cover_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pas d'image de couverture pour cette vidéo")
    try:
        if not cm.has_file(post.media_path):
            post = await cm_library.ensure_file(db, post.id)
    except cm_library.MediaError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, e.message)
    if not tiktok_video.start(post):
        return {"ready": False}
    exp = int((utcnow() + timedelta(minutes=10)).timestamp())
    return {"ready": True,
            "url": f"{settings.CM_URL.rstrip('/')}/api/cm/dl/{post.id}/tiktok/{exp}/{_sign_download(post.id, 'tiktok', exp)}"}


@router.post("/posts/{post_id}/download-link")
async def post_download_link(post_id: int, kind: Literal["video", "thumbnail", "item"] = Query(...),
                             index: Optional[int] = Query(None, ge=0, le=9999),
                             db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Lien de téléchargement signé (10 minutes) pour l'app : le navigateur du téléphone n'a pas la session.
    `kind=item&index=i` : diapo i (0 = la première) d'un carrousel, l'index faisant partie de la signature."""
    post, tenant = await _get_post(db, user, post_id)
    await _visible_targets(db, tenant, post)
    if kind != "thumbnail":
        cm_posts.refuse_removed_media(post)
    if kind == "item":
        if index is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "index : numéro de l'élément du carrousel (0 = le premier).")
        if post.kind != POST_KIND_CAROUSEL or index >= len(post.items or []):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Cet élément du carrousel n'existe pas.")
        kind = f"item-{index}"
    exp = int((utcnow() + timedelta(minutes=10)).timestamp())
    return {"url": f"{settings.CM_URL.rstrip('/')}/api/cm/dl/{post.id}/{kind}/{exp}/{_sign_download(post.id, kind, exp)}"}


@router.get("/dl/{post_id}/{kind}/{exp}/{sig}")
async def download_by_link(post_id: int, kind: str, exp: int, sig: str, request: Request,
                           db: AsyncSession = Depends(get_db)):
    item = DL_ITEM_RE.fullmatch(kind)
    if (kind not in ("video", "thumbnail", "tiktok") and item is None) or exp < utcnow().timestamp() \
            or not hmac.compare_digest(sig, _sign_download(post_id, kind, exp)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lien expiré")
    post = await db.get(CmPost, post_id)
    if post is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    if kind == "thumbnail":
        targets = (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars().all()
        path = await _thumbnail_file(db, post, list(targets))
        if not path:
            url = await _platform_thumbnail(db, list(targets))
            if url:
                return RedirectResponse(url, status_code=status.HTTP_302_FOUND)
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Miniature choisie par la plateforme")
        return await cm_post_store.file_response(path, cm.image_mime(path),
                                                 f"cm-{post.id}-miniature.{path.rsplit('.', 1)[-1]}", redirect=True,
                                                 byte_range=request.headers.get("range"))
    if item is not None:
        return await _item_file(db, post, int(item.group(1)), request, redirect=True)
    if kind == "tiktok":
        path = tiktok_video.ready_file(post)
        if path is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Vidéo plus disponible : relancez le téléchargement")
        return FileResponse(path, media_type="video/mp4", filename=f"cm-{post.id}-tiktok.mp4")
    return await _main_file(db, post, request, redirect=True)


@router.get("/posts/{post_id}/cover")
async def post_cover(post_id: int, request: Request, db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_cm_user)):
    post, tenant = await _get_post(db, user, post_id)
    await _visible_targets(db, tenant, post)
    if not cm.has_file(post.cover_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pas de couverture")
    return await cm_post_store.file_response(post.cover_path, cm.image_mime(post.cover_path),
                                             f"cm-{post.id}-couverture.{post.cover_path.rsplit('.', 1)[-1]}",
                                             byte_range=request.headers.get("range"))


# Plateformes qui téléchargent elles-mêmes le fichier par un lien signé (Meta ; TikTok pour les photos).
# Façade (tuple figé à l'import) ; les routes lisent le registre à l'appel (`_pulls_media`).
PULL_PLATFORMS = tuple(a.name for a in platforms.ALL if a.pulls_media)


def _pulls_media(platform: str) -> bool:
    a = platforms.find(platform)
    return a is not None and a.pulls_media


async def _pulled_image(platform: str, path: str, mime: Optional[str]) -> Optional[Response]:
    """Image transformée pour la plateforme (TikTok : JPEG dans 1080p), sinon None."""
    a = platforms.find(platform)
    if a is None or not (mime or "").startswith("image/"):
        return None
    data = await a.pulled_image(path)
    if data is None:
        return None
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


@router.get("/media/{target_id}/{exp}/{sig}")
async def media(target_id: int, exp: int, sig: str, request: Request, db: AsyncSession = Depends(get_db)):
    sig = sig.rsplit(".", 1)[0]
    if not cm.check_media_link(target_id, exp, sig):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Introuvable")
    t = await db.get(CmTarget, target_id)
    post = await db.get(CmPost, t.post_id) if t is not None else None
    if t is None or not _pulls_media(t.platform) or t.status != T_PUBLISHING or post is None \
            or not cm.has_file(post.media_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Introuvable")
    pulled = await _pulled_image(t.platform, post.media_path, post.mime_type)
    if pulled is not None:
        return pulled
    return await cm_post_store.file_response(post.media_path, post.mime_type or "video/mp4",
                                             headers={"Cache-Control": "private, no-store"},
                                             byte_range=request.headers.get("range"))


@router.get("/media/{target_id}/i{item}/{exp}/{sig}")
async def media_item(target_id: int, item: int, exp: int, sig: str, request: Request,
                     db: AsyncSession = Depends(get_db)):
    """Élément `item` d'un carrousel (lien signé, comme /media/{cible}/…)."""
    sig = sig.rsplit(".", 1)[0]
    if not cm.check_media_link(target_id, exp, sig, item):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Introuvable")
    t = await db.get(CmTarget, target_id)
    post = await db.get(CmPost, t.post_id) if t is not None else None
    items = (post.items or []) if post is not None else []
    it = items[item] if 0 <= item < len(items) else None
    if t is None or not _pulls_media(t.platform) or t.status != T_PUBLISHING or not it \
            or not cm.has_file(it.get("path")):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Introuvable")
    pulled = await _pulled_image(t.platform, it["path"], it.get("mime"))
    if pulled is not None:
        return pulled
    return await cm_post_store.file_response(it["path"], it.get("mime") or "video/mp4",
                                             headers={"Cache-Control": "private, no-store"},
                                             byte_range=request.headers.get("range"))


def _serves_cover(platform: str) -> bool:
    """Couverture téléchargée par la plateforme par lien signé (Instagram)."""
    a = platforms.find(platform)
    return a is not None and a.serves_cover


@router.get("/cover/{target_id}/{exp}/{sig}")
async def cover(target_id: int, exp: int, sig: str, request: Request, db: AsyncSession = Depends(get_db)):
    sig = sig.rsplit(".", 1)[0]
    if not cm.check_cover_link(target_id, exp, sig):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Introuvable")
    t = await db.get(CmTarget, target_id)
    post = await db.get(CmPost, t.post_id) if t is not None else None
    if t is None or not _serves_cover(t.platform) or t.status != T_PUBLISHING or post is None \
            or not cm.has_file(post.cover_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Introuvable")
    return await cm_post_store.file_response(post.cover_path, cm.image_mime(post.cover_path),
                                             headers={"Cache-Control": "private, no-store"},
                                             byte_range=request.headers.get("range"))
