"""Fichiers des nouveautés : envoi par morceaux (le nginx de cm refuse un corps de plus de 10 Mo), contrôle du
contenu, lecture publique par un nom impossible à deviner (balises img et video, lecteur de l'app)."""
import asyncio
import json
import re
import shutil
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageOps
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.cm.apps.admin.changelog import article
from src.cm.apps.admin.changelog.errors import ChangelogError
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm_admin import CmChangelogEntry, CmChangelogMedia
from src.services.cm_service import DISK_MARGIN
from src.services.media_cmd import media_cmd

SUBDIR = "changelog"
MB = 1024 * 1024
CHUNK_BYTES = 8 * MB
UNUSED_AFTER = timedelta(days=1)
UNFINISHED_AFTER = timedelta(hours=1)
FFMPEG_TIMEOUT_S = 60
POSTER_AT_S = 1.0
PUBLIC_BASE = "/api/cm/changelog/media"
_LOCK = 0x6E6577735F6D6564             # pg_advisory_xact_lock : place des fichiers (« news_med »)
_MIME = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "gif": "image/gif", "mp4": "video/mp4"}
# MPO : JPEG de téléphone qui embarque une seconde image (profondeur, HDR) ; la première suffit.
_PILLOW = {"PNG": "png", "JPEG": "jpg", "MPO": "jpg", "WEBP": "webp", "GIF": "gif"}
_NAME = re.compile(r"^([0-9a-f]{32})\.(png|jpg|webp|gif|mp4)$")
_UNSAFE = re.compile(r"[^\w.\- ()]+")

BAD_TYPE = "Type de fichier refusé : PNG, JPEG, WebP, GIF ou vidéo MP4 (H.264)."
NOT_FOUND = "Fichier introuvable."


def _root() -> Path:
    return Path(settings.CM_MEDIA_DIR) / SUBDIR


def _part(m: CmChangelogMedia) -> Path:
    return _root() / f"{m.key}.part"


def _remove(m: CmChangelogMedia) -> None:
    for path in _root().glob(f"{m.key}.*"):
        path.unlink(missing_ok=True)


def out(m: CmChangelogMedia) -> dict:
    return {"id": m.id, "filename": m.filename, "size": m.size, "kind": m.kind, "width": m.width, "height": m.height,
            "url": f"{PUBLIC_BASE}/{m.key}.{m.ext}",
            "poster": f"{PUBLIC_BASE}/{m.key}.jpg" if m.kind == "video" else None}


async def files(db: AsyncSession, ids: Iterable[int]) -> dict[int, dict]:
    """Fichiers prêts, par identifiant."""
    wanted = set(ids)
    if not wanted:
        return {}
    rows = await db.execute(select(CmChangelogMedia).where(CmChangelogMedia.id.in_(wanted),
                                                           CmChangelogMedia.kind.is_not(None)))
    return {m.id: out(m) for m in rows.scalars()}


async def start(db: AsyncSession, filename: str, size: int, user_id: int) -> CmChangelogMedia:
    """Réserve la place d'un fichier. Pas de commit."""
    if size > settings.CM_NEWS_FILE_MAX_MB * MB:
        raise ChangelogError(f"Fichier trop lourd ({settings.CM_NEWS_FILE_MAX_MB} Mo au plus).", 413)
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK})
    used = int(await db.scalar(select(func.coalesce(func.sum(CmChangelogMedia.size), 0))) or 0)
    if used + size > settings.CM_NEWS_MEDIA_MAX_MB * MB:
        raise ChangelogError("L'espace réservé aux fichiers des nouveautés est plein : supprimez des nouveautés.", 507)
    _root().mkdir(parents=True, exist_ok=True, mode=0o700)
    if shutil.disk_usage(_root()).free < size + DISK_MARGIN:
        raise ChangelogError("Envoi impossible pour le moment (capacité temporairement atteinte). Réessayez plus tard.", 503)
    name = _UNSAFE.sub("_", Path(filename.replace("\\", "/")).name).strip(" ._") or "fichier"
    m = CmChangelogMedia(key=uuid.uuid4().hex, filename=name, size=size, uploaded_by=user_id, created_at=utcnow())
    db.add(m)
    await db.flush()
    _part(m).touch(mode=0o600)
    return m


async def append(db: AsyncSession, media_id: int, offset: int, data: bytes) -> CmChangelogMedia:
    """Ajoute un morceau ; le dernier contrôle et range le fichier (`kind` posé). Un morceau déjà reçu peut revenir : le
    client le renvoie quand la réponse s'est perdue. Pas de commit, sauf pour effacer un fichier refusé."""
    m = await db.get(CmChangelogMedia, media_id, with_for_update=True)
    if m is not None and m.kind is not None and offset + len(data) == m.size:
        return m
    if m is None or m.kind is not None:
        raise ChangelogError(NOT_FOUND, 404)
    path = _part(m)
    have = path.stat().st_size if path.is_file() else -1
    if have < offset:
        raise ChangelogError("Envoi interrompu : recommencez.", 409)
    if offset + len(data) > m.size:
        raise ChangelogError("Fichier plus gros qu'annoncé.")
    with path.open("r+b") as f:
        f.truncate(offset)
        f.seek(offset)
        f.write(data)
    if offset + len(data) == m.size:
        try:
            await _finish(m, path)
        except ChangelogError:
            _remove(m)
            await db.delete(m)
            await db.commit()
            raise
    return m


