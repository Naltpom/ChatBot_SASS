"""Gestion des réseaux sociaux (cm.chapote.fr) : règles et outils communs.

- Comptes : lecture uniforme des comptes TikTok, YouTube, Instagram, Threads et Pages Facebook d'un tenant.
- Options d'une cible : validées et normalisées par plateforme (mêmes règles que
  les modules TikTok et YouTube de l'Espace client).
- Fichiers des publications : dans CM_MEDIA_DIR, ou dans le magasin de médias si CM_MEDIA_STORE=s3 (chemins
  `s3:<clé>`), jusqu'à la fin de leurs publications ; Meta les télécharge par un lien temporaire (présigné pour un
  objet du magasin, sauf CM_MEDIA_PROXY : lien signé de l'API, qui relaie le contenu).
- Statistiques : relevé d'un compte (abonnés, vues, j'aime, vidéos récentes).

Ce qui diffère d'une plateforme à l'autre (noms, options, contrôles de la vidéo, relevé…) est porté par les
adaptateurs du registre (services/platforms) ; ce module garde les règles communes et ses anciens noms
(MODELS, ACCOUNT_LABEL, PLATFORM_NAME, SERVICES, IG_USERNAME, LANG, threads_len…), ré-exportés tels quels.
"""
import asyncio
import hashlib
import hmac
import logging
import os
import shutil
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
from fastapi import HTTPException, status
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import (
    STATS_EXPORT,
    CmAccountStat,
    CmPost,
    CmTarget,
    CmRemovedVideo,
    CmVideo,
    InstagramAccount,
)
from src.models.cm_media import KIND_DELETE, CmMediaObject
from src.services import cm_media_store as store
from src.services import platforms
# Utilitaires génériques déplacés dans le paquet des plateformes, ré-exportés ici sous leurs anciens noms (mêmes
# objets) : les adaptateurs, les routeurs et les tests les lisent encore par `cm.<nom>`.
from src.services.platforms.base import _bool, _cover_ms, _link, _slugify, _utf16_len, _with_hashtags, bad  # noqa: F401
from src.services.platforms.instagram import (  # noqa: F401
    HISTORY_CHUNK_DAYS,
    HISTORY_MAX_DAYS,
    IG_MEDIA_MAX,
    IG_MENTION,
    IG_USERNAME,
)
from src.services.platforms.threads import threads_len  # noqa: F401
from src.services.platforms.youtube import LANG  # noqa: F401

logger = logging.getLogger(__name__)

PART_SIZE = 8 * 1024 * 1024
DISK_MARGIN = 2 * 1024 * 1024 * 1024
MAX_SCHEDULE_AHEAD = timedelta(days=180)
MEDIA_LINK_TTL = timedelta(hours=2)

# Anciens dictionnaires par plateforme, construits depuis le registre (même ordre, mêmes valeurs) : gardés pour
# les appelants qui les lisent encore (routeurs, autres services).
MODELS = platforms.mapping("model")
ACCOUNT_LABEL = platforms.mapping("account_label")
PLATFORM_NAME = platforms.labels()
# Service de chaque plateforme (clear_tokens, ReconnectRequired…).
SERVICES = platforms.mapping("service")


def service(platform: str):
    """Module client de la plateforme ; KeyError (UnknownPlatform) si elle est inconnue, comme avant."""
    return platforms.get(platform).service


def _adapter(platform: str, default: str):
    """Adaptateur de `platform` ; plateforme inconnue : celui de `default`, qui reproduit l'ancienne branche
    « sinon » de la fonction appelante (Instagram ou YouTube selon la fonction : voir chaque appel)."""
    return platforms.find(platform) or platforms.get(default)


