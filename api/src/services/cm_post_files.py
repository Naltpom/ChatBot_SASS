"""Fichiers reçus d'une publication de cm, vérifiés pour chaque compte.

- `_check_file` : type et durée d'une photo, d'une story, d'un son ou d'une vidéo, refusé si un compte ne l'accepte pas.
- `_check_carousel` : chaque élément d'un carrousel reçu en entier, vérifié puis renommé à son extension.
- `_media_refused` : fichiers déjà reçus vérifiés pour des cibles ajoutées ensuite.
- `_cancel` : publication annulée, fichier effacé, cibles en échec avec leur raison, sans commit.
- `_reject` : `_cancel` en `invalid_video`, commit, puis HTTPException.
"""
from __future__ import annotations

import os
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.cm import (
    POST_CANCELLED,
    POST_KIND_AUDIO,
    POST_KIND_CAROUSEL,
    POST_KIND_IMAGE,
    POST_KIND_STORY,
    POST_KIND_VIDEO,
    CmPost,
    CmTarget,
)
from src.services import cm_jobs
from src.services import cm_post_store
from src.services import cm_service as cm
from src.services import platforms
from src.services.platforms import podcast as podcast_adapter
from src.services.video_probe import ProbeError, probe


async def _cancel(db: AsyncSession, post: CmPost, code: str, message: str) -> None:
    post.status = POST_CANCELLED
    await cm_post_store.release_media(db, post, "refused")
    for t in (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars().all():
        cm_jobs.fail_target(t, code, message)


async def _reject(db: AsyncSession, post: CmPost, message: str, http: int = 400):
    await _cancel(db, post, "invalid_video", message)
    await db.commit()
    raise HTTPException(http, message)


def _final_path(path: str, mime: Optional[str]) -> str:
    ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "audio/mpeg": ".mp3",
           "audio/x-m4a": ".m4a"}.get(mime or "", ".mp4")
    return path[:-5] + ext if path.endswith(".part") else path


async def _check_file(db: AsyncSession, post: CmPost, path: str, size: int, kind: str, targets, tenant) -> tuple:
    """(type MIME, durée) d'un fichier reçu, vérifié pour chaque compte ; sinon la publication est refusée.
    Story : une photo ou une vidéo (reconnue à ses premiers octets), vérifiée par les règles de story. Son : MP3, ou AAC
    dans un M4A, sans image vidéo (gardé tel quel dans le flux du podcast)."""
    if kind == POST_KIND_AUDIO:
        mime, duration, err = await podcast_adapter.check_audio_file(path)
        if err:
            await _reject(db, post, err)
        return mime, duration
    if kind == POST_KIND_STORY:
        with open(path, "rb") as f:
            k = cm.media_image_kind(f.read(16))
        if k is not None:
            mime, duration = f"image/{k}", None
        else:
            try:
                video = probe(path)
            except ProbeError as e:
                await _reject(db, post, f"Fichier refusé : {e}.")
            mime, duration = video.mime_type, video.duration_sec
        for t in targets:
            acc = await cm.get_account(db, tenant, t.platform, t.account_id)
            err = cm.check_story_for(t.platform, acc, mime, duration, size)
            if err:
                await _reject(db, post, err)
        return mime, duration
    if kind == POST_KIND_IMAGE:
        with open(path, "rb") as f:
            k = cm.media_image_kind(f.read(16))
        if k is None:
            await _reject(db, post, "Image refusée : JPEG, PNG ou WebP seulement.")
        mime = f"image/{k}"
        for t in targets:
            err = cm.check_image_for(t.platform, mime, size)
            if err:
                await _reject(db, post, err)
        return mime, None
    try:
        video = probe(path)
    except ProbeError as e:
        await _reject(db, post, f"Vidéo refusée : {e}.")
    for t in targets:
        acc = await cm.get_account(db, tenant, t.platform, t.account_id)
        err = cm.check_video_for(t.platform, acc, video.mime_type, video.duration_sec, size)
        if err:
            await _reject(db, post, err)
    return video.mime_type, video.duration_sec


async def _check_carousel(db: AsyncSession, tenant, post: CmPost, targets) -> None:
    """Carrousel : chaque élément reçu en entier, image (JPEG, PNG) ou vidéo valable pour chaque compte."""
    items = [dict(it) for it in (post.items or [])]
    if any(int(it.get("received") or 0) != int(it.get("size") or 0) or not it.get("path") for it in items):
        raise HTTPException(status.HTTP_409_CONFLICT, "Les fichiers du carrousel n'ont pas tous été reçus.")
    for it in items:
        if os.path.getsize(it["path"]) != it["size"]:
            await _reject(db, post, "Taille d'un fichier reçu incorrecte : relancez la publication.")
        with open(it["path"], "rb") as f:
            is_image = cm.media_image_kind(f.read(16)) is not None
        if not is_image:
            # Plusieurs photos (Facebook) : pas de vidéo parmi les éléments.
            for t in targets:
                a = platforms.find(t.platform)
                if a is not None and not a.carousel_videos:
                    await _reject(db, post, f"{a.label} : photos seulement dans un carrousel (pas de vidéo).")
        mime, duration = await _check_file(db, post, it["path"], it["size"],
                                           POST_KIND_IMAGE if is_image else POST_KIND_VIDEO, targets, tenant)
        final = _final_path(it["path"], mime)
        os.replace(it["path"], final)
        it.update(path=final, mime=mime, duration=round(duration, 2) if duration is not None else None)
    post.items = items


async def _media_refused(db: AsyncSession, tenant, post: CmPost, targets) -> Optional[str]:
    """Fichiers déjà reçus (post READY) d'une photo, d'une story ou d'un carrousel, vérifiés pour des cibles ajoutées
    ensuite (POST /posts/{id}/targets) : message d'erreur, sinon None. La vidéo garde ses contrôles (_plan_targets)."""
    for t in targets:
        if post.kind == POST_KIND_IMAGE and post.mime_type:
            err = cm.check_image_for(t.platform, post.mime_type, post.video_size or 0)
        elif post.kind == POST_KIND_STORY and post.mime_type:
            acc = await cm.get_account(db, tenant, t.platform, t.account_id)
            err = cm.check_story_for(t.platform, acc, post.mime_type, post.duration_sec, post.video_size or 0)
        elif post.kind == POST_KIND_CAROUSEL:
            a = platforms.find(t.platform)
            err = None
            for it in post.items or []:
                mime = it.get("mime") or ""
                if not mime.startswith("image/") and a is not None and not a.carousel_videos:
                    err = f"{a.label} : photos seulement dans un carrousel (pas de vidéo)."
                elif mime.startswith("image/"):
                    err = cm.check_image_for(t.platform, mime, int(it.get("size") or 0))
                if err:
                    break
        else:
            err = None
        if err:
            return err
    return None