async def _finish(m: CmChangelogMedia, part: Path) -> None:
    with part.open("rb") as f:
        head = f.read(12)
    if head[4:8] == b"ftyp":
        await _video(m, part)
        return
    try:
        ext, animated, m.width, m.height = await asyncio.to_thread(_image, part)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise ChangelogError(BAD_TYPE, 415) from e
    m.ext = ext
    m.kind = "gif" if animated else "image"
    part.replace(_root() / f"{m.key}.{m.ext}")


def _image(path: Path) -> tuple[str, bool, int, int]:
    """Image contrôlée ; une photo perd ses métadonnées (position GPS, date), car le fichier est public."""
    with Image.open(path) as im:
        im.load()
        fmt = im.format or ""
        if fmt not in _PILLOW:
            raise ValueError(fmt)
        animated = fmt != "MPO" and bool(getattr(im, "is_animated", False))
        if animated or not (fmt == "MPO" or im.getexif() or "xmp" in im.info):
            return _PILLOW[fmt], animated, *im.size
        clean = ImageOps.exif_transpose(im)
        clean.info.pop("xmp", None)
        profile = im.info.get("icc_profile")
    clean.save(path, "JPEG" if fmt == "MPO" else fmt, quality=92, icc_profile=profile, exif=b"")
    return _PILLOW[fmt], False, *clean.size


async def _video(m: CmChangelogMedia, part: Path) -> None:
    """MP4 (H.264) remis à plat sans réencodage : le lecteur démarre sans attendre la fin du fichier."""
    probe = json.loads(await _run(media_cmd("ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json",
                                            str(part))) or b"{}")
    stream = next((s for s in probe.get("streams") or [] if s.get("codec_type") == "video"), None)
    if stream is None or stream.get("codec_name") != "h264" or stream.get("pix_fmt") not in ("yuv420p", "yuvj420p"):
        raise ChangelogError(BAD_TYPE, 415)
    dest, poster = _root() / f"{m.key}.mp4", _root() / f"{m.key}.jpg"
    await _run(media_cmd("ffmpeg", "-v", "error", "-y", "-i", str(part), "-map", "0:v:0", "-map", "0:a:0?",
                         "-c:v", "copy", "-c:a", "aac", "-map_metadata", "-1", "-movflags", "+faststart", str(dest)))
    duration = float((probe.get("format") or {}).get("duration") or 0)
    await _run(media_cmd("ffmpeg", "-v", "error", "-y", "-ss", f"{min(POSTER_AT_S, duration / 2):.2f}", "-i", str(dest),
                         "-frames:v", "1", "-q:v", "3", str(poster)))
    if not poster.is_file():
        raise ChangelogError(BAD_TYPE, 415)
    with Image.open(poster) as im:
        m.width, m.height = im.size
    m.ext, m.kind = "mp4", "video"
    part.unlink(missing_ok=True)


async def _run(cmd: list[str]) -> bytes:
    proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        stdout, _ = await asyncio.wait_for(proc.communicate(), FFMPEG_TIMEOUT_S)
    except asyncio.TimeoutError as e:
        proc.kill()
        await proc.wait()
        raise ChangelogError("Vidéo trop longue à traiter.", 413) from e
    if proc.returncode != 0:
        raise ChangelogError(BAD_TYPE, 415)
    return stdout


def public_file(name: str) -> tuple[Path, str]:
    """Fichier servi et son type ; ChangelogError 404 pour tout autre nom."""
    match = _NAME.match(name)
    path = _root() / name
    if match is None or not path.is_file():
        raise ChangelogError(NOT_FOUND, 404)
    return path, _MIME[match[2]]


async def drop_unused(db: AsyncSession) -> None:
    """Efface les fichiers d'aucune nouveauté, un jour après leur envoi (une rédaction en cours garde les siens), et les
    envois restés en route au bout d'une heure."""
    used: set[int] = set()
    for cover, blocks in await db.execute(select(CmChangelogEntry.cover, CmChangelogEntry.blocks)):
        used |= article.media_ids(cover, blocks)
    now = utcnow()
    old = (await db.execute(select(CmChangelogMedia).where(or_(
        CmChangelogMedia.created_at < now - UNUSED_AFTER,
        and_(CmChangelogMedia.kind.is_(None), CmChangelogMedia.created_at < now - UNFINISHED_AFTER))))).scalars().all()
    unused = [m for m in old if m.id not in used]
    for m in unused:
        await db.delete(m)
    await db.commit()
    for m in unused:
        _remove(m)