def to_utc_naive(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() + "Z" if dt else None


# --------------------------------------------------------------------------
# Comptes
# --------------------------------------------------------------------------

def account_name(platform: str, acc) -> Optional[str]:
    if acc is None:
        return None
    # Plateforme inconnue : ancienne branche « sinon » (forme Instagram).
    return _adapter(platform, "instagram").account_name(acc)


def account_slug(platform: str, acc) -> str:
    """Nom lisible et stable d'un compte : « instagram:@ghosthands.music », « tiktok:@pseudo »,
    « youtube:@chaine ». À défaut de pseudo connu : le nom, simplifié."""
    # Plateforme inconnue : ancienne branche « sinon » (forme YouTube).
    handle = _adapter(platform, "youtube").slug_handle(acc)
    return f"{platform}:@{handle.lower()}"


def same_slug(slug: str, platform: str, acc) -> bool:
    p, _, h = (slug or "").strip().lower().partition(":")
    return p == platform and h.lstrip("@") == account_slug(platform, acc).split(":@", 1)[1]


def account_avatar(platform: str, acc) -> Optional[str]:
    # Plateforme inconnue : ancienne branche « sinon » (colonne d'Instagram).
    return _adapter(platform, "instagram").avatar(acc)


def stats_available(platform: str, acc) -> bool:
    a = platforms.find(platform)
    return a.stats_available(acc) if a is not None else True     # inconnue : ancienne branche « sinon » (True)


def can_publish(platform: str, acc) -> bool:
    if acc is None or acc.revoked_at is not None or acc.needs_reconnect:
        return False
    # Plateforme inconnue : ancienne branche « sinon » (règle Instagram).
    return _adapter(platform, "instagram").can_publish(acc)


def account_view(platform: str, acc, stat: Optional[CmAccountStat] = None,
                 previous: Optional[CmAccountStat] = None) -> dict:
    out: dict[str, Any] = {
        "platform": platform,
        "id": acc.id,
        "name": account_name(platform, acc), "slug": account_slug(platform, acc),
        "avatar_url": account_avatar(platform, acc),
        "needs_reconnect": bool(acc.needs_reconnect),
        # connected | update_permissions | expired | disconnected (services/cm_account_data.py).
        "status": account_status(platform, acc),
        "disconnected_at": iso(acc.revoked_at),
        "can_publish": can_publish(platform, acc) and acc.revoked_at is None,
        # Chiffres d'un export TikTok Studio : affichés tant que l'API ne les donne pas.
        "stats_available": stats_available(platform, acc) or (stat is not None and stat.source == STATS_EXPORT),
        "connected_at": iso(acc.created_at),
        "mode": getattr(acc, "mode", "api"),
    }
    # Clés propres à la plateforme (pseudo, permissions manquantes…), entre "mode" et "stats" (ordre JSON).
    a = platforms.find(platform)
    if a is not None:
        out.update(a.view_extras(acc))
    stats = None
    if stat is not None:
        stats = {"followers": stat.followers, "views": stat.views, "likes": stat.likes, "videos": stat.videos,
                 "updated_at": iso(stat.updated_at), "error": stat.error,
                 "source": "export" if stat.source == STATS_EXPORT else "api"}
        if previous is not None:
            stats["delta_followers"] = _delta(stat.followers, previous.followers)
            stats["delta_views"] = _delta(stat.views, previous.views)
    out["stats"] = stats
    return out


def account_status(platform: str, acc) -> str:
    """État affiché d'un compte : déconnecté (jetons supprimés, gardé jusqu'à « Supprimer les données »), expiré
    (autorisation retirée ou périmée chez la plateforme), permissions à mettre à jour, ou connecté."""
    if acc.revoked_at is not None:
        return "disconnected"
    if acc.needs_reconnect:
        return "expired"
    a = platforms.find(platform)
    if a is not None and a.needs_permission_update(acc):
        return "update_permissions"
    return "connected"


def _delta(a, b):
    return a - b if a is not None and b is not None else None


async def tenant_accounts(db: AsyncSession, tenant) -> list[tuple[str, Any]]:
    """(plateforme, compte) actifs du tenant (non déconnectés)."""
    out = []
    for a in platforms.ALL:
        platform, model = a.name, a.model
        rows = (await db.execute(
            select(model).where(tenant.where(model), model.revoked_at.is_(None)).order_by(model.created_at)
        )).scalars().all()
        allowed = getattr(tenant, "allowed", None)     # membre limité à des groupes de comptes
        out += [(platform, r) for r in rows if allowed is None or (platform, r.id) in allowed]
    return out


async def get_account(db: AsyncSession, tenant, platform: str, account_id: int):
    a = platforms.find(platform)
    if a is None:
        raise bad("Plateforme inconnue.")
    acc = await db.get(a.model, account_id)
    allowed = getattr(tenant, "allowed", None)
    if acc is None or acc.revoked_at is not None or not _same_tenant(acc, tenant) \
            or (allowed is not None and (platform, acc.id) not in allowed):
        raise bad(f"{a.account_label} introuvable.", status.HTTP_404_NOT_FOUND)
    return acc


def _same_tenant(row, tenant) -> bool:
    if tenant.org_id:
        return row.organization_id == tenant.org_id
    return row.owner_user_id == tenant.owner_user_id


# --------------------------------------------------------------------------
# Options d'une cible
# --------------------------------------------------------------------------

def normalize_options(platform: str, acc, options: dict, post_title: str, post_caption: str) -> dict:
    """Options validées d'une cible (lève HTTPException 400 en français). Champ propre absent : la
    légende commune du post (`caption`), sinon son titre."""
    # Plateforme inconnue : ancienne branche « sinon » (Reel Instagram).
    return _adapter(platform, "instagram").normalize_options(acc, options, post_title, post_caption)


def check_schedule(when: Optional[datetime]) -> datetime:
    now = utcnow()
    when = to_utc_naive(when) or now
    if when < now - timedelta(minutes=1):
        raise bad("L'heure de publication est déjà passée.")
    if when > now + MAX_SCHEDULE_AHEAD:
        raise bad("La publication ne peut pas être programmée plus de 6 mois à l'avance.")
    return max(when, now)


def check_video_for(platform: str, acc, mime: str, duration: float, size: int) -> Optional[str]:
    """Message d'erreur si la vidéo ne convient pas à la plateforme, sinon None."""
    # Plateforme inconnue : ancienne branche « sinon » (règles des Reels Instagram).
    return _adapter(platform, "instagram").check_video(acc, mime, duration, size)


# --------------------------------------------------------------------------
# Fichiers
# --------------------------------------------------------------------------

def media_dir() -> Path:
    p = Path(settings.CM_MEDIA_DIR)
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def max_upload_bytes() -> int:
    return settings.CM_MAX_UPLOAD_MB * 1024 * 1024


def media_usage() -> int:
    total = 0
    for f in media_dir().iterdir():
        try:
            total += f.stat().st_size
        except OSError:
            pass
    return total


def check_space(size: int) -> None:
    folder = media_dir()
    if media_usage() + size > settings.CM_MEDIA_MAX_GB * 1024 ** 3:
        raise bad("L'espace réservé aux vidéos programmées est plein : attendez que des publications partent "
                  "ou annulez-en.", status.HTTP_507_INSUFFICIENT_STORAGE)
    if shutil.disk_usage(folder).free < size + DISK_MARGIN:
        logger.error("cm : espace disque insuffisant pour une vidéo de %s octets", size)
        raise bad("Envoi impossible pour le moment (capacité temporairement atteinte). Réessayez plus tard.",
                  status.HTTP_503_SERVICE_UNAVAILABLE)


def remove_cover(post: CmPost) -> None:
    """Couverture locale effacée et retirée de la publication ; un objet du magasin part par `release_cover`."""
    if post.cover_path:
        unlink_quiet(post.cover_path)
        post.cover_path = None


def unlink_quiet(path: Optional[str]) -> None:
    if path and not store.is_stored(path):
        try:
            os.unlink(path)
        except OSError:
            pass


def item_paths(post: CmPost) -> list[str]:
    return [str(it["path"]) for it in (post.items or []) if isinstance(it, dict) and it.get("path")]


def remove_media(post: CmPost) -> None:
    """Fichiers locaux effacés et chemins retirés de la publication. Pour une publication qui reste en base, passer
    par `release_media` ; une publication supprimée laisse ses objets du magasin au ménage du registre."""
    remove_cover(post)
    if post.items:
        for path in item_paths(post):
            unlink_quiet(path)
        post.items = [{**it, "path": None} for it in post.items if isinstance(it, dict)]
    if post.media_path:
        if not store.is_stored(post.media_path):
            try:
                os.unlink(post.media_path)
            except FileNotFoundError:
                pass
            except OSError as e:
                logger.warning("cm : suppression de la vidéo %s impossible (%s)", post.id, e)
        post.media_path = None


# --------------------------------------------------------------------------
# Magasin des médias (CM_MEDIA_STORE=s3) : fichiers des publications rangés en `s3:<clé>`, journalisés
# --------------------------------------------------------------------------

SOURCE_COMPOSER = "composer"
SOURCE_URL = "url"
SOURCE_CLIP = "clip"
SOURCE_LIBRARY = "library"
SOURCE_CONVERSION = "conversion"
SOURCE_JOURNEY = "journey"

has_file = store.has_file
local_file = store.local_file


def uses_store() -> bool:
    return settings.CM_MEDIA_STORE == "s3"


def _image_mime(path: str) -> str:
    return "image/png" if path.endswith(".png") else "image/jpeg"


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
    post.cover_path = await _store_one(db, post, local, "cover", _image_mime(local), source, user_id)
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
        unlink_quiet(local)


async def undo_store(stored: list[tuple[str, str]]) -> None:
    """Objets versés dont la transaction n'a pas abouti : retirés du magasin (ils n'ont pas de ligne de registre)."""
    for _, path in stored:
        try:
            await asyncio.to_thread(store.backend().delete, store.key_of(path))
        except Exception as e:      # noqa: BLE001 — l'erreur d'origine compte plus que ce ménage
            logger.warning("cm : objet versé non retiré du magasin (%s)", type(e).__name__)


async def release_paths(db: AsyncSession, paths: list[Optional[str]], reason: str, kind: str = KIND_DELETE) -> None:
    """Objets du magasin de ces chemins effacés, lignes marquées et événements écrits (commit par l'appelant)."""
    keys = [store.key_of(p) for p in paths if store.is_stored(p)]
    if not keys:
        return
    for obj in (await db.execute(select(CmMediaObject).where(
            CmMediaObject.key.in_(keys), CmMediaObject.deleted_at.is_(None)))).scalars().all():
        await store.delete_object(db, obj, reason=reason, kind=kind)


async def release_cover(db: AsyncSession, post: CmPost, reason: str) -> None:
    await release_paths(db, [post.cover_path], reason)
    remove_cover(post)


async def release_media(db: AsyncSession, post: CmPost, reason: str, kind: str = KIND_DELETE) -> None:
    """Tous les fichiers de la publication effacés (magasin et local), chemins retirés ; commit par l'appelant."""
    await release_paths(db, [post.media_path, post.cover_path, *item_paths(post)], reason, kind)
    remove_media(post)


async def replace_file(db: AsyncSession, post: CmPost, old: str, new_local: str, role: str, mime: str,
                       reason: str) -> str:
    """Fichier local `new_local` qui remplace `old` (conversion), rangé là où était l'ancien : rend son chemin."""
    if not store.is_stored(old):
        unlink_quiet(old)
        return new_local
    path = await _store_one(db, post, new_local, role, mime, SOURCE_CONVERSION, None)
    await release_paths(db, [old], reason)
    unlink_quiet(new_local)
    return path


async def copy_media_to(path: str, dest: str) -> None:
    await asyncio.to_thread(store.copy_to, path, dest)


@asynccontextmanager
async def ffmpeg_input(path: str) -> AsyncIterator[str]:
    """Entrée de ffmpeg : fichier local, lien présigné d'un objet (lecture partielle), sinon copie temporaire."""
    link = None
    if store.is_stored(path):
        link = await asyncio.to_thread(store.backend().presign_get, store.key_of(path), None,
                                       int(MEDIA_LINK_TTL.total_seconds()))
    if link:
        yield link
        return
    async with local_file(path) as local:
        yield local


async def file_response(path: str, mime: str, filename: Optional[str] = None, headers: Optional[dict] = None):
    """Réponse d'un fichier : local tel quel, objet du magasin relayé par l'API."""
    key = store.key_of(path)
    if key is None:
        return FileResponse(path, media_type=mime, filename=filename, headers=headers)
    size = await asyncio.to_thread(store.backend().head, key)
    if size is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fichier introuvable")
    out = {**(headers or {}), "Content-Length": str(size)}
    if filename:
        out["Content-Disposition"] = f'attachment; filename="{filename}"'
    return StreamingResponse(store.backend().iter_bytes(key), media_type=mime, headers=out)


def _presigned(path: Optional[str], mime: Optional[str]) -> Optional[str]:
    if not store.is_stored(path) or settings.CM_MEDIA_PROXY:
        return None
    return store.backend().presign_get(store.key_of(path), mime, int(MEDIA_LINK_TTL.total_seconds()))


def _sign(target_id: int, exp: int, item: Optional[int] = None) -> str:
    msg = (f"cm-media:{target_id}:{exp}" if item is None else f"cm-media:{target_id}:{item}:{exp}").encode()
    return hmac.new(settings.JWT_SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()[:40]


MEDIA_EXT = {"video/quicktime": "mov", "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


def media_url(target: CmTarget, mime: Optional[str], item: Optional[int] = None, path: Optional[str] = None) -> str:
    """Lien public et temporaire du fichier (vidéo, image, ou élément `item` d'un carrousel), que Meta télécharge :
    lien présigné du magasin pour un objet `path`, sinon lien signé de l'API."""
    link = _presigned(path, mime)
    if link:
        return link
    exp = int((utcnow() + MEDIA_LINK_TTL).replace(tzinfo=timezone.utc).timestamp())
    ext = MEDIA_EXT.get(mime or "", "mp4")
    base = f"{settings.CM_URL.rstrip('/')}/api/cm/media/{target.id}"
    if item is not None:
        return f"{base}/i{item}/{exp}/{_sign(target.id, exp, item)}.{ext}"
    return f"{base}/{exp}/{_sign(target.id, exp)}.{ext}"


def _sign_cover(target_id: int, exp: int) -> str:
    msg = f"cm-cover:{target_id}:{exp}".encode()
    return hmac.new(settings.JWT_SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()[:40]


def cover_url(target: CmTarget, path: Optional[str] = None) -> str:
    """Lien public et temporaire de la couverture, que Meta télécharge (présigné pour un objet `path`)."""
    link = _presigned(path, _image_mime(path)) if path else None
    if link:
        return link
    exp = int((utcnow() + MEDIA_LINK_TTL).replace(tzinfo=timezone.utc).timestamp())
    return f"{settings.CM_URL.rstrip('/')}/api/cm/cover/{target.id}/{exp}/{_sign_cover(target.id, exp)}.jpg"


def check_cover_link(target_id: int, exp: int, sig: str) -> bool:
    if exp < utcnow().replace(tzinfo=timezone.utc).timestamp():
        return False
    return hmac.compare_digest(sig, _sign_cover(target_id, exp))


COVER_MAX_BYTES = 8 * 1024 * 1024


def _png_to_jpeg(src: str, dest: str) -> None:
    from PIL import Image
    with Image.open(src) as im:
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
    if not path or not has_file(path):
        return
    dest = str(media_dir() / f"{uuid.uuid4().hex}.jpg")
    async with local_file(path) as src:
        with open(src, "rb") as f:
            if image_kind(f.read(16)) == "jpeg":
                return
        try:
            await asyncio.to_thread(_png_to_jpeg, src, dest)
            if os.path.getsize(dest) > COVER_MAX_BYTES:
                raise ValueError("couverture trop lourde")
        except Exception as e:      # la couverture ne doit jamais bloquer la publication
            unlink_quiet(dest)
            logger.info("cm : couverture de la publication %s non convertie (%s)", post.id, e)
            await release_cover(db, post, "unreadable")
            await db.commit()
            return
    os.chmod(dest, 0o600)
    post.cover_path = await replace_file(db, post, path, dest, "cover", "image/jpeg", "converted")
    await db.commit()


def image_kind(data: bytes) -> Optional[str]:
    """jpeg | png d'après les premiers octets (Instagram n'accepte que le JPEG : PNG converti avant l'envoi)."""
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    return None


def media_image_kind(data: bytes) -> Optional[str]:
    """jpeg | png | webp : image d'une publication (photo, élément de carrousel, story). Le WebP n'est accepté que
    par Instagram (converti en JPEG avant l'envoi) ; Threads et Facebook le refusent dans leur check_image. Les
    couvertures et les avatars gardent image_kind (JPEG ou PNG)."""
    kind = image_kind(data)
    if kind is None and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return kind


def _to_jpeg_file(path: str) -> Optional[str]:
    """Copie JPEG d'une image PNG ou WebP (dossier des médias, nouveau nom) ; None si elle l'est déjà."""
    with open(path, "rb") as f:
        if image_kind(f.read(16)) == "jpeg":
            return None
    dest = str(media_dir() / f"{uuid.uuid4().hex}.jpg")
    try:
        _png_to_jpeg(path, dest)          # Pillow lit aussi le WebP ; transparence -> fond blanc
    except Exception:
        unlink_quiet(dest)
        raise
    os.chmod(dest, 0o600)
    return dest


async def _jpeg_of(path: str) -> Optional[str]:
    async with local_file(path) as src:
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


def check_media_link(target_id: int, exp: int, sig: str, item: Optional[int] = None) -> bool:
    if exp < utcnow().replace(tzinfo=timezone.utc).timestamp():
        return False
    return hmac.compare_digest(sig, _sign(target_id, exp, item))


def check_image_for(platform: str, mime: Optional[str], size: int) -> Optional[str]:
    """Message d'erreur si l'image ne convient pas à la plateforme, sinon None."""
    a = platforms.find(platform)
    if a is None:
        return f"{platform} : publication d'images non prise en charge (vidéo seulement)."
    return a.check_image(mime, size)


def check_kind(platform: str, kind: str) -> Optional[str]:
    a = platforms.find(platform)
    if a is not None and kind in a.kinds:      # natures acceptées (= models.cm.KIND_PLATFORMS, égalité testée)
        return None
    what = {"image": "une image", "text": "un texte seul", "carousel": "un carrousel",
            "story": "une story", "audio": "un son seul", "poll": "un sondage",
            "long_text": "un texte long", "thread": "un fil"}.get(kind, kind)
    only = " (vidéo seulement)" if a is None or tuple(a.kinds) == ("video",) else ""
    return f"{a.label if a is not None else platform} : impossible de publier {what}{only}."


def check_story_for(platform: str, acc, mime: Optional[str], duration: Optional[float], size: int) -> Optional[str]:
    """Message d'erreur si le fichier d'une story (photo ou vidéo) ne convient pas à la plateforme, sinon None."""
    a = platforms.find(platform)
    if a is None:
        return f"{platform} : publication de stories non prise en charge."
    return a.check_story(acc, mime, duration, size)


# --------------------------------------------------------------------------
# Statistiques
# --------------------------------------------------------------------------

def _parse_time(v) -> Optional[datetime]:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v, tz=timezone.utc).replace(tzinfo=None)
    try:
        s = str(v).replace("Z", "+00:00")
        if len(s) >= 5 and s[-5] in "+-" and s[-3] != ":":   # +0000 (Instagram)
            s = s[:-2] + ":" + s[-2:]
        return to_utc_naive(datetime.fromisoformat(s))
    except ValueError:
        return None


def _num(v) -> Optional[int]:
    try:
        return None if v is None else int(v)
    except (TypeError, ValueError):
        return None


async def upsert_video(db: AsyncSession, platform: str, account_id: int, external_id: str,
                       **fields) -> Optional[CmVideo]:
    """Carte d'une publication en ligne, créée ou mise à jour. Supprimée du planning par une personne
    (CmRemovedVideo) : rien, elle ne revient pas (None)."""
    if (await db.execute(select(CmRemovedVideo.id).where(
            CmRemovedVideo.platform == platform, CmRemovedVideo.account_id == account_id,
            CmRemovedVideo.external_id == external_id).limit(1))).scalar_one_or_none() is not None:
        return None
    row = (await db.execute(select(CmVideo).where(
        CmVideo.platform == platform, CmVideo.account_id == account_id, CmVideo.external_id == external_id)
    )).scalar_one_or_none()
    if row is None:
        row = CmVideo(platform=platform, account_id=account_id, external_id=external_id)
        db.add(row)
    for k, v in fields.items():
        if v is not None:
            setattr(row, k, v)
    if any(k in fields for k in ("views", "likes", "comments", "shares", "saves")):
        row.stats_updated_at = utcnow()
        row.stats_source = None          # chiffres de l'API : ils remplacent ceux d'un export
    if row.target_id is None:
        target = (await db.execute(select(CmTarget.id).where(
            CmTarget.platform == platform, CmTarget.account_id == account_id,
            CmTarget.external_id == external_id).limit(1))).scalar_one_or_none()
        row.target_id = target
    if any(fields.get(k) is not None for k in ("views", "likes", "comments", "shares", "saves")):
        # Relevé daté (vrai chiffre à 24 h, 72 h, 7 jours des prévisions : services/cm_predictions.py).
        from src.services import cm_predictions
        await cm_predictions.record_snapshot(db, row)
    return row


async def save_snapshot(db: AsyncSession, platform: str, account_id: int, *, followers=None, views=None,
                        likes=None, videos=None, error: Optional[str] = None, day: Optional[date] = None) -> CmAccountStat:
    day = day or utcnow().date()
    row = (await db.execute(select(CmAccountStat).where(
        CmAccountStat.platform == platform, CmAccountStat.account_id == account_id, CmAccountStat.day == day)
    )).scalar_one_or_none()
    if row is None:
        row = CmAccountStat(platform=platform, account_id=account_id, day=day)
        db.add(row)
    given = {"followers": followers, "views": views, "likes": likes, "videos": videos}
    if error is None:
        if row.source == STATS_EXPORT:
            # Chiffres d'un export TikTok Studio : l'API remplace ceux qu'elle donne, les autres restent.
            for k, v in given.items():
                if v is not None:
                    setattr(row, k, v)
            if all(given[f] is not None for f in EXPORT_FIELDS):
                row.source = None
        else:
            row.followers, row.views, row.likes, row.videos = followers, views, likes, videos
    elif row.followers is None and row.views is None:
        row.followers, row.views, row.likes, row.videos = followers, views, likes, videos
    await _carry_export(db, row)
    row.error = error
    row.updated_at = utcnow()
    return row


EXPORT_FIELDS = ("followers", "views", "likes")
EXPORT_CARRY = timedelta(days=30)   # reprise d'un chiffre importé : depuis un relevé de moins de 30 jours


async def _carry_export(db: AsyncSession, row: CmAccountStat) -> None:
    """Chiffre que l'API ne donne pas (statistiques TikTok pas encore autorisées, relevé en échec) : on reprend le
    dernier chiffre importé d'un export TikTok Studio, s'il y en a un. Le relevé reste marqué « export » tant qu'il
    garde un chiffre de l'export ; dès que l'API donne les trois, il redevient un relevé de l'API."""
    missing = [f for f in EXPORT_FIELDS if getattr(row, f) is None]
    if missing:
        last = (await db.execute(select(CmAccountStat).where(
            CmAccountStat.platform == row.platform, CmAccountStat.account_id == row.account_id,
            CmAccountStat.day < row.day, CmAccountStat.day >= row.day - EXPORT_CARRY,
            CmAccountStat.source == STATS_EXPORT)
            .order_by(CmAccountStat.day.desc()).limit(1))).scalar_one_or_none()
        if last is not None:
            for f in missing:
                if getattr(last, f) is not None:
                    setattr(row, f, getattr(last, f))
                    row.source = STATS_EXPORT


async def backfill_history(db: AsyncSession, platform: str, account_id: int, days: list[dict]) -> int:
    """Jours d'avant le premier relevé de Chapote, reconstitués à rebours depuis ce premier relevé avec les chiffres
    jour par jour de la plateforme (`views` = vues du jour, `followers_gained` = nouveaux abonnés du jour).
    Abonnés(J) = abonnés(1er relevé) − nouveaux abonnés après J ; vues cumulées(J) = vues(1er relevé) − vues après J.
    Un jour déjà relevé n'est jamais modifié. Renvoie le nombre de jours ajoutés."""
    first = (await db.execute(select(CmAccountStat).where(
        CmAccountStat.platform == platform, CmAccountStat.account_id == account_id,
        or_(CmAccountStat.followers.is_not(None), CmAccountStat.views.is_not(None)))
        .order_by(CmAccountStat.day).limit(1))).scalar_one_or_none()
    if first is None:
        return 0
    by_day: dict[date, dict] = {}
    for d in days:
        try:
            day = date.fromisoformat(str(d.get("day")))
        except ValueError:
            continue
        by_day[day] = d
    followers, views, added = first.followers, first.views, 0
    day = first.day
    existing = {r for r in (await db.execute(select(CmAccountStat.day).where(
        CmAccountStat.platform == platform, CmAccountStat.account_id == account_id))).scalars()}
    # On recule jour par jour : enlever les chiffres du jour J donne le total à la fin du jour J-1.
    while day in by_day:
        d = by_day[day]
        if followers is not None and d.get("followers_gained") is not None:
            followers = max(0, followers - int(d["followers_gained"]))
        if views is not None and d.get("views") is not None:
            views = max(0, views - int(d["views"]))
        day = day - timedelta(days=1)
        if day not in existing:
            db.add(CmAccountStat(platform=platform, account_id=account_id, day=day, followers=followers, views=views))
            added += 1
    await db.commit()
    return added


def _sum(values) -> Optional[int]:
    vals = [v for v in values if v is not None]
    return sum(vals) if vals else None


def _reconnect_errors() -> tuple:
    """`ReconnectRequired` de chaque client, dans l'ordre du registre (ancienne 1re clause de sync_account)."""
    return tuple(a.reconnect_class for a in platforms.ALL)


def _client_errors() -> tuple:
    """Exception de base de chaque client (TikTokError, YouTubeError…), dans l'ordre du registre."""
    return tuple(a.error_class for a in platforms.ALL)


async def sync_account(db: AsyncSession, platform: str, acc, full: bool = False) -> CmAccountStat:
    """Relève les chiffres d'un compte et ses vidéos récentes. Ne lève pas :
    l'échec est noté sur le relevé du jour. `full` (bouton Actualiser) : Instagram relit les vues de
    TOUS les Reels d'un coup (sinon par tournées de INSIGHTS_PER_SYNC)."""
    known = platforms.find(platform)
    try:
        # Plateforme inconnue : ancienne branche « sinon » (relevé Instagram).
        return await (known or platforms.get("instagram")).sync_stats(db, acc, full)
    except _reconnect_errors():
        error = "Compte à reconnecter."
        dead = False
    except _client_errors() as e:
        logger.info("cm : relevé %s du compte %s en échec (%s)", platform, acc.id, e.code)
        error = e.describe()
        # Jeton refusé par Meta (mot de passe changé, session invalidée…) : à reconnecter, et jeton
        # effacé (inutilisable ; confidentialité, section 7), comme au rafraîchissement planifié.
        dead = known is not None and known.clears_token_on_invalid and e.code == "invalid_token"
    except httpx.HTTPError as e:
        logger.info("cm : relevé %s du compte %s en échec (réseau : %s)", platform, acc.id, type(e).__name__)
        error = "La plateforme ne répond pas pour le moment : réessayez dans quelques minutes."
        dead = False
    # Le rollback expire `acc` (et `needs_reconnect` a pu être enregistré entre-temps) : on le relit
    # tout de suite, sinon l'appelant qui le lit ensuite (account_view) échouerait hors greenlet (500).
    account_id = acc.id
    await db.rollback()
    row = await save_snapshot(db, platform, account_id, error=error)
    await db.commit()
    await db.refresh(acc)
    if dead:
        known.clear_tokens(acc)
        acc.needs_reconnect = True
        row.error = "Compte à reconnecter."
        await db.commit()
    return row


INSIGHTS_PER_SYNC = 60      # relu à l'appel par les adaptateurs Instagram / Threads / Facebook (patché par les tests)


def _insight_pick(media: list[dict], known: dict, full: bool) -> set:
    """Publications dont on relit les chiffres détaillés (une requête chacune) : d'abord celles sans chiffre,
    puis les 15 plus récentes, puis les plus anciennement relevées ; INSIGHTS_PER_SYNC par relevé (sauf `full`)."""
    never = [m["id"] for m in media if not known.get(str(m["id"])) or known[str(m["id"])].views is None]
    newest = [m["id"] for m in media[:15]]
    stale = sorted((m["id"] for m in media),
                   key=lambda i: (known[str(i)].stats_updated_at or datetime.min) if str(i) in known else datetime.min)
    pick: list = []
    for i in never + newest + stale:
        if i not in pick:
            pick.append(i)
    return set(pick if full else pick[:INSIGHTS_PER_SYNC])


async def _known_videos(db: AsyncSession, platform: str, acc_id: int) -> dict:
    return {v.external_id: v for v in (await db.execute(select(CmVideo).where(
        CmVideo.platform == platform, CmVideo.account_id == acc_id))).scalars()}


async def ingest_routine_stats(db: AsyncSession, acc: InstagramAccount, payload: dict) -> CmAccountStat:
    """Chiffres envoyés par la routine pour un compte Instagram."""
    # « instagram » littéral gardé : la routine (outil de bureau) ne gère que des comptes Instagram.
    videos = payload.get("videos") or []
    for v in videos:
        ext = str(v.get("external_id") or v.get("url") or "").strip()[:255]
        if not ext:
            continue
        await upsert_video(db, "instagram", acc.id, ext, title=v.get("caption"), url=v.get("url"),
                           thumbnail_url=v.get("thumbnail_url"), published_at=_parse_time(v.get("published_at")),
                           duration_sec=v.get("duration_sec"), views=_num(v.get("views")),
                           likes=_num(v.get("likes")), comments=_num(v.get("comments")),
                           shares=_num(v.get("shares")), saves=_num(v.get("saves")))
    await db.flush()
    views = _num(payload.get("views"))
    if views is None:
        views = _sum(_num(v.get("views")) for v in videos)
    likes = _num(payload.get("likes"))
    if likes is None:
        likes = _sum(_num(v.get("likes")) for v in videos)
    row = await save_snapshot(db, "instagram", acc.id, followers=_num(payload.get("followers")), views=views,
                              likes=likes, videos=_num(payload.get("media_count")))
    await db.commit()
    return row
