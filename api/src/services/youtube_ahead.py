"""Vidéo longue YouTube envoyée avant sa sortie, en privé, avec `status.publishAt` = heure de la cible : YouTube la
rend publique lui-même à l'heure dite. La cible reste `SCHEDULED` jusqu'à son heure ; l'avancement est
lisible dans `options.youtube_upload` {state: uploading | sent | processed, video_id, publish_at, studio_url}.

- `upload_ahead(db, now, adapter)` (planificateur de cm, par l'adaptateur YouTube) : avancement des vidéos déjà
  envoyées (refus de YouTube → cible en échec avant l'heure), puis envoi des cibles éligibles : vidéo de plus de
  `yt.MAX_DURATION_SEC`, visibilité publique, sortie dans `AHEAD_MIN_LEAD` au moins, chaîne avec youtube.force-ssl
  (sans elle, la vidéo envoyée ne pourrait plus être modifiée ni supprimée par cm). Une cible refusée (compte
  provisoire, droits du propriétaire, Diffusion manuelle, limites d'envoi) n'est pas envoyée à l'avance : elle part à
  son heure par `cm_jobs.dispatch_target`, qui applique ses propres règles.
  Avant la sortie, ce qui change dans cm est reporté sur la vidéo (`_reconcile`) : cible qui n'est plus en route
  (annulée, en pause, à publier à la main, en échec, en brouillon) ou post annulé → vidéo supprimée, jamais une
  vidéo déjà sortie (heure passée, ou publique chez YouTube : la cible est notée publiée) ; nouvelle heure
  → `publishAt` ; visibilité non publique → `publishAt` retiré, la vidéo reste privée jusqu'à l'heure ; textes et
  réglages → seuls les champs changés. Les colonnes du `YouTubePost` gardent ce que YouTube a reçu de cm : YouTube
  n'est appelé que s'il y a une différence. Une chaîne sans youtube.force-ssl ne peut pas être modifiée : notice sur
  la cible, retenté au passage suivant ; une erreur de YouTube n'est retentée qu'après `RETRY_EVERY` (quota).
- `withdraw_for_retry(db, t)` (POST /targets/{id}/retry) : la vidéo envoyée à l'avance est supprimée avant le
  nouvel essai, qui sinon la publierait une deuxième fois ; impossible → nouvel essai refusé.
- `thumbnail(db, t, post, yp)` : couverture du post posée en miniature d'une vidéo longue dès que YouTube a son id
  (envoyée à l'avance comme à l'heure), reposée si la couverture est plus récente que `thumbnail_set_at`. Refus de
  YouTube (chaîne non vérifiée) : notice, la vidéo continue ; erreur passagère : retentée après `RETRY_EVERY`.
- `follow_release(db, t, post, yp, now)` (suivi de la cible à son heure) : publiée quand YouTube a rendu la vidéo
  publique, avec `published_at` = heure prévue ; sortie avancée (« Publier maintenant ») ou visibilité non publique :
  cm lui donne sa visibilité tout de suite.

Importé dans les fonctions de l'adaptateur YouTube : ce module importe cm_jobs, qui importe le registre des plateformes.
"""
import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models import youtube as yt_models
from src.models.cm import (
    POST_CANCELLED,
    POST_KIND_VIDEO,
    POST_READY,
    T_CANCELLED,
    T_DISPATCHING,
    T_PUBLISHED,
    T_PUBLISHING,
    T_SCHEDULED,
    CmPost,
    CmTarget,
)
from src.models.cm_media import CmMediaObject
from src.models.youtube import YouTubeAccount, YouTubePost
from src.services import cm_diffusion
from src.services import cm_jobs
from src.services import cm_media_store as store
from src.services import cm_platform_access
from src.services import cm_provisional
from src.services import cm_service as cm
from src.services import youtube_jobs
from src.services import youtube_service as yt
from src.services.platforms.base import Fail, Later

logger = logging.getLogger(__name__)

UPLOAD_KEY = yt.UPLOAD_OPTION
AHEAD_MIN_LEAD = timedelta(hours=1)
AHEAD_BATCH = 20
# publishAt doit être dans le futur quand YouTube le reçoit : plus près, la sortie se fait par `follow_release`.
SYNC_MIN_LEAD = timedelta(minutes=2)
WITHDRAWN = "Vidéo supprimée de YouTube : publication annulée dans cm avant sa sortie."
RECONNECT_NOTICE = "YouTube : reconnectez la chaîne pour que cm reporte vos changements sur la vidéo déjà envoyée."
LATE_NOTICE = "Publication annulée trop tard : la vidéo est déjà sortie sur YouTube."
RETRY_REFUSED = ("YouTube : la vidéo déjà envoyée n'a pas pu être retirée de la chaîne. Reconnectez la chaîne puis "
                 "relancez : un nouvel essai maintenant la publierait deux fois.")
