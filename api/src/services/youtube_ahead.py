"""Vidéo longue YouTube envoyée avant sa sortie, en privé, avec `status.publishAt` = heure de la cible : YouTube la
rend publique lui-même à l'heure dite. La cible reste `SCHEDULED` jusqu'à son heure ; l'avancement est
lisible dans `options.youtube_upload` {state: uploading | sent | processed, video_id, publish_at, studio_url}.

- `upload_ahead(db, now, adapter)` (planificateur de cm, par l'adaptateur YouTube) : avancement des vidéos déjà
  envoyées (refus de YouTube → cible en échec avant l'heure), puis envoi des cibles éligibles : vidéo de plus de
  `yt.MAX_DURATION_SEC`, visibilité publique, sortie dans `AHEAD_MIN_LEAD` au moins, chaîne avec youtube.force-ssl
  (sans elle, la vidéo envoyée ne pourrait plus être modifiée ni supprimée par cm). Une cible refusée (compte
  provisoire, droits du propriétaire, Diffusion manuelle, limites d'envoi) n'est pas envoyée à l'avance : elle part à
  son heure par `cm_jobs.dispatch_target`, qui applique ses propres règles.
- `follow_release(db, t, post, yp, now)` (suivi de la cible à son heure) : publiée quand YouTube a rendu la vidéo
  publique, avec `published_at` = heure prévue.

Importé dans les fonctions de l'adaptateur YouTube : ce module importe cm_jobs, qui importe le registre des plateformes.
"""
import logging
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import youtube as yt_models
from src.models.cm import POST_KIND_VIDEO, POST_READY, T_SCHEDULED, CmPost, CmTarget
from src.models.youtube import YouTubeAccount, YouTubePost
from src.services import cm_diffusion
from src.services import cm_jobs
from src.services import cm_platform_access
from src.services import cm_provisional
from src.services import cm_service as cm
from src.services import youtube_jobs
from src.services import youtube_service as yt
from src.services.platforms.base import Fail, Later

logger = logging.getLogger(__name__)

UPLOAD_KEY = "youtube_upload"
AHEAD_MIN_LEAD = timedelta(hours=1)
AHEAD_BATCH = 20
# Projet Google non audité : YouTube garde privée toute vidéo envoyée par l'API, publishAt compris.
RELEASE_GRACE = timedelta(minutes=30)

_STATES = {yt_models.POST_RECEIVING: "uploading", yt_models.POST_QUEUED: "uploading",
           yt_models.POST_UPLOADING: "uploading", yt_models.POST_PROCESSING: "sent",
           yt_models.POST_PUBLISHED: "processed"}


def studio_url(video_id: Optional[str]) -> Optional[str]:
    return f"https://studio.youtube.com/video/{video_id}/edit" if video_id else None


def set_upload(t: CmTarget, yp: YouTubePost) -> None:
    """Avancement de l'envoi dans les options de la cible ; les autres clés de `youtube_upload` sont gardées."""
    current = (t.options or {}).get(UPLOAD_KEY) or {}
    state = {**current, "state": _STATES.get(yp.status, current.get("state")), "video_id": yp.video_id,
             "publish_at": cm_diffusion.iso(yp.publish_at), "studio_url": studio_url(yp.video_id)}
    if state != current:
        t.options = {**(t.options or {}), UPLOAD_KEY: state}


def forget(t: CmTarget) -> None:
    """Retire l'avancement d'un envoi abandonné : une cible en échec n'affiche plus « Envoi à YouTube… »."""
    if UPLOAD_KEY in (t.options or {}):
        t.options = {k: v for k, v in t.options.items() if k != UPLOAD_KEY}


def _fail(t: CmTarget, yp: YouTubePost) -> None:
    cm_jobs.fail_target(t, yp.fail_reason or "failed", yp.error_message or "Vidéo refusée par YouTube.")
    forget(t)


async def _refresh(db: AsyncSession) -> None:
    """Avancement des vidéos envoyées à l'avance ; refusée par YouTube → cible en échec avant son heure."""
    rows = (await db.execute(
        select(CmTarget, YouTubePost).join(YouTubePost, YouTubePost.id == CmTarget.youtube_post_id)
        .where(CmTarget.platform == "youtube", CmTarget.status == T_SCHEDULED, YouTubePost.publish_at.is_not(None))
    )).all()
    for t, yp in rows:
        if yp.status == yt_models.POST_FAILED:
            _fail(t, yp)
        else:
            set_upload(t, yp)
    await db.commit()


def _eligible(t: CmTarget, post: Optional[CmPost], acc: Optional[YouTubeAccount], now: datetime) -> bool:
    return (post is not None and post.status == POST_READY and post.kind == POST_KIND_VIDEO
            and (post.duration_sec or 0) > yt.MAX_DURATION_SEC and cm.has_file(post.media_path)
            and ((t.options or {}).get("privacy_status") or "public") == "public"
            and t.scheduled_at >= now + AHEAD_MIN_LEAD
            and acc is not None and acc.revoked_at is None and not acc.needs_reconnect
            and yt.has_scope(acc, yt.SCOPE_FORCE_SSL))


