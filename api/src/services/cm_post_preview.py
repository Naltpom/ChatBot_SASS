"""Miniature d'une publication gardée en base (`cm_post_previews`) : WebP inscrit dans 480×854, 60 Ko au plus, avec
sa largeur et sa hauteur. Elle sert l'aperçu, et de miniature à une vidéo perdue partout ; jamais de fichier principal.

Source, selon la nature (texte, sondage, texte long, fil : aucune) :
- vidéo et story en vidéo : la couverture (serveur, archive du Drive, image du dossier de la bibliothèque), sinon
  l'image de la vidéo du serveur à l'instant choisi (début de la vidéo sans instant) ;
- image et story en photo : l'image (serveur, sinon archive du Drive) ;
- carrousel : la première diapo (image, ou première image d'une vidéo du serveur ; image archivée) ;
- son : la couverture, sinon l'image de son épisode de podcast ;
- en dernier, la miniature relevée sur la plateforme.
Une vidéo n'est jamais relue depuis le Drive pour cela.

- `refresh` : (re)faite depuis la meilleure source ; `refresh_detached` : dans sa propre session, après la réponse
  à la réception ou au remplacement du fichier ou de la couverture.
- `ensure` : celle en base, sinon faite tout de suite (GET /posts/{id}/preview).
- `backfill` : miniatures manquantes, `python -m src.services.cm_post_preview rattrapage` au déploiement.
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
from typing import Optional

import httpx
from PIL import Image, ImageOps
from sqlalchemy import exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.models.cm import (
    POST_KIND_AUDIO, POST_KIND_CAROUSEL, POST_KIND_VIDEO, POST_READY, TEXT_POST_KINDS, CmAsset, CmPost, CmTarget,
    CmVideo,
)
from src.models.cm_podcast import CmPodcastEpisode
from src.models.cm_post_preview import CmPostPreview
from src.services import cm_service as cm
from src.services import gdrive_service as gd
from src.services import platforms
from src.services.safe_fetch import FetchError, download

logger = logging.getLogger(__name__)

MAX_WIDTH, MAX_HEIGHT = 480, 854
MAX_BYTES = 60 * 1024
QUALITY, QUALITY_MIN, QUALITY_STEP = 70, 40, 10
SHRINK = 0.8
DRIVE_IMAGE_MAX = 30 * 1024 * 1024
FRAME_TIMEOUT_S = 60
PLATFORM_TIMEOUT_S = 15
BACKFILL_BATCH = 100
MIME = "image/webp"

SOURCE_COVER = "cover"
SOURCE_IMAGE = "image"
SOURCE_ITEM = "item"
SOURCE_FRAME = "frame"
SOURCE_EPISODE = "episode"
SOURCE_PLATFORM = "platform"


def chosen_ms(targets: list[CmTarget]) -> Optional[int]:
    """Instant de la miniature choisi dans la vidéo (TikTok cover_timestamp_ms, sinon Instagram thumb_offset_ms :
    options `thumbnail_option` des plateformes, ordre du registre)."""
    for key in [a.thumbnail_option for a in platforms.ALL if a.thumbnail_option]:
        for t in targets:
            v = (t.options or {}).get(key)
            if v is not None:
                try:
                    return max(0, int(v))
                except (TypeError, ValueError):
                    pass
    return None


def encode(path: str) -> tuple[bytes, int, int]:
    """(WebP, largeur, hauteur) de l'image `path` inscrite dans MAX_WIDTH × MAX_HEIGHT, orientation EXIF appliquée :
    qualité baissée par paliers jusqu'à QUALITY_MIN, puis image réduite, jusqu'à tenir dans MAX_BYTES."""
    with Image.open(path) as src:
        src.draft("RGB", (MAX_WIDTH * 2, MAX_HEIGHT * 2))
        im = ImageOps.exif_transpose(src)
        im = im.convert("RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB")
    im.thumbnail((MAX_WIDTH, MAX_HEIGHT), Image.Resampling.LANCZOS)
    while True:
        for quality in range(QUALITY, QUALITY_MIN - 1, -QUALITY_STEP):
            buf = BytesIO()
            im.save(buf, "WEBP", quality=quality, method=4)
            if buf.tell() <= MAX_BYTES:
                return buf.getvalue(), im.width, im.height
        im = im.resize((max(1, round(im.width * SHRINK)), max(1, round(im.height * SHRINK))), Image.Resampling.LANCZOS)


def _on_disk(path: Optional[str]) -> bool:
    return bool(path) and os.path.exists(path)


@dataclass
class _Sources:
    """Ce que la base dit des sources possibles, lu avant tout calcul (aucune transaction ouverte pendant ffmpeg,
    le Drive ou la plateforme)."""
    kind: str
    mime: str
    media: Optional[str]
    cover: Optional[str]
    drive_main: Optional[str]
    drive_covers: list[str]
    first_item: dict
    drive_first_item: Optional[str]
    ms: int
    episode_images: list[str]
    platform_url: Optional[str]


async def _sources(db: AsyncSession, post: CmPost, targets: list[CmTarget]) -> _Sources:
    a = post.archive or {}
    asset = await db.get(CmAsset, post.asset_id) if post.asset_id else None
    target_ids = [t.id for t in targets] or [0]
    items = post.items or []
    archived = a.get("items") or []
    episode_images = []
    if post.kind == POST_KIND_AUDIO:
        episode_images = list((await db.execute(select(CmPodcastEpisode.image_path).where(
            CmPodcastEpisode.target_id.in_(target_ids), CmPodcastEpisode.image_path.is_not(None)))).scalars())
    platform_url = (await db.execute(select(CmVideo.thumbnail_url).where(
        CmVideo.target_id.in_(target_ids), CmVideo.thumbnail_url.is_not(None)).limit(1))).scalar_one_or_none()
    first = items[0] if items and isinstance(items[0], dict) else {}
    first_archived = archived[0] if archived and isinstance(archived[0], dict) else {}
    return _Sources(
        kind=post.kind or POST_KIND_VIDEO, mime=post.mime_type or "", media=post.media_path, cover=post.cover_path,
        drive_main=a.get("video_id"), drive_covers=[c for c in (a.get("cover_id"), asset and asset.cover_file_id) if c],
        first_item=first, drive_first_item=first_archived.get("id"), ms=chosen_ms(targets) or 0,
        episode_images=episode_images, platform_url=platform_url)


def _scratch(scratch: list[str], ext: str) -> str:
    path = str(cm.media_dir() / f"preview-{uuid.uuid4().hex}.{ext}")
    scratch.append(path)
    return path


async def _frame(video: Optional[str], ms: int, scratch: list[str]) -> Optional[str]:
    """Image de la vidéo du serveur à `ms` (au début si la vidéo est plus courte)."""
    if not _on_disk(video):
        return None
    for at in dict.fromkeys((ms, 0)):
        out = _scratch(scratch, "jpg")
        try:
            proc = await asyncio.create_subprocess_exec(
                "ffmpeg", "-v", "error", "-y", "-ss", f"{at / 1000:.3f}", "-i", video, "-frames:v", "1", "-q:v", "3", out,
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        except OSError:
            return None
        try:
            await asyncio.wait_for(proc.wait(), FRAME_TIMEOUT_S)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return None
        if os.path.exists(out) and os.path.getsize(out) > 0:
            return out
    return None


async def _drive_image(file_id: Optional[str], max_bytes: int, scratch: list[str]) -> Optional[str]:
    if not file_id or not gd.is_enabled():
        return None
    out = _scratch(scratch, "img")
    try:
        await gd.download(file_id, out, max_bytes)
    except (gd.DriveError, httpx.HTTPError, OSError) as e:
        logger.info("cm : image %s du Drive illisible pour la miniature (%s)", file_id, getattr(e, "code", type(e).__name__))
        return None
    return out if os.path.getsize(out) > 0 else None


async def _platform_image(url: Optional[str], scratch: list[str]) -> Optional[str]:
    if not url:
        return None
    out = _scratch(scratch, "img")
    try:
        await download(url, out, cm.COVER_MAX_BYTES, ("image/",), timeout=PLATFORM_TIMEOUT_S)
    except FetchError as e:
        logger.info("cm : miniature de la plateforme illisible (%s)", type(e).__name__)
        return None
    return out


def _tag(path: Optional[str], source: str) -> Optional[tuple[str, str]]:
    return (path, source) if path else None


async def _cover(s: _Sources, scratch: list[str]) -> Optional[tuple[str, str]]:
    if _on_disk(s.cover):
        return s.cover, SOURCE_COVER
    for file_id in s.drive_covers:
        path = await _drive_image(file_id, cm.COVER_MAX_BYTES, scratch)
        if path:
            return path, SOURCE_COVER
    return None


async def _first_item(s: _Sources, scratch: list[str]) -> Optional[tuple[str, str]]:
    path, image = s.first_item.get("path"), (s.first_item.get("mime") or "").startswith("image/")
    if _on_disk(path):
        return _tag(path if image else await _frame(path, 0, scratch), SOURCE_ITEM)
    return _tag(await _drive_image(s.drive_first_item, DRIVE_IMAGE_MAX, scratch), SOURCE_ITEM) if image else None


async def _pick(s: _Sources, scratch: list[str]) -> Optional[tuple[str, str]]:
    """(image locale, source) de la meilleure source, ou None."""
    if s.kind in TEXT_POST_KINDS:
        return None
    if s.kind == POST_KIND_AUDIO:
        found = await _cover(s, scratch) or _tag(next((p for p in s.episode_images if _on_disk(p)), None), SOURCE_EPISODE)
    elif s.kind == POST_KIND_CAROUSEL:
        found = await _first_item(s, scratch)
    elif s.mime.startswith("image/"):
        local = s.media if _on_disk(s.media) else None
        found = _tag(local or await _drive_image(s.drive_main, DRIVE_IMAGE_MAX, scratch), SOURCE_IMAGE)
    else:
        found = await _cover(s, scratch) or _tag(await _frame(s.media, s.ms, scratch), SOURCE_FRAME)
    return found or _tag(await _platform_image(s.platform_url, scratch), SOURCE_PLATFORM)


def _fingerprint(post: CmPost) -> tuple:
    items = tuple(it.get("path") for it in (post.items or []) if isinstance(it, dict))
    return post.cover_path, post.media_path, post.mime_type, items


async def _store(db: AsyncSession, post_id: int, seen: tuple, data: bytes, width: int, height: int,
                 source: str) -> bool:
    """Écrit la miniature si la couverture et les fichiers sont ceux d'où elle vient : sinon le changement a lancé
    sa propre mise à jour, que celle-ci ne doit pas écraser. Commit fait."""
    post = (await db.execute(select(CmPost).where(CmPost.id == post_id).with_for_update(read=True)
                             .execution_options(populate_existing=True))).scalar_one_or_none()
    if post is None or _fingerprint(post) != seen:
        await db.commit()
        return False
    values = {"mime": MIME, "width": width, "height": height, "data": data, "source": source, "updated_at": utcnow()}
    try:
        await db.execute(insert(CmPostPreview).values(post_id=post_id, **values)
                         .on_conflict_do_update(index_elements=[CmPostPreview.post_id], set_=values))
        await db.commit()
    except IntegrityError:          # publication supprimée pendant l'écriture
        await db.rollback()
        return False
    return True


async def refresh(db: AsyncSession, post_id: int) -> Optional[str]:
    """(Re)fait la miniature depuis la meilleure source ; rend sa source, ou None (aucune source, publication pas
    prête ou sans fichier : celle déjà en base reste). La session ne doit avoir aucune écriture en attente ; commit
    fait."""
    post = await db.get(CmPost, post_id, populate_existing=True)
    if post is None or post.status != POST_READY or post.kind in TEXT_POST_KINDS:
        await db.commit()
        return None
    targets = list((await db.execute(select(CmTarget).where(CmTarget.post_id == post_id))).scalars())
    sources, seen = await _sources(db, post, targets), _fingerprint(post)
    await db.commit()
    scratch: list[str] = []
    try:
        picked = await _pick(sources, scratch)
        if picked is None:
            return None
        try:
            data, width, height = await asyncio.to_thread(encode, picked[0])
        except Exception as e:          # noqa: BLE001 — image illisible : pas de miniature, rien d'autre ne casse
            logger.info("cm : miniature de la publication %s impossible (%s)", post_id, type(e).__name__)
            return None
    finally:
        for path in scratch:
            cm.unlink_quiet(path)
    return picked[1] if await _store(db, post_id, seen, data, width, height, picked[1]) else None


async def refresh_detached(bind: AsyncEngine, post_id: int) -> None:
    """`refresh` dans sa propre session sur le moteur `bind`, lancé après la réponse (la requête n'attend ni ffmpeg
    ni le Drive) ou par un travail de fond. Ne lève jamais : une miniature manquée est refaite à la première lecture
    ou par le rattrapage."""
    try:
        async with async_sessionmaker(bind, class_=AsyncSession, expire_on_commit=False)() as db:
            await refresh(db, post_id)
    except Exception:           # noqa: BLE001 — journalisée, rien d'autre ne dépend de la miniature
        logger.exception("cm : miniature de la publication %s en échec", post_id)


async def ensure(db: AsyncSession, post: CmPost) -> Optional[CmPostPreview]:
    """Miniature en base de la publication, faite tout de suite si elle manque (sources du serveur, images du Drive,
    miniature de la plateforme : jamais une vidéo relue depuis le Drive). None : aucune source."""
    row = await db.get(CmPostPreview, post.id)
    if row is None and await refresh(db, post.id):
        row = await db.get(CmPostPreview, post.id, populate_existing=True)
    return row


def version(updated_at: datetime) -> int:
    """`v` de l'adresse de la miniature : sa date, en millisecondes depuis l'époque Unix (change quand elle est refaite)."""
    return int(updated_at.replace(tzinfo=timezone.utc).timestamp() * 1000)


def etag(row: CmPostPreview) -> str:
    return f'"{row.post_id}-{version(row.updated_at)}-{len(row.data)}"'


async def previews_out(db: AsyncSession, post_ids: list[int]) -> dict[int, dict]:
    """`preview` des publications qui ont une miniature en base : {url, width, height}, sans lire les octets."""
    if not post_ids:
        return {}
    rows = (await db.execute(select(CmPostPreview.post_id, CmPostPreview.width, CmPostPreview.height,
                                    CmPostPreview.updated_at).where(CmPostPreview.post_id.in_(post_ids)))).all()
    return {pid: {"url": f"/api/cm/posts/{pid}/preview?v={version(at)}", "width": w, "height": h}
            for pid, w, h, at in rows}


async def backfill(db: AsyncSession) -> dict[str, int]:
    """Miniatures manquantes des publications prêtes à fichier, par lots : {"made", "present", "no_source"}. Relancé,
    il ne refait rien de ce qui est en base ; une publication sans source est retentée."""
    has = exists().where(CmPostPreview.post_id == CmPost.id)
    eligible = (CmPost.status == POST_READY, CmPost.kind.not_in(TEXT_POST_KINDS))
    present = (await db.execute(select(func.count()).select_from(CmPost).where(*eligible, has))).scalar() or 0
    made = no_source = last = 0
    while True:
        ids = list((await db.execute(select(CmPost.id).where(*eligible, ~has, CmPost.id > last)
                                     .order_by(CmPost.id).limit(BACKFILL_BATCH))).scalars())
        await db.commit()
        if not ids:
            break
        for post_id in ids:
            if await refresh(db, post_id):
                made += 1
            else:
                no_source += 1
        last = ids[-1]
    return {"made": made, "present": present, "no_source": no_source}


async def _main(argv: list[str]) -> int:
    if argv != ["rattrapage"]:
        print("usage : python -m src.services.cm_post_preview rattrapage", file=sys.stderr)
        return 2
    async with AsyncSessionLocal() as db:
        counts = await backfill(db)
    print(f"miniatures faites : {counts['made']}, déjà là : {counts['present']}, sans source : {counts['no_source']}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(_main(sys.argv[1:])))