RETRY_RELEASED = "YouTube : la vidéo est déjà sortie sur la chaîne. Un nouvel essai la publierait une deuxième fois."
RETRY_EVERY = timedelta(minutes=30)
THUMB_REFUSED = ("YouTube a refusé la miniature personnalisée (chaîne à vérifier sur youtube.com/verify) : la vidéo "
                 "garde celle choisie par YouTube.")
_THUMB_REFUSALS = (400, 403, 413)
_OUT = ("public", "unlisted")
# Projet Google non audité : YouTube garde privée toute vidéo envoyée par l'API, publishAt compris.
RELEASE_GRACE = timedelta(minutes=30)

_STATES = {yt_models.POST_RECEIVING: "uploading", yt_models.POST_QUEUED: "uploading",
           yt_models.POST_UPLOADING: "uploading", yt_models.POST_PROCESSING: "sent",
           yt_models.POST_PUBLISHED: "processed"}
_ON_TRACK = (T_SCHEDULED, T_DISPATCHING, T_PUBLISHING)
_SNIPPET = {"title": "title", "description": "description", "tags": "tags", "category_id": "categoryId"}
_STATUS = {"made_for_kids": "selfDeclaredMadeForKids", "synthetic_media": "containsSyntheticMedia"}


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


def _note(t: CmTarget, message: str, retry_at: Optional[datetime] = None) -> None:
    """Notice posée par ce module, retenue dans `youtube_upload` pour n'effacer qu'elle une fois l'appel réussi ;
    `retry_at` : pas de nouvel appel avant."""
    upload = {**((t.options or {}).get(UPLOAD_KEY) or {}), "notice": message, "retry_at": cm_diffusion.iso(retry_at)}
    t.notice = message
    t.options = {**(t.options or {}), UPLOAD_KEY: upload}


def _clear_note(t: CmTarget) -> None:
    upload = (t.options or {}).get(UPLOAD_KEY) or {}
    if "notice" in upload:
        if t.notice == upload["notice"]:
            t.notice = None
        t.options = {**t.options, UPLOAD_KEY: {k: v for k, v in upload.items() if k not in ("notice", "retry_at")}}


def _waiting(t: CmTarget, key: str = "retry_at") -> bool:
    retry_at = ((t.options or {}).get(UPLOAD_KEY) or {}).get(key)
    return bool(retry_at) and datetime.fromisoformat(retry_at.rstrip("Z")) > utcnow()


async def _youtube(db: AsyncSession, t: CmTarget, yp: YouTubePost, call, force: bool = False) -> Any:
    """`call(jeton, video_id)` sur la vidéo envoyée à l'avance. None : pas fait (notice, retenté au passage suivant,
    ou après `RETRY_EVERY` si YouTube a refusé, sauf `force`) ; False : la vidéo n'existe plus chez YouTube."""
    if not force and _waiting(t):
        return None
    acc = await db.get(YouTubeAccount, yp.youtube_account_id)
    if acc is None:
        return False
    if not yt.has_scope(acc, yt.SCOPE_FORCE_SSL):
        _note(t, RECONNECT_NOTICE)
        return None
    try:
        done = await call(await yt.valid_access_token(db, acc), yp.video_id)
    except yt.ReconnectRequired:
        _note(t, RECONNECT_NOTICE)
        return None
    except yt.YouTubeError as e:
        logger.warning("YouTube : vidéo du post %s pas mise à jour (%s, HTTP %s)", yp.id, e.code, e.http_status)
        _note(t, e.describe(), utcnow() + RETRY_EVERY)
        return None
    _clear_note(t)
    return done


async def _privacy(token: str, video_id: str) -> Any:
    """Visibilité relue chez YouTube ; False si la vidéo n'existe plus."""
    item = await yt.video_status(token, video_id)
    return False if item is None else (item.get("status") or {}).get("privacyStatus") or "private"


async def _cover_time(db: AsyncSession, path: str) -> Optional[datetime]:
    """Heure du fichier de couverture (objet du magasin de médias : son rangement), comparée à `thumbnail_set_at`."""
    key = store.key_of(path)
    if key is None:
        stamp = os.path.getmtime(path)
        return datetime.fromtimestamp(stamp, timezone.utc).replace(tzinfo=None)
    return (await db.execute(select(CmMediaObject.created_at).where(CmMediaObject.key == key))).scalar_one_or_none()


