"""Tâches de fond de cm.chapote.fr : publication à l'heure dite, suivi, statistiques.

- `dispatch_target(target_id)` : une cible arrivée à son heure.
  * TikTok / YouTube : vérifie le compte (et, pour TikTok, les options du créateur
    du moment), copie la vidéo dans le dossier temporaire du module, crée la
    publication du module (tiktok_posts / youtube_posts) et la lance : le module
    fait l'envoi comme depuis l'Espace client.
  * Instagram (connexion officielle) : crée le conteneur du Reel avec un lien
    signé vers la vidéo, que Meta télécharge ; le suivi publie quand il est prêt.
  * Instagram (géré par la routine) : passe en « à publier par la routine ».
  * Threads : conteneur VIDEO avec le lien signé ; le suivi publie quand il est prêt (comme Instagram).
  * Page Facebook : Reel (video_reels, Meta télécharge la vidéo par le lien signé) ou vidéo classique
    (/videos, file_url) ; le suivi attend la fin du traitement.
  Prise en charge atomique (UPDATE … WHERE status = SCHEDULED) : jamais deux envois.
- `scheduler_loop()` : 1 tick / min, un seul worker par tick (jeton Redis) :
  cibles arrivées à leur heure, suivi des envois, jetons Instagram, relevés des
  statistiques (toutes les CM_STATS_EVERY_HOURS), nettoyage des vidéos terminées,
  e-mails des nouvelles versions des textes légaux (services/cm_legal.py, par lots), comptes provisoires des
  parcours d'inscription arrivés au bout de leur temps (services/cm_provisional.purge_expired, chaque minute),
  relance de la liste d'attente une semaine après l'inscription (routers/cm_launch.remind_due, chaque heure).

Aucun jeton ni lien signé n'est jamais loggé.
"""
import asyncio
import os
import logging
import shutil
import time
import uuid
from datetime import datetime, timedelta
from typing import Callable, Optional

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.models import tiktok as tk_models
from src.models import youtube as yt_models
from src.models.cm import (
    IG_MODE_API,
    POST_KIND_CAROUSEL,
    POST_KIND_IMAGE,
    POST_KIND_TEXT,
    CmComment,
    POST_CANCELLED,
    POST_READY,
    POST_RECEIVING,
    T_AWAITING_ROUTINE,
    T_CANCELLED,
    T_DISPATCHING,
    T_DRAFT,
    T_FAILED,
    T_FINAL,
    T_INBOX,
    T_PUBLISHED,
    T_PUBLISHING,
    T_ROUTINE_CLAIMED,
    T_SCHEDULED,
    CmAccountStat,
    CmExportDay,
    CmPost,
    CmTarget,
    CmVideo,
    FacebookPage,
    IgDeletionRequest,
    InstagramAccount,
    ThreadsAccount,
)
from src.models.tiktok import TikTokAccount, TikTokPost
from src.models.youtube import YouTubeAccount, YouTubePost
from src.services import cm_archive
from src.services import cm_inbox
from src.services import cm_keywords
from src.services import cm_legal
from src.services import cm_library
from src.services import cm_journeys
from src.services import cm_provisional
from src.services import cm_service as cm
from src.services import cm_temp_storage
from src.services import facebook_service as fb
from src.services import instagram_service as ig
from src.services import threads_service as th
from src.services import tiktok_jobs
from src.services import tiktok_service as tt
from src.services import youtube_jobs
from src.services import youtube_service as yt
from src.services.background import spawn_background
from src.services.rate_limit import SingleUseTokens

logger = logging.getLogger(__name__)

TICK_SECONDS = 60
DISPATCH_BATCH = 20
SYNC_BATCH = 10
MAX_ATTEMPTS = 3
DISPATCHING_TIMEOUT = timedelta(minutes=30)
# Repli TikTok (option fallback_draft) : visibilité refusée tant que l'app n'est pas auditée -> brouillon.
DRAFT_FALLBACK_REASONS = ("unaudited_client_can_only_post_to_private_accounts", "privacy_level_option_mismatch")
DRAFT_FALLBACK_NOTICE = ("TikTok n'a pas accepté la publication directe (application pas encore validée) : "
                         "la vidéo est partie en brouillon dans l'app TikTok, à publier depuis le téléphone.")
CONTAINER_TIMEOUT = timedelta(hours=1)
# Erreur passagère d'Instagram à l'envoi : nouvel essai après 1, puis 5 min (MAX_ATTEMPTS envois au total).
IG_RETRY_DELAYS = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15))
ROUTINE_CLAIM_TIMEOUT = timedelta(hours=6)
RECEIVING_TIMEOUT = timedelta(hours=2)
# Vidéo gardée après un échec (pour « Réessayer »), puis supprimée.
FAILED_MEDIA_GRACE = timedelta(hours=48)
HISTORY_RETENTION = timedelta(days=365)
# Publications simultanées par tenant dans les modules TikTok / YouTube.
MAX_ACTIVE_POSTS = 3

_tick_lock = SingleUseTokens("rl:cmsched:", TICK_SECONDS - 5)
_scheduler_task: Optional[asyncio.Task] = None