async def _send(db: AsyncSession, target_id: int, now: datetime, adapter: Any) -> None:
    """Envoie une cible à l'avance, ligne verrouillée : jamais deux envois (dispatch_target la prend par un UPDATE
    sur la même ligne, et repart de `youtube_post_id`)."""
    t = (await db.execute(select(CmTarget).where(
        CmTarget.id == target_id, CmTarget.status == T_SCHEDULED, CmTarget.youtube_post_id.is_(None),
    ).with_for_update())).scalar_one_or_none()
    post = await db.get(CmPost, t.post_id) if t is not None else None
    acc = await db.get(YouTubeAccount, t.account_id) if t is not None else None
    if t is None or not _eligible(t, post, acc, now):
        await db.rollback()
        return
    if (await cm_provisional.publish_refusal(db, (post.user_id, post.owner_user_id), post.id)
            or await cm_platform_access.departure_refusal(db, t, post)):
        await db.rollback()
        return
    try:
        yp = await adapter.create_upload(db, t, post, publish_at=t.scheduled_at)
    except Later:
        await db.rollback()
        return
    except Fail as e:
        logger.info("YouTube : cible %s pas envoyée à l'avance (%s)", target_id, e.code)
        await db.rollback()
        return
    set_upload(t, yp)
    await db.commit()
    youtube_jobs.launch(yp.id)


async def upload_ahead(db: AsyncSession, now: datetime, adapter: Any) -> None:
    await _refresh(db)
    if not yt.is_enabled() or not await cm_diffusion.is_scheduled(db, "youtube"):
        return
    privacy = CmTarget.options["privacy_status"].as_string()
    ids = (await db.execute(
        select(CmTarget.id).join(CmPost, CmPost.id == CmTarget.post_id)
        .join(YouTubeAccount, YouTubeAccount.id == CmTarget.account_id)
        .where(CmTarget.platform == "youtube", CmTarget.status == T_SCHEDULED, CmTarget.youtube_post_id.is_(None),
               CmTarget.scheduled_at >= now + AHEAD_MIN_LEAD, or_(privacy.is_(None), privacy == "public"),
               CmPost.status == POST_READY, CmPost.kind == POST_KIND_VIDEO,
               CmPost.duration_sec > yt.MAX_DURATION_SEC,
               YouTubeAccount.revoked_at.is_(None), YouTubeAccount.needs_reconnect.is_(False),
               YouTubeAccount.scopes.contains(yt.SCOPE_FORCE_SSL))
        .order_by(CmTarget.scheduled_at).limit(AHEAD_BATCH)
    )).scalars().all()
    for target_id in ids:
        try:
            await _send(db, target_id, now, adapter)
        except Exception:
            logger.exception("YouTube : envoi anticipé de la cible %s en échec", target_id)
            await db.rollback()


async def follow_release(db: AsyncSession, t: CmTarget, post: Optional[CmPost], yp: YouTubePost,
                         now: datetime) -> None:
    """Cible à son heure dont la vidéo est déjà chez YouTube (pas de commit : follow_target commite). Statut relu
    jusqu'à ce que YouTube la rende publique ; illisible (jeton, réseau) : relu au passage suivant."""
    if yp.status == yt_models.POST_FAILED:
        _fail(t, yp)
        return
    set_upload(t, yp)
    if yp.status != yt_models.POST_PUBLISHED or yp.publish_at > now:
        return
    if not yp.video_id:
        cm_jobs.fail_target(t, "lost", "Publication YouTube introuvable.")
        return
    acc = await db.get(YouTubeAccount, yp.youtube_account_id)
    if acc is None:
        cm_jobs.fail_target(t, "account_removed", "Cette chaîne YouTube a été déconnectée.")
        return
    try:
        item = await yt.video_status(await yt.valid_access_token(db, acc), yp.video_id)
    except yt.ReconnectRequired:
        return
    except yt.YouTubeError as e:
        logger.info("YouTube : statut de la vidéo du post %s illisible (%s)", yp.id, e.code)
        return
    if item is None:
        cm_jobs.fail_target(t, "deleted", yt.ERROR_MESSAGES["deleted"])
        return
    privacy = (item.get("status") or {}).get("privacyStatus")
    yp.final_privacy = privacy or yp.final_privacy
    if privacy not in ("public", "unlisted"):
        if now - yp.publish_at < RELEASE_GRACE:
            return
        t.notice = yt.ERROR_MESSAGES["locked_private"]
    t.external_id = yp.video_id
    t.url = yt.video_url(yp.video_id, yp.duration_sec)
    t.published_at = yp.publish_at
    await cm_jobs._record_published(db, t, post)