async def thumbnail(db: AsyncSession, t: CmTarget, post: Optional[CmPost], yp: YouTubePost) -> None:
    """Couverture posée en miniature d'une vidéo longue dont YouTube a l'id (pas de commit). Une miniature déjà posée
    ou refusée n'est reposée que si la couverture est plus récente."""
    if (post is None or not yp.video_id or yp.status == yt_models.POST_FAILED or not cm.has_file(post.cover_path)
            or (post.duration_sec or 0) <= yt.MAX_DURATION_SEC or _waiting(t, "thumbnail_retry_at")):
        return
    changed = await _cover_time(db, post.cover_path)
    if yp.thumbnail_set_at is not None and (changed is None or changed <= yp.thumbnail_set_at):
        return
    acc = await db.get(YouTubeAccount, yp.youtube_account_id)
    if acc is None:
        return
    try:
        async with cm.local_file(post.cover_path) as local:
            data = await asyncio.to_thread(Path(local).read_bytes)
        await yt.set_thumbnail(await yt.valid_access_token(db, acc), yp.video_id, data)
    except yt.ReconnectRequired:
        return
    except yt.YouTubeError as e:
        if e.http_status not in _THUMB_REFUSALS:
            logger.warning("YouTube : miniature du post %s pas posée (%s, HTTP %s)", yp.id, e.code, e.http_status)
            upload = {**((t.options or {}).get(UPLOAD_KEY) or {}),
                      "thumbnail_retry_at": cm_diffusion.iso(utcnow() + RETRY_EVERY)}
            t.options = {**(t.options or {}), UPLOAD_KEY: upload}
            return
        yp.thumbnail_status, t.notice = "refused", THUMB_REFUSED
    except (OSError, ValueError):
        logger.warning("YouTube : couverture du post %s illisible pour la miniature", yp.id)
        yp.thumbnail_status, t.notice = "refused", THUMB_REFUSED
    else:
        yp.thumbnail_status = "set"
        if t.notice == THUMB_REFUSED:
            t.notice = None
    yp.thumbnail_set_at = utcnow()


def _changes(t: CmTarget, post: CmPost, yp: YouTubePost, now: datetime) -> tuple[dict, dict, dict]:
    """(snippet, status, colonnes du YouTubePost) : ce qui a changé dans cm depuis le dernier envoi à YouTube."""
    wanted = yt.upload_fields(t.options or {}, post.title)
    snippet: dict[str, Any] = {}
    status: dict[str, Any] = {}
    cols: dict[str, Any] = {}
    for col, key in _SNIPPET.items():
        if (wanted[col] or None) != (getattr(yp, col) or None):
            cols[col] = snippet[key] = wanted[col]
    if wanted["default_language"] != yp.default_language:
        cols["default_language"] = snippet["defaultLanguage"] = wanted["default_language"]
        snippet["defaultAudioLanguage"] = wanted["default_language"]
    for col, key in _STATUS.items():
        if wanted[col] != bool(getattr(yp, col)):
            cols[col] = status[key] = wanted[col]
    privacy = wanted["privacy_status"]
    if (t.scheduled_at != yp.publish_at or privacy != yp.privacy_status) and t.scheduled_at > now + SYNC_MIN_LEAD:
        cols["publish_at"], cols["privacy_status"] = t.scheduled_at, privacy
        status["privacyStatus"] = "private"
        status["publishAt"] = yt.rfc3339(t.scheduled_at) if privacy == "public" else None
    return snippet, status, cols


def _withdrawn(t: CmTarget, yp: YouTubePost) -> None:
    yp.status, yp.upload_status = yt_models.POST_FAILED, "deleted"
    yp.fail_reason, yp.error_message = "withdrawn", WITHDRAWN
    t.youtube_post_id = None
    forget(t)


async def _withdraw(t: CmTarget, yp: YouTubePost, post: CmPost, db: AsyncSession, now: datetime) -> None:
    """Cible qui ne sortira pas : vidéo supprimée chez YouTube, cible détachée (elle sera renvoyée si elle repart).
    Une vidéo déjà sortie n'est jamais supprimée : cible notée publiée, ou notice si elle a été annulée."""
    privacy = await _youtube(db, t, yp, _privacy)
    if privacy is None:
        return
    if privacy in _OUT:
        if t.status == T_CANCELLED or post.status == POST_CANCELLED:
            t.notice = LATE_NOTICE
            t.youtube_post_id = None
        else:
            t.notice = None
            await _published(db, t, post, yp, yp.publish_at)
        return
    if privacy is not False:
        if yp.publish_at <= now or await _youtube(db, t, yp, yt.delete_video) is None:
            return
    _withdrawn(t, yp)