class _Fail(Exception):
    def __init__(self, code: str, message: str, reconnect_ig: Optional[int] = None,
                 reconnect: Optional[tuple] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        # Compte (plateforme, id) à marquer « à reconnecter » APRÈS le rollback (sinon le marquage est perdu).
        self.reconnect = reconnect or (("instagram", reconnect_ig) if reconnect_ig else None)


class _Retry(Exception):
    """Erreur passagère de la plateforme : la cible est remise à plus tard (backoff)."""
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class _Later(Exception):
    """Cible remise à plus tard (limite d'envois simultanés atteinte)."""


def _tenant_of_post(post: CmPost):
    from src.routers.tiktok import Tenant
    return Tenant(post.organization_id, post.owner_user_id, None)


def fail_target(t: CmTarget, code: str, message: str) -> None:
    t.status = T_FAILED
    t.fail_reason = code
    t.error_message = message


# --------------------------------------------------------------------------
# Envoi d'une cible
# --------------------------------------------------------------------------

async def _copy_media(post: CmPost, folder) -> str:
    dest = folder / f"{uuid.uuid4().hex}.part"
    await asyncio.to_thread(shutil.copyfile, post.media_path, dest)
    dest.chmod(0o600)
    return str(dest)


async def _active_count(db: AsyncSession, model, tenant) -> int:
    return (await db.execute(
        select(func.count()).select_from(model).where(tenant.where(model), model.status.in_(
            tk_models.POST_ACTIVE if model is TikTokPost else yt_models.POST_ACTIVE))
    )).scalar() or 0


def _cover_in_video(ms, duration_sec) -> Optional[int]:
    """Instant de la miniature ramené dans la vidéo (TikTok refuse un instant après la fin)."""
    if ms is None:
        return None
    ms = max(0, int(ms))
    if duration_sec:
        ms = min(ms, max(0, int(duration_sec * 1000) - 50))
    return ms


async def _dispatch_tiktok(db: AsyncSession, t: CmTarget, post: CmPost) -> None:
    from src.routers import tiktok as tiktok_router
    if not tt.is_enabled():
        raise _Fail("disabled", "Le module TikTok n'est pas disponible pour le moment.")
    acc = await db.get(TikTokAccount, t.account_id)
    if acc is None or acc.revoked_at is not None:
        raise _Fail("account_removed", "Ce compte TikTok a été déconnecté.")
    tenant = _tenant_of_post(post)
    if await _active_count(db, TikTokPost, tenant) >= MAX_ACTIVE_POSTS:
        raise _Later()
    o = t.options or {}
    try:
        token = await tt.valid_access_token(db, acc)
        info = await tt.creator_info(token)
    except tt.ReconnectRequired:
        raise _Fail("reconnect_required", tt.ERROR_MESSAGES["access_token_invalid"])
    except tt.TikTokError as e:
        raise _Fail(e.code, e.describe())
    if info.get("creator_username") and acc.username != info["creator_username"]:
        acc.username = info["creator_username"]
    max_dur = min(info.get("max_video_post_duration_sec") or tt.MAX_DURATION_SEC, tt.MAX_DURATION_SEC)
    if (post.duration_sec or 0) > max_dur:
        raise _Fail("duration_check_failed",
                    f"Vidéo trop longue : {int(post.duration_sec)} s pour {max_dur} s maximum sur ce compte.")
    direct = o.get("mode") == "direct"
    if direct and o.get("privacy_level") not in (info.get("privacy_level_options") or []):
        if not o.get("fallback_draft"):
            raise _Fail("privacy_level_option_mismatch", tt.ERROR_MESSAGES["privacy_level_option_mismatch"])
        # Repli demandé : TikTok ne propose pas cette visibilité (app pas encore auditée) -> brouillon.
        direct = False
        t.notice = DRAFT_FALLBACK_NOTICE
    if not await tiktok_router.post_limiter.check(tenant.key):
        raise _Fail("daily_limit", "Limite quotidienne de publications TikTok atteinte pour vos comptes.")
    path = await _copy_media(post, tiktok_jobs.tmp_dir())
    tp = TikTokPost(
        organization_id=post.organization_id, owner_user_id=post.owner_user_id,
        tiktok_account_id=acc.id, user_id=post.user_id, mode="direct" if direct else "draft",
        title=o.get("title") if direct else None, privacy_level=o.get("privacy_level") if direct else None,
        disable_comment=not o.get("allow_comment") or bool(info.get("comment_disabled")),
        disable_duet=not o.get("allow_duet") or bool(info.get("duet_disabled")),
        disable_stitch=not o.get("allow_stitch") or bool(info.get("stitch_disabled")),
        brand_organic=direct and bool(o.get("brand_organic")), brand_content=direct and bool(o.get("brand_content")),
        cover_timestamp_ms=_cover_in_video(o.get("cover_timestamp_ms"), post.duration_sec) if direct else None,
        is_aigc=direct and bool(o.get("is_aigc")),
        file_name=post.file_name, mime_type=post.mime_type, video_size=post.video_size,
        received_bytes=post.video_size, duration_sec=post.duration_sec, tmp_path=path,
        status=tk_models.POST_QUEUED,
    )
    db.add(tp)
    await db.flush()
    t.tiktok_post_id = tp.id
    t.options = {**o, "username": info.get("creator_username")}
    t.status = T_PUBLISHING
    await db.commit()
    tiktok_jobs.launch(tp.id)


async def _dispatch_youtube(db: AsyncSession, t: CmTarget, post: CmPost) -> None:
    from src.routers import youtube as youtube_router
    if not yt.is_enabled():
        raise _Fail("disabled", "Le module YouTube n'est pas disponible pour le moment.")
    acc = await db.get(YouTubeAccount, t.account_id)
    if acc is None or acc.revoked_at is not None:
        raise _Fail("account_removed", "Cette chaîne YouTube a été déconnectée.")
    if acc.needs_reconnect:
        raise _Fail("reconnect_required", yt.ERROR_MESSAGES["invalid_grant"])
    tenant = _tenant_of_post(post)
    if await _active_count(db, YouTubePost, tenant) >= MAX_ACTIVE_POSTS:
        raise _Later()
    if not await youtube_router.post_limiter.check(tenant.key):
        raise _Fail("daily_limit", f"Limite de {settings.YOUTUBE_DAILY_POSTS} vidéos YouTube par 24 h atteinte pour vos comptes : réessayez plus tard.")
    o = t.options or {}
    path = await _copy_media(post, youtube_jobs.tmp_dir())
    yp = YouTubePost(
        organization_id=post.organization_id, owner_user_id=post.owner_user_id,
        youtube_account_id=acc.id, user_id=post.user_id, title=o.get("title") or post.title,
        description=o.get("description") or None, tags=o.get("tags") or None,
        category_id=o.get("category_id") or yt.DEFAULT_CATEGORY, default_language=o.get("default_language"),
        privacy_status=o.get("privacy_status") or "public", publish_at=None,
        made_for_kids=bool(o.get("made_for_kids")), synthetic_media=bool(o.get("synthetic_media")),
        notify_subscribers=bool(o.get("notify_subscribers", True)),
        file_name=post.file_name, mime_type=post.mime_type, video_size=post.video_size,
        received_bytes=post.video_size, duration_sec=post.duration_sec, tmp_path=path,
        status=yt_models.POST_QUEUED,
    )
    db.add(yp)
    await db.flush()
    t.youtube_post_id = yp.id
    t.status = T_PUBLISHING
    await db.commit()
    youtube_jobs.launch(yp.id)


async def _dispatch_instagram(db: AsyncSession, t: CmTarget, post: CmPost) -> None:
    acc = await db.get(InstagramAccount, t.account_id)
    if acc is None or acc.revoked_at is not None:
        raise _Fail("account_removed", "Ce compte Instagram a été déconnecté.")
    if acc.mode != IG_MODE_API:
        t.status = T_AWAITING_ROUTINE
        await db.commit()
        return
    if not ig.is_enabled():
        raise _Fail("disabled", "La connexion Instagram n'est pas disponible pour le moment.")
    if not ig.can_publish(acc):
        raise _Fail("scope_missing", ig.ERROR_MESSAGES["scope_missing"])
    o = t.options or {}
    try:
        token = await ig.valid_token(db, acc)
        # Limite de 100 publications par 24 h : vérifiée avant (sinon Meta télécharge la vidéo pour rien).
        try:
            quota = await ig.publishing_quota(token, acc.ig_user_id)
        except ig.InstagramError as e:
            if e.code == "invalid_token":
                raise
            quota = None              # la vérification ne doit pas bloquer l'envoi
        if quota and quota[0] >= quota[1]:
            raise _Fail("publish_limit", ig.ERROR_MESSAGES["publish_limit"])
        # Le conteneur est créé avec le lien signé : Meta télécharge la vidéo.
        t.status = T_PUBLISHING
        await db.commit()
        await cm_library.ensure_cover(db, post)
        await cm.ensure_jpeg_cover(db, post)          # Instagram n'accepte que le JPEG pour cover_url
        cover = cm.cover_url(t) if post.cover_path and os.path.exists(post.cover_path) else None
        container = await ig.create_reel_container(
            token, acc.ig_user_id, cm.media_url(t, post.mime_type), o.get("caption") or "",
            bool(o.get("share_to_feed", True)), o.get("thumb_offset_ms"), cover, o.get("collaborators") or None,
            o.get("trial"))
    except ig.ReconnectRequired:
        raise _Fail("reconnect_required", ig.ERROR_MESSAGES["invalid_token"])
    except ig.InstagramError as e:
        logger.info("cm : envoi Instagram de la cible %s refusé (%s)", t.id, e.log_ref())
        if e.code == "invalid_token":
            raise _Fail(e.code, e.describe(), reconnect_ig=acc.id)
        if e.transient:
            raise _Retry(e.code, e.describe())
        raise _Fail(e.code, e.describe())
    t.ig_container_id = container
    if t.notice and "Nouvel essai automatique" in t.notice:
        t.notice = None
    await db.commit()


def _meta_fail(platform: str, acc_id: int, e) -> Exception:
    """Erreur Threads / Facebook à l'envoi : à reconnecter, à réessayer plus tard, ou échec."""
    if e.code == "invalid_token":
        return _Fail(e.code, e.describe(), reconnect=(platform, acc_id))
    if e.transient:
        return _Retry(e.code, e.describe())
    return _Fail(e.code, e.describe())


async def _dispatch_threads(db: AsyncSession, t: CmTarget, post: CmPost) -> None:
    acc = await db.get(ThreadsAccount, t.account_id)
    if acc is None or acc.revoked_at is not None:
        raise _Fail("account_removed", "Ce profil Threads a été déconnecté.")
    if not th.is_enabled():
        raise _Fail("disabled", "La connexion Threads n'est pas disponible pour le moment.")
    if not th.can_publish(acc):
        raise _Fail("scope_missing", th.ERROR_MESSAGES["scope_missing"])
    o = t.options or {}
    try:
        token = await th.valid_token(db, acc)
        try:
            quota = await th.publishing_quota(token, acc.threads_user_id)
        except th.ThreadsError as e:
            if e.code == "invalid_token":
                raise
            quota = None
        if quota and quota[0] >= quota[1]:
            raise _Fail("publish_limit", th.ERROR_MESSAGES["publish_limit"])
        t.status = T_PUBLISHING
        await db.commit()
        common = {"text": o.get("text") or "", "reply_control": o.get("reply_control"), "topic_tag": o.get("topic_tag"),
                  "crossreshare_to_ig": _share_to_ig(acc, o)}
        if post.kind == POST_KIND_TEXT:
            container = await th.create_container(token, acc.threads_user_id, media_type="TEXT",
                                                  link_attachment=o.get("link"), **common)
        elif post.kind == POST_KIND_IMAGE:
            container = await th.create_container(token, acc.threads_user_id, media_type="IMAGE",
                                                  image_url=cm.media_url(t, post.mime_type), alt_text=o.get("alt_text"),
                                                  **common)
        elif post.kind == POST_KIND_CAROUSEL:
            # Éléments d'abord (2 à 20) ; le conteneur CAROUSEL est créé par le suivi quand ils sont tous prêts.
            children = []
            for i, it in enumerate(post.items or []):
                image = (it.get("mime") or "").startswith("image/")
                children.append(await th.create_container(
                    token, acc.threads_user_id, media_type="IMAGE" if image else "VIDEO", carousel_item=True,
                    image_url=cm.media_url(t, it.get("mime"), i) if image else None,
                    video_url=None if image else cm.media_url(t, it.get("mime"), i)))
            t.options = {**o, "children": children}
            if t.notice and "Nouvel essai automatique" in t.notice:
                t.notice = None
            await db.commit()
            return
        else:
            container = await th.create_container(token, acc.threads_user_id, media_type="VIDEO",
                                                  video_url=cm.media_url(t, post.mime_type), alt_text=o.get("alt_text"),
                                                  **common)
    except th.ReconnectRequired:
        raise _Fail("reconnect_required", th.ERROR_MESSAGES["invalid_token"])
    except th.ThreadsError as e:
        logger.info("cm : envoi Threads de la cible %s refusé (%s)", t.id, e.log_ref())
        raise _meta_fail("threads", acc.id, e)
    t.ig_container_id = container
    if t.notice and "Nouvel essai automatique" in t.notice:
        t.notice = None
    await db.commit()


async def _dispatch_facebook(db: AsyncSession, t: CmTarget, post: CmPost) -> None:
    acc = await db.get(FacebookPage, t.account_id)
    if acc is None or acc.revoked_at is not None:
        raise _Fail("account_removed", "Cette Page Facebook a été déconnectée.")
    if not fb.is_enabled():
        raise _Fail("disabled", "La connexion Facebook n'est pas disponible pour le moment.")
    if not fb.can_publish(acc):
        raise _Fail("scope_missing", fb.ERROR_MESSAGES["scope_missing"])
    o = t.options or {}
    if post.kind in (POST_KIND_TEXT, POST_KIND_IMAGE):
        await _publish_facebook_now(db, t, post, acc)
        return
    fmt = fb.pick_format(o.get("format"), post.duration_sec)
    if fmt == "reel" and not fb.reel_ok(post.duration_sec):
        fmt = "video"
        t.notice = "Vidéo trop longue ou trop courte pour un Reel Facebook : publiée en vidéo classique."
    try:
        token = await fb.valid_token(db, acc)
        t.status = T_PUBLISHING
        t.options = {**o, "published_as": fmt}
        await db.commit()
        url = cm.media_url(t, post.mime_type)
        if fmt == "reel":
            video_id, upload_url = await fb.start_reel(token, acc.page_id)
            t.ig_container_id = video_id
            await db.commit()
            await fb.upload_reel_from_url(token, video_id, url, upload_url)
            await fb.finish_reel(token, acc.page_id, video_id, o.get("description") or "", None)
        else:
            video_id = await fb.publish_video_from_url(token, acc.page_id, url, o.get("description") or "",
                                                       o.get("title") or None)
            t.ig_container_id = video_id
    except fb.ReconnectRequired:
        raise _Fail("reconnect_required", fb.ERROR_MESSAGES["invalid_token"])
    except fb.FacebookError as e:
        logger.info("cm : envoi Facebook de la cible %s refusé (%s)", t.id, e.log_ref())
        raise _meta_fail("facebook", acc.id, e)
    if t.notice and "Nouvel essai automatique" in t.notice:
        t.notice = None
    await db.commit()


async def _publish_facebook_now(db: AsyncSession, t: CmTarget, post: CmPost, acc: FacebookPage) -> None:
    """Texte (+ lien) ou photo sur une Page : publiés en un appel (pas de traitement à suivre)."""
    o = t.options or {}
    try:
        token = await fb.valid_token(db, acc)
        t.status = T_PUBLISHING
        await db.commit()
        if post.kind == POST_KIND_TEXT:
            t.external_id = await fb.publish_feed(token, acc.page_id, o.get("description") or "", o.get("link"))
        else:
            body = await fb.publish_photo(token, acc.page_id, cm.media_url(t, post.mime_type), o.get("description") or "")
            t.external_id = str(body.get("post_id") or body["id"])
        t.url = await fb.post_permalink(token, t.external_id)
    except fb.ReconnectRequired:
        raise _Fail("reconnect_required", fb.ERROR_MESSAGES["invalid_token"])
    except fb.FacebookError as e:
        logger.info("cm : publication Facebook de la cible %s refusée (%s)", t.id, e.log_ref())
        raise _meta_fail("facebook", acc.id, e)
    if t.notice and "Nouvel essai automatique" in t.notice:
        t.notice = None
    await _record_published(db, t, post)
    await db.commit()


_DISPATCH = {"tiktok": _dispatch_tiktok, "youtube": _dispatch_youtube, "instagram": _dispatch_instagram,
             "threads": _dispatch_threads, "facebook": _dispatch_facebook}


async def claim(db: AsyncSession, target_id: int) -> bool:
    """Prise en charge atomique d'une cible arrivée à son heure."""
    res = await db.execute(
        update(CmTarget).where(CmTarget.id == target_id, CmTarget.status == T_SCHEDULED,
                               CmTarget.scheduled_at <= utcnow())
        .values(status=T_DISPATCHING, attempts=CmTarget.attempts + 1, updated_at=utcnow())
    )
    await db.commit()
    return res.rowcount == 1


async def dispatch_target(db: AsyncSession, target_id: int) -> None:
    """Envoie une cible arrivée à son heure. Ne lève pas : l'échec est porté par la cible."""
    if not await claim(db, target_id):
        return
    t = await db.get(CmTarget, target_id)
    await db.refresh(t)
    post = await db.get(CmPost, t.post_id)
    try:
        if post is None or post.status != POST_READY:
            raise _Fail("media_missing", "La vidéo n'est plus disponible : recréez la publication.")
        # Compte pas encore finalisé (parcours d'inscription) : rien ne part (cm_provisional.publish_refusal).
        refusal = await cm_provisional.publish_refusal(db, (post.user_id, post.owner_user_id), post.id)
        if refusal:
            raise _Fail("signup_unfinished", refusal)
        if post.kind == POST_KIND_TEXT:
            pass                                   # rien à télécharger
        elif post.kind == POST_KIND_CAROUSEL:
            if not cm.item_paths(post) or not all(os.path.exists(p) for p in cm.item_paths(post)):
                raise _Fail("media_missing", "Les fichiers du carrousel ne sont plus disponibles : recréez la publication.")
        elif not post.media_path or not os.path.exists(post.media_path):
            # Vidéo de la bibliothèque : téléchargée depuis le Drive maintenant (une fois par publication).
            try:
                post = await cm_library.ensure_media(db, post.id)
            except cm_library.MediaError as e:
                raise _Fail(e.code, e.message)
            t = await db.get(CmTarget, target_id)
            err = cm.check_video_for(t.platform, None, post.mime_type, post.duration_sec or 0, post.video_size)
            if err:
                raise _Fail("invalid_video", err)
        await _DISPATCH[t.platform](db, t, post)
    except _Later:
        await db.rollback()
        t = await db.get(CmTarget, target_id)
        t.status = T_SCHEDULED
        t.attempts = max(0, (t.attempts or 1) - 1)
        await db.commit()
    except _Retry as e:
        await db.rollback()
        t = await db.get(CmTarget, target_id)
        n = t.attempts or 1
        if n >= MAX_ATTEMPTS:
            fail_target(t, e.code, e.message)
        else:
            delay = IG_RETRY_DELAYS[min(n, len(IG_RETRY_DELAYS)) - 1]
            t.status = T_SCHEDULED
            t.scheduled_at = utcnow() + delay
            t.notice = f"{e.message} Nouvel essai automatique dans {int(delay.total_seconds() // 60)} min."
        await db.commit()
    except _Fail as e:
        await db.rollback()
        t = await db.get(CmTarget, target_id)
        fail_target(t, e.code, e.message)
        if e.reconnect:
            acc = await db.get(cm.MODELS[e.reconnect[0]], e.reconnect[1])
            if acc is not None:
                acc.needs_reconnect = True
        await db.commit()
    except Exception:
        logger.exception("cm : envoi de la cible %s en échec", target_id)
        await db.rollback()
        t = await db.get(CmTarget, target_id)
        fail_target(t, "internal_error", "Erreur interne pendant la préparation de l'envoi. Réessayez.")
        await db.commit()


async def run_dispatch(target_id: int, session_factory: Callable = AsyncSessionLocal) -> None:
    async with session_factory() as db:
        await dispatch_target(db, target_id)


def launch(target_id: int) -> None:
    """« Publier maintenant » (remplacé dans les tests)."""
    spawn_background(run_dispatch(target_id), error_label=f"cm : envoi de la cible {target_id} en échec")


async def dispatch_due(db: AsyncSession) -> None:
    ids = (await db.execute(
        select(CmTarget.id).where(CmTarget.status == T_SCHEDULED, CmTarget.scheduled_at <= utcnow())
        .order_by(CmTarget.scheduled_at).limit(DISPATCH_BATCH)
    )).scalars().all()
    for target_id in ids:
        await dispatch_target(db, target_id)


# --------------------------------------------------------------------------
# Suivi
# --------------------------------------------------------------------------

def _tiktok_url(t: CmTarget, video_id: str) -> Optional[str]:
    user = (t.options or {}).get("username")
    return f"https://www.tiktok.com/@{user}/video/{video_id}" if user else None


async def _record_published(db: AsyncSession, t: CmTarget, post: Optional[CmPost]) -> None:
    t.status = T_PUBLISHED
    t.published_at = t.published_at or utcnow()
    if post is not None and post.user_id:      # parcours d'inscription : « première publication partie »
        await cm_journeys.milestone(db, post.user_id, cm_journeys.FIRST_PUBLISHED, commit=False)
    if t.external_id:
        o = t.options or {}
        await cm.upsert_video(db, t.platform, t.account_id, t.external_id, target_id=t.id, url=t.url,
                              title=o.get("title") or o.get("caption") or o.get("text") or o.get("description")
                              or (post.title if post else None),
                              published_at=t.published_at, duration_sec=post.duration_sec if post else None)


async def follow_target(db: AsyncSession, t: CmTarget) -> None:
    post = await db.get(CmPost, t.post_id)
    now = utcnow()
    if t.platform == "tiktok" and t.tiktok_post_id:
        tp = await db.get(TikTokPost, t.tiktok_post_id)
        if tp is None:
            fail_target(t, "lost", "Publication TikTok introuvable.")
        elif tp.status == tk_models.POST_COMPLETE:
            ids = tp.post_ids or []
            t.external_id = str(ids[0]) if ids else None
            t.url = _tiktok_url(t, t.external_id) if t.external_id else None
            await _record_published(db, t, post)
        elif tp.status == tk_models.POST_INBOX:
            t.status = T_INBOX
            t.notice = "Vidéo envoyée dans la boîte de réception TikTok : terminez la publication dans l'app."
        elif tp.status == tk_models.POST_FAILED and tp.mode == "direct" and (t.options or {}).get("fallback_draft") \
                and tp.fail_reason in DRAFT_FALLBACK_REASONS:
            # Publication directe refusée : nouvel envoi en brouillon (boîte de réception TikTok).
            t.options = {**(t.options or {}), "mode": "draft"}
            t.tiktok_post_id = None
            t.status = T_SCHEDULED
            t.scheduled_at = now
            t.notice = DRAFT_FALLBACK_NOTICE
        elif tp.status == tk_models.POST_FAILED:
            fail_target(t, tp.fail_reason or "failed", tp.error_message or "Publication refusée par TikTok.")
    elif t.platform == "tiktok":
        fail_target(t, "lost", "Publication TikTok introuvable.")
    elif t.platform == "youtube" and t.youtube_post_id:
        yp = await db.get(YouTubePost, t.youtube_post_id)
        if yp is None:
            fail_target(t, "lost", "Publication YouTube introuvable.")
        elif yp.status == yt_models.POST_PUBLISHED:
            t.external_id = yp.video_id
            t.url = f"https://youtube.com/shorts/{yp.video_id}" if yp.video_id else None
            if yp.fail_reason == "locked_private":
                t.notice = yp.error_message
            await _record_published(db, t, post)
        elif yp.status == yt_models.POST_FAILED:
            fail_target(t, yp.fail_reason or "failed", yp.error_message or "Vidéo refusée par YouTube.")
    elif t.platform == "youtube":
        fail_target(t, "lost", "Publication YouTube introuvable.")
    elif t.platform == "instagram":
        await _follow_instagram(db, t, post, now)
    elif t.platform == "threads":
        await _follow_threads(db, t, post, now)
    elif t.platform == "facebook":
        await _follow_facebook(db, t, post, now)
    await db.commit()


async def _threads_carousel(db: AsyncSession, t: CmTarget, acc: ThreadsAccount, now) -> None:
    """Carrousel : quand tous les éléments sont prêts, création du conteneur CAROUSEL (suivi ensuite comme les autres)."""
    o = t.options or {}
    token = await th.valid_token(db, acc)
    states = [(await th.container_status(token, c)) for c in o.get("children") or []]
    if any(st.get("status") in ("ERROR", "EXPIRED") for st in states):
        bad = next(st for st in states if st.get("status") in ("ERROR", "EXPIRED"))
        fail_target(t, "container_error", th.ERROR_MESSAGES["container_error"]
                    + (f" ({bad.get('error_message')})" if bad.get("error_message") else ""))
        return
    if not all(st.get("status") == "FINISHED" for st in states):
        if now - t.updated_at > CONTAINER_TIMEOUT:
            fail_target(t, "container_timeout", th.ERROR_MESSAGES["container_timeout"])
        return
    t.ig_container_id = await th.create_container(
        token, acc.threads_user_id, media_type="CAROUSEL", children=list(o["children"]), text=o.get("text") or "",
        reply_control=o.get("reply_control"), topic_tag=o.get("topic_tag"), crossreshare_to_ig=_share_to_ig(acc, o))


def _share_to_ig(acc: ThreadsAccount, o: dict) -> bool:
    """Story Instagram demandée et permise (sinon publication Threads seule, signalée après coup)."""
    return bool(o.get("crossreshare_to_ig")) and th.can_share_to_instagram(acc)


def _share_to_ig_notice(t: CmTarget, acc: ThreadsAccount, status: Optional[str]) -> None:
    """Remarque non bloquante sur la story Instagram ; le statut de Threads est gardé dans les options."""
    o = t.options or {}
    if not o.get("crossreshare_to_ig"):
        return
    if not th.can_share_to_instagram(acc):
        t.notice = th.ERROR_MESSAGES["share_ig_scope"]
        return
    if status:
        t.options = {**o, "crossreshare_to_ig_status": status}
    if status and status != "SUCCESS":
        t.notice = th.ERROR_MESSAGES["share_ig_failed"]


# Après un envoi à threads_publish sans réponse claire : délai avant de réessayer, si la publication n'est pas en ligne.
THREADS_REPUBLISH_AFTER = timedelta(minutes=5)


def _ambiguous(e) -> bool:
    """Erreur après laquelle la publication est peut-être en ligne quand même (délai, 5xx, réponse illisible)."""
    return e.code in ("network", "invalid_response") or e.transient or (e.http_status or 0) >= 500


def _publish_attempt(t: CmTarget) -> Optional[datetime]:
    return cm._parse_time((t.options or {}).get("publish_attempted_at"))


async def _threads_online(token: str, acc: ThreadsAccount, t: CmTarget) -> bool:
    """Publication déjà en ligne (même texte, depuis l'envoi) : on la reprend au lieu de republier."""
    o = t.options or {}
    text = (o.get("text") or "").strip()
    since = (_publish_attempt(t) or t.updated_at or utcnow()) - timedelta(minutes=10)
    try:
        items = await th.recent_media(token, acc.threads_user_id, limit=10)
    except th.ThreadsError:
        return False
    for m in items:
        when = cm._parse_time(m.get("timestamp"))
        if (m.get("text") or "").strip() == text and when and when >= since:
            t.external_id, t.url = str(m.get("id")), m.get("permalink")
            return True
    return False


async def _follow_threads(db: AsyncSession, t: CmTarget, post: Optional[CmPost], now) -> None:
    if not t.ig_container_id and (t.options or {}).get("children"):
        acc = await db.get(ThreadsAccount, t.account_id)
        if acc is None or acc.revoked_at is not None:
            fail_target(t, "account_removed", "Ce profil Threads a été déconnecté.")
            return
        try:
            await _threads_carousel(db, t, acc, now)
        except th.ReconnectRequired:
            fail_target(t, "reconnect_required", th.ERROR_MESSAGES["invalid_token"])
        except th.ThreadsError as e:
            if e.code == "invalid_token":
                acc.needs_reconnect = True
                fail_target(t, e.code, e.describe())
            elif not e.transient:
                fail_target(t, e.code, e.describe())
        return
    if not t.ig_container_id:
        if now - t.updated_at > DISPATCHING_TIMEOUT:
            fail_target(t, "container_missing", "L'envoi à Threads a été interrompu. Réessayez.")
        return
    acc = await db.get(ThreadsAccount, t.account_id)
    if acc is None or acc.revoked_at is not None:
        fail_target(t, "account_removed", "Ce profil Threads a été déconnecté.")
        return
    try:
        token = await th.valid_token(db, acc)
        attempted = _publish_attempt(t)
        if attempted and await _threads_online(token, acc, t):
            # Envoi précédent sans réponse claire, mais la publication est en ligne.
            await _record_published(db, t, post)
            return
        try:
            st = await th.container_status(token, t.ig_container_id)
        except th.ThreadsError as e:
            # Conteneur introuvable après un envoi : publié (conteneur consommé) ou abandonné.
            if attempted and not e.transient and e.code != "invalid_token":
                fail_target(t, "publish_unconfirmed", "Threads n'a pas confirmé la publication. Vérifiez le profil "
                            "avant de la relancer.")
                return
            raise
        code = st.get("status")
        if code == "FINISHED":
            if attempted and now - attempted < THREADS_REPUBLISH_AFTER:
                return        # envoi précédent peut-être encore en cours chez Threads : pas de second envoi
            t.options = {**(t.options or {}), "publish_attempted_at": cm.iso(now)}
            await db.commit()
            try:
                res = await th.publish(token, acc.threads_user_id, t.ig_container_id)
            except th.ThreadsError as e:
                if _ambiguous(e) and e.code != "invalid_token":
                    logger.info("cm : publication Threads de la cible %s sans réponse claire (%s)", t.id, e.log_ref())
                    if await _threads_online(token, acc, t):
                        await _record_published(db, t, post)
                    return
                raise
            media_id = res["id"]
            t.external_id = media_id
            _share_to_ig_notice(t, acc, res.get("crossreshare_to_ig_status"))
            try:
                t.url = (await th.media_info(token, media_id)).get("permalink")
            except th.ThreadsError:
                pass
            await _record_published(db, t, post)
        elif code == "PUBLISHED":
            if not t.external_id:
                await _threads_online(token, acc, t)
            await _record_published(db, t, post)
        elif code == "ERROR":
            fail_target(t, "container_error", th.ERROR_MESSAGES["container_error"]
                        + (f" ({st.get('error_message')})" if st.get("error_message") else ""))
        elif code == "EXPIRED":
            fail_target(t, "container_expired", th.ERROR_MESSAGES["container_expired"])
        elif now - t.updated_at > CONTAINER_TIMEOUT:
            fail_target(t, "container_timeout", th.ERROR_MESSAGES["container_timeout"])
    except th.ReconnectRequired:
        fail_target(t, "reconnect_required", th.ERROR_MESSAGES["invalid_token"])
    except th.ThreadsError as e:
        if e.code == "invalid_token":
            acc.needs_reconnect = True
            fail_target(t, e.code, e.describe())
        elif not e.transient and e.code != "network":
            fail_target(t, e.code, e.describe())
        else:
            logger.info("cm : suivi Threads de la cible %s en attente (%s)", t.id, e.log_ref())


async def _follow_facebook(db: AsyncSession, t: CmTarget, post: Optional[CmPost], now) -> None:
    if not t.ig_container_id:
        if now - t.updated_at > DISPATCHING_TIMEOUT:
            fail_target(t, "container_missing", "L'envoi à Facebook a été interrompu. Réessayez.")
        return
    acc = await db.get(FacebookPage, t.account_id)
    if acc is None or acc.revoked_at is not None:
        fail_target(t, "account_removed", "Cette Page Facebook a été déconnectée.")
        return
    try:
        token = await fb.valid_token(db, acc)
        st = await fb.video_status(token, t.ig_container_id)
        state = fb.video_state(st)
        if state == "ready":
            t.external_id = t.ig_container_id
            t.url = fb.permalink(st.get("permalink_url")) or t.url
            await _record_published(db, t, post)
        elif state == "error":
            err = fb.video_error(st)
            fail_target(t, "video_error", fb.ERROR_MESSAGES["video_error"] + (f" ({err})" if err else ""))
        elif now - t.updated_at > CONTAINER_TIMEOUT:
            fail_target(t, "video_timeout", fb.ERROR_MESSAGES["video_timeout"])
    except fb.ReconnectRequired:
        fail_target(t, "reconnect_required", fb.ERROR_MESSAGES["invalid_token"])
    except fb.FacebookError as e:
        if e.code == "invalid_token":
            acc.needs_reconnect = True
            fail_target(t, e.code, e.describe())
        else:
            logger.info("cm : suivi Facebook de la cible %s en attente (%s)", t.id, e.log_ref())


async def _already_online(token: str, acc, t: CmTarget) -> bool:
    """Instagram a répondu par une erreur mais le Reel est peut-être en ligne quand même (cas
    connu) : on le cherche parmi les dernières publications (même légende, publiée depuis l'envoi)."""
    caption = ((t.options or {}).get("caption") or "").strip()
    since = (t.updated_at or utcnow()) - timedelta(minutes=30)
    try:
        items = await ig.recent_media(token, acc.ig_user_id, limit=10)
    except ig.InstagramError:
        return False
    for m in items:
        when = cm._parse_time(m.get("timestamp"))
        if (m.get("caption") or "").strip() == caption and when and when >= since \
                and (m.get("media_product_type") in (None, "REELS") or m.get("media_type") == "VIDEO"):
            t.external_id = m.get("id")
            t.url = m.get("permalink")
            return True
    return False


async def _follow_instagram(db: AsyncSession, t: CmTarget, post: Optional[CmPost], now) -> None:
    if not t.ig_container_id:
        if now - t.updated_at > DISPATCHING_TIMEOUT:
            fail_target(t, "container_missing", "L'envoi à Instagram a été interrompu. Réessayez.")
        return
    acc = await db.get(InstagramAccount, t.account_id)
    if acc is None or acc.revoked_at is not None:
        fail_target(t, "account_removed", "Ce compte Instagram a été déconnecté.")
        return
    try:
        token = await ig.valid_token(db, acc)
        st = await ig.container_status(token, t.ig_container_id)
        code = st.get("status_code")
        if code == "FINISHED":
            media_id = await ig.publish_container(token, acc.ig_user_id, t.ig_container_id)
            t.external_id = media_id
            try:
                t.url = (await ig.media_info(token, media_id)).get("permalink")
            except ig.InstagramError:
                pass
            await _record_published(db, t, post)
        elif code == "PUBLISHED":
            await _record_published(db, t, post)
        elif code == "ERROR":
            if await _already_online(token, acc, t):
                await _record_published(db, t, post)
                return
            fail_target(t, "container_error", ig.ERROR_MESSAGES["container_error"]
                        + (f" ({st.get('status')})" if st.get("status") else ""))
        elif code == "EXPIRED":
            fail_target(t, "container_expired", ig.ERROR_MESSAGES["container_expired"])
        elif now - t.updated_at > CONTAINER_TIMEOUT:
            fail_target(t, "container_timeout", ig.ERROR_MESSAGES["container_timeout"])
    except ig.ReconnectRequired:
        fail_target(t, "reconnect_required", ig.ERROR_MESSAGES["invalid_token"])
    except ig.InstagramError as e:
        if e.code == "invalid_token":
            acc.needs_reconnect = True
            fail_target(t, e.code, e.describe())
        elif e.code in ("publish_limit",):
            if await _already_online(token, acc, t):
                await _record_published(db, t, post)
                return
            fail_target(t, e.code, e.describe())
        else:
            if await _already_online(token, acc, t):
                await _record_published(db, t, post)
                return
            logger.info("cm : suivi Instagram de la cible %s en attente (%s)", t.id, e.log_ref())


async def follow_pending(db: AsyncSession) -> None:
    now = utcnow()
    targets = (await db.execute(
        select(CmTarget).where(CmTarget.status.in_((T_PUBLISHING, T_DISPATCHING, T_ROUTINE_CLAIMED)))
    )).scalars().all()
    for t in targets:
        if t.status == T_DISPATCHING:
            # Envoi interrompu (redémarrage) : on retente, puis on abandonne.
            if now - t.updated_at > DISPATCHING_TIMEOUT:
                if (t.attempts or 0) >= MAX_ATTEMPTS:
                    fail_target(t, "dispatch_interrupted", "L'envoi a été interrompu plusieurs fois. Réessayez.")
                else:
                    t.status = T_SCHEDULED
                await db.commit()
            continue
        if t.status == T_ROUTINE_CLAIMED:
            if t.claimed_at and now - t.claimed_at > ROUTINE_CLAIM_TIMEOUT:
                if (t.attempts or 0) >= MAX_ATTEMPTS:
                    fail_target(t, "routine_timeout", "La routine n'a pas confirmé la publication.")
                else:
                    t.status, t.claimed_at = T_AWAITING_ROUTINE, None
                    t.attempts = (t.attempts or 0) + 1
                await db.commit()
            continue
        try:
            await follow_target(db, t)
        except Exception:
            logger.exception("cm : suivi de la cible %s en échec", t.id)
            await db.rollback()


# --------------------------------------------------------------------------
# Statistiques, jetons, nettoyage
# --------------------------------------------------------------------------

async def sync_due(db: AsyncSession) -> None:
    every = timedelta(hours=max(1, settings.CM_STATS_EVERY_HOURS))
    now = utcnow()
    done = 0
    for platform, model in cm.MODELS.items():
        ids = (await db.execute(
            select(model.id).where(model.revoked_at.is_(None), model.needs_reconnect.is_(False))
        )).scalars().all()
        for acc_id in ids:
            if done >= SYNC_BATCH:
                return
            # Relu un par un : le relevé en échec d'un compte fait un rollback, qui expire les autres.
            acc = await db.get(model, acc_id)
            if acc is None or acc.revoked_at is not None or acc.needs_reconnect:
                continue
            if platform == "instagram" and acc.mode != IG_MODE_API:
                continue
            if platform == "tiktok" and not cm.stats_available("tiktok", acc):
                continue
            last = (await db.execute(
                select(func.max(CmAccountStat.updated_at)).where(
                    CmAccountStat.platform == platform, CmAccountStat.account_id == acc.id)
            )).scalar()
            if last is not None and now - last < every:
                continue
            await cm.sync_account(db, platform, acc)
            done += 1


async def refresh_instagram_tokens(db: AsyncSession) -> None:
    accounts = (await db.execute(
        select(InstagramAccount).where(InstagramAccount.mode == IG_MODE_API,
                                       InstagramAccount.revoked_at.is_(None),
                                       InstagramAccount.needs_reconnect.is_(False))
    )).scalars().all()
    for acc in accounts:
        await ig.refresh_if_due(db, acc)
    # Threads : même règle (jeton de 60 jours). Les jetons de Page Facebook n'expirent pas.
    threads = (await db.execute(
        select(ThreadsAccount).where(ThreadsAccount.revoked_at.is_(None), ThreadsAccount.needs_reconnect.is_(False))
    )).scalars().all()
    for acc in threads:
        await th.refresh_if_due(db, acc)


async def cleanup(db: AsyncSession) -> None:
    now = utcnow()
    # Envoi de vidéo abandonné.
    stale = (await db.execute(
        select(CmPost).where(CmPost.status == POST_RECEIVING, CmPost.updated_at < now - RECEIVING_TIMEOUT)
    )).scalars().all()
    for post in stale:
        post.status = POST_CANCELLED
        cm.remove_media(post)
        await db.execute(update(CmTarget).where(CmTarget.post_id == post.id).values(status=T_CANCELLED))
    await db.commit()

    # Vidéos dont toutes les publications sont terminées.
    posts = (await db.execute(
        select(CmPost).where((CmPost.media_path.is_not(None)) | (CmPost.items.is_not(None)),
                             CmPost.status.in_((POST_READY, POST_CANCELLED)))
        .with_for_update(skip_locked=True)   # un ajout de cible en cours (POST /posts/{id}/targets) garde la vidéo
    )).scalars().all()
    for post in posts:
        if not post.media_path and not cm.item_paths(post):
            continue
        targets = (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars().all()
        if any(t.status not in T_FINAL for t in targets):
            continue
        failed = [t for t in targets if t.status == T_FAILED]
        last = max([t.updated_at for t in targets] + [post.updated_at])
        if failed and now - last < FAILED_MEDIA_GRACE:
            continue
        if cm_archive.keep_media(post):       # pas encore archivée dans le Drive
            continue
        if cm_temp_storage.in_area(post.media_path):   # publication de test d'un compte provisoire : la vidéo
            continue                                   # part dans le Drive à la finalisation, ou au ménage
        cm.remove_media(post)
    await db.commit()

    # Fichiers orphelins.
    # Vidéos ET couvertures encore rattachées à une publication : une couverture envoyée la veille au soir
    # (routines) doit survivre jusqu'à l'heure de publication, sinon Instagram prend une image de la vidéo.
    live = {p for p in (await db.execute(select(CmPost.media_path).where(CmPost.media_path.is_not(None)))).scalars()}
    live |= {p for p in (await db.execute(select(CmPost.cover_path).where(CmPost.cover_path.is_not(None)))).scalars()}
    for items in (await db.execute(select(CmPost.items).where(CmPost.items.is_not(None)))).scalars():
        live |= {str(it["path"]) for it in (items or []) if isinstance(it, dict) and it.get("path")}
    for f in cm.media_dir().iterdir():
        # Sous-dossiers (zone temporaire des parcours : cm_temp_storage, ménage à part) : laissés tels quels.
        if f.is_file() and str(f) not in live and time.time() - f.stat().st_mtime > 3600:
            f.unlink(missing_ok=True)

    # Données des comptes déconnectés (règles des API : suppression des données).
    for platform, model in cm.MODELS.items():
        gone = select(model.id).where(model.revoked_at.is_not(None))
        await db.execute(delete(CmVideo).where(CmVideo.platform == platform, CmVideo.account_id.in_(gone)))
        await db.execute(delete(CmComment).where(CmComment.platform == platform, CmComment.account_id.in_(gone)))
        await db.execute(delete(CmAccountStat).where(CmAccountStat.platform == platform,
                                                     CmAccountStat.account_id.in_(gone)))
        await db.execute(delete(CmExportDay).where(CmExportDay.platform == platform, CmExportDay.account_id.in_(gone)))
        alive = select(model.id)
        await db.execute(delete(CmVideo).where(CmVideo.platform == platform, CmVideo.account_id.not_in(alive)))
        await db.execute(delete(CmComment).where(CmComment.platform == platform, CmComment.account_id.not_in(alive)))
        await db.execute(delete(CmAccountStat).where(CmAccountStat.platform == platform,
                                                     CmAccountStat.account_id.not_in(alive)))
        await db.execute(delete(CmExportDay).where(CmExportDay.platform == platform,
                                                   CmExportDay.account_id.not_in(alive)))
    # Demandes de suppression Meta : les données des comptes déconnectés viennent d'être supprimées.
    await db.execute(update(IgDeletionRequest).where(IgDeletionRequest.status == "received",
                                                   IgDeletionRequest.created_at <= now)
                     .values(status="done", completed_at=now))
    # Commentaires relevés il y a plus de 12 mois (pages de confidentialité).
    await db.execute(delete(CmComment).where(CmComment.created_at < now - timedelta(days=365)))
    # Historique ancien.
    await db.execute(delete(CmPost).where(CmPost.created_at < now - HISTORY_RETENTION,
                                          CmPost.media_path.is_(None)))
    # Assistant Chapote CM : conversations « mes données » au-delà de la durée de conservation.
    from src.services import cm_assistant
    await cm_assistant.purge_expired(db)
    await db.commit()


HOUSEKEEPING_EVERY = 3600.0
_housekeeping_at = 0.0


async def housekeeping(db: AsyncSession) -> None:
    """Une fois par heure : sessions et appareils de confiance terminés (navigateur et empreinte de l'adresse
    gardés le temps de l'alerte de nouvelle connexion), cloche de plus de 30 jours et réservations d'envoi
    dépassées."""
    global _housekeeping_at
    if time.time() - _housekeeping_at < HOUSEKEEPING_EVERY:
        return
    _housekeeping_at = time.time()
    from src.services import auth_sessions, cm_push
    await auth_sessions.purge_expired(db)
    await cm_push.purge(db)
    # Drive resté sur des comptes perso vides alors que les comptes sont dans l'équipe : il les suit.
    await cm_archive.adopt_orphan_links_all(db)
    # « Supprimer les données » : copies masquées arrivées au bout de la durée légale.
    from src.services import cm_account_data
    await cm_account_data.purge_expired(db)


async def waitlist_reminders(db: AsyncSession) -> None:
    """Relance des inscrits de la liste d'attente qui n'ont pas finalisé le questionnaire (routers/cm_launch.py)."""
    from src.routers import cm_launch as launch_router
    await launch_router.remind_due(db)
    await launch_router.notify_admins_due(db)      # « X a rejoint la bêta… » aux superadmins, 5 min après


async def tick(db: AsyncSession) -> None:
    for step in (dispatch_due, follow_pending, refresh_instagram_tokens, sync_due, cleanup,
                 cm_library.detect_shared, cm_library.scan_due, cm_library.organize_published, cm_inbox.sync_due, cm_keywords.auto_due,
                 cm_archive.launch_due, cm_legal.send_due, cm_provisional.purge_expired, waitlist_reminders,
                 housekeeping):
        try:
            await step(db)
        except Exception:
            logger.exception("cm : tâche planifiée %s en échec", step.__name__)
            await db.rollback()


async def scheduler_loop() -> None:
    while True:
        try:
            if await _tick_lock.claim(str(int(time.time() // TICK_SECONDS))):
                async with AsyncSessionLocal() as db:
                    await tick(db)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("cm : boucle planifiée en échec")
        await asyncio.sleep(TICK_SECONDS)


def start_scheduler() -> None:
    global _scheduler_task
    if _scheduler_task is None:
        _scheduler_task = asyncio.create_task(scheduler_loop())


async def stop_scheduler() -> None:
    global _scheduler_task
    if _scheduler_task is not None:
        _scheduler_task.cancel()
        try:
            await _scheduler_task
        except asyncio.CancelledError:
            pass
        _scheduler_task = None