async def withdraw_for_retry(db: AsyncSession, t: CmTarget) -> Optional[str]:
    """Avant un nouvel essai d'une cible : sa vidéo envoyée à l'avance et pas sortie est supprimée chez YouTube.
    Rend le message de refus du nouvel essai (vidéo déjà sortie, ou suppression impossible), sinon None."""
    yp = await db.get(YouTubePost, t.youtube_post_id) if t.youtube_post_id else None
    if yp is None or yp.publish_at is None or not yp.video_id or yp.status == yt_models.POST_FAILED:
        return None
    privacy = await _youtube(db, t, yp, _privacy, force=True)
    if privacy in _OUT:
        return RETRY_RELEASED
    if privacy is None or (privacy is not False and await _youtube(db, t, yp, yt.delete_video, force=True) is None):
        return RETRY_REFUSED
    _withdrawn(t, yp)
    return None


async def _sync(t: CmTarget, post: CmPost, yp: YouTubePost, db: AsyncSession, now: datetime) -> None:
    snippet, status, cols = _changes(t, post, yp, now)
    if not cols:
        return
    found = await _youtube(db, t, yp, lambda token, video_id: yt.update_video(token, video_id, snippet, status,
                                                                              synthetic=yp.synthetic_media))
    if found is False:
        _gone(t)
    elif found:
        for col, value in cols.items():
            setattr(yp, col, value)
        set_upload(t, yp)


def _gone(t: CmTarget) -> None:
    cm_jobs.fail_target(t, "deleted", yt.ERROR_MESSAGES["deleted"])
    forget(t)


async def _reconcile(db: AsyncSession, now: datetime) -> None:
    """Vidéos envoyées à l'avance et pas encore sorties : ce qui a changé dans cm est reporté chez YouTube."""
    ids = (await db.execute(
        select(CmTarget.id).join(YouTubePost, YouTubePost.id == CmTarget.youtube_post_id)
        .where(CmTarget.platform == "youtube", CmTarget.status != T_PUBLISHED, YouTubePost.publish_at.is_not(None),
               YouTubePost.video_id.is_not(None), YouTubePost.status != yt_models.POST_FAILED,
               YouTubePost.publish_at > now - RELEASE_GRACE)
    )).scalars().all()
    for target_id in ids:
        try:
            t = await db.get(CmTarget, target_id)
            yp = await db.get(YouTubePost, t.youtube_post_id)
            post = await db.get(CmPost, t.post_id)
            if t.status not in _ON_TRACK or post.status == POST_CANCELLED:
                await _withdraw(t, yp, post, db, now)
            elif t.status == T_SCHEDULED:
                await _sync(t, post, yp, db, now)
                await thumbnail(db, t, post, yp)
            await db.commit()
        except Exception:
            logger.exception("YouTube : report sur la vidéo de la cible %s en échec", target_id)
            await db.rollback()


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
    forget(t)
    set_upload(t, yp)
    await db.commit()
    youtube_jobs.launch(yp.id)


async def upload_ahead(db: AsyncSession, now: datetime, adapter: Any) -> None:
    await _refresh(db)
    await _reconcile(db, now)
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
    if yp.status != yt_models.POST_PUBLISHED:
        return
    if not yp.video_id:
        cm_jobs.fail_target(t, "lost", "Publication YouTube introuvable.")
        return
    privacy = (t.options or {}).get("privacy_status") or "public"
    if yp.publish_at > now or privacy != "public" or yp.privacy_status != "public":
        await _release_now(db, t, post, yp, privacy)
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
    await _published(db, t, post, yp, yp.publish_at)


async def _release_now(db: AsyncSession, t: CmTarget, post: Optional[CmPost], yp: YouTubePost, privacy: str) -> None:
    """Sortie décidée par cm : visibilité voulue posée tout de suite, `publishAt` retiré. Rien à envoyer pour une
    vidéo qui reste privée et n'a plus de `publishAt`."""
    if privacy != "private" or yp.privacy_status == "public":
        status = {"privacyStatus": privacy, "publishAt": None}
        found = await _youtube(db, t, yp, lambda token, video_id: yt.update_video(token, video_id, {}, status,
                                                                                  synthetic=yp.synthetic_media))
        if not found:
            if found is False:
                _gone(t)
            return
    yp.privacy_status = yp.final_privacy = privacy
    await _published(db, t, post, yp, t.scheduled_at)


async def _published(db: AsyncSession, t: CmTarget, post: Optional[CmPost], yp: YouTubePost, at: datetime) -> None:
    t.external_id = yp.video_id
    t.url = yt.video_url(yp.video_id, yp.duration_sec)
    t.published_at = at
    await cm_jobs._record_published(db, t, post)
