"""Tâches de fond du module YouTube : envoi des vidéos, suivi du traitement,
vérification quotidienne des chaînes, nettoyage des fichiers temporaires.

- `launch(post_id)` : après validation serveur, ouvre la session d'envoi
  « resumable », envoie le fichier, supprime le fichier (succès comme échec),
  puis suit le traitement YouTube quelques minutes. Envoi d'une publication cm :
  la vidéo du post est lue sans copie (fichier local, ou objet du magasin lu par
  plages, morceau par morceau), et rouverte si elle a été remplacée pendant
  l'ouverture.
- `scheduler_loop()` : 1 tick / min, un seul worker par tick (jeton Redis) :
  suivi des vidéos en traitement, vérification quotidienne des chaînes
  (refresh + nom/avatar à jour ; invalid_grant => « à reconnecter »), abandon
  des envois bloqués, purge des fichiers orphelins et de l'historique ancien
  (sauf l'envoi d'une cible cm pas terminée : il sortirait de nouveau).

Aucun jeton ni URL de session d'envoi n'est jamais loggé ni stocké.
"""
import asyncio
import logging
import os
import time
from contextlib import suppress
from datetime import timedelta
from pathlib import Path
from typing import BinaryIO, Callable, Optional

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.models.cm import T_FINAL, CmPost, CmTarget
from src.models.youtube import (
    POST_ACTIVE,
    POST_FAILED,
    POST_PROCESSING,
    POST_PUBLISHED,
    POST_QUEUED,
    POST_RECEIVING,
    POST_UPLOADING,
    YouTubeAccount,
    YouTubePost,
)
from src.services import youtube_service as yt
from src.services.background import spawn_background
from src.services.rate_limit import SingleUseTokens

logger = logging.getLogger(__name__)

TICK_SECONDS = 60
FOLLOW_INTERVAL = 10
FOLLOW_DURATION = 180
# Vidéo introuvable juste après l'envoi : délai de propagation toléré.
NOT_FOUND_GRACE = timedelta(minutes=15)
PROCESSING_TIMEOUT = timedelta(hours=24)
RECEIVING_TIMEOUT = timedelta(hours=2)
UPLOADING_TIMEOUT = timedelta(hours=3)
# L'envoi d'une vidéo longue ne touche pas la ligne pendant des minutes : la tâche vivante rafraîchit
# `updated_at` tous les `HEARTBEAT` ; sans nouvelle depuis `STALE_AFTER`, elle s'est arrêtée (redémarrage).
HEARTBEAT = timedelta(minutes=2)
STALE_AFTER = timedelta(minutes=10)
ACCOUNT_CHECK_EVERY = timedelta(hours=24)
# Règles des API YouTube : données d'une chaîne dont l'accès est retiré
# supprimées sous 7 jours. Une chaîne « à reconnecter » depuis 7 jours est
# déconnectée (jetons effacés).
RECONNECT_GRACE = timedelta(days=7)
HISTORY_RETENTION = timedelta(days=365)

_tick_lock = SingleUseTokens("rl:youtubesched:", TICK_SECONDS - 5)
_scheduler_task: Optional[asyncio.Task] = None


def tmp_dir() -> Path:
    p = Path(settings.YOUTUBE_TMP_DIR)
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def _unlink(path: Optional[str], post_id: int) -> None:
    if path:
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        except OSError as e:
            logger.warning("YouTube : suppression du fichier temporaire du post %s impossible (%s)", post_id, e)


def remove_tmp(post: YouTubePost) -> None:
    if post.tmp_path:
        _unlink(post.tmp_path, post.id)
        post.tmp_path = None


def _fail(post: YouTubePost, code: str, message: str) -> None:
    post.status = POST_FAILED
    post.fail_reason = code
    post.error_message = message
    remove_tmp(post)


async def _cm_post_id(db: AsyncSession, post) -> Optional[int]:
    """Publication cm d'où vient cet envoi (exception de la publication de test des parcours), ou None."""
    return (await db.execute(select(CmTarget.post_id).where(CmTarget.youtube_post_id == post.id).limit(1))).scalar_one_or_none()


async def _source(db: AsyncSession, post: YouTubePost) -> Optional[str]:
    """Vidéo de la publication cm de cet envoi, relue dans la base (un remplacement a pu la changer)."""
    return (await db.execute(select(CmPost.media_path).join(CmTarget, CmTarget.post_id == CmPost.id)
                             .where(CmTarget.youtube_post_id == post.id).limit(1))).scalar_one_or_none()


async def _open_source(db: AsyncSession, post: YouTubePost) -> BinaryIO:
    """Vidéo du post cm ouverte en lecture, sans copie (`cm_jobs.open_media`). Remplacée pendant l'ouverture :
    rouverte, YouTube ne reçoit jamais l'ancienne. FileNotFoundError si elle manque."""
    from src.services import cm_jobs                # cm_jobs importe les adaptateurs, qui importent ce module
    for _ in range(2):
        source = await _source(db, post)
        if not source:
            break
        f = await asyncio.to_thread(cm_jobs.open_media, source)
        if await _source(db, post) == source:
            return f
        f.close()
    raise FileNotFoundError("vidéo de la publication cm introuvable")


# --------------------------------------------------------------------------
# Envoi d'une publication
# --------------------------------------------------------------------------

class _Superseded(Exception):
    """La ligne n'est plus à écrire par cette tâche : reprise par `resume_stale`, ou vidéo notée malgré une erreur."""


async def _own(db: AsyncSession, post_id: int, run: int) -> bool:
    """La ligne est encore à la tâche `run`. Verrouillée jusqu'au commit qui suit : `resume_stale` ne la reprend
    pas entre ce contrôle et l'écriture."""
    current = (await db.execute(select(YouTubePost.upload_run).where(YouTubePost.id == post_id)
                                .with_for_update())).scalar_one_or_none()
    return current == run


async def _drop(db: AsyncSession, post_id: int, tmp: Optional[str]) -> bool:
    """Rien n'est écrit sur la ligne ; seul le fichier temporaire de cette tâche est supprimé."""
    with suppress(Exception):       # base injoignable : la transaction meurt avec la connexion
        await db.rollback()
    _unlink(tmp, post_id)
    return False


async def _settle(db: AsyncSession, post_id: int, run: int, tmp: Optional[str], code: str, message: str) -> bool:
    """Envoi fini sans vidéo chez YouTube : échec noté si la ligne est encore à cette tâche. Reprise entre-temps, ou
    base injoignable : rien n'est écrit (une ligne restée en cours est relancée par `resume_stale`)."""
    try:
        if await _own(db, post_id, run):
            _fail(await db.get(YouTubePost, post_id), code, message)
            await db.commit()
            _unlink(tmp, post_id)
            return True
    except Exception as e:  # noqa: BLE001 — base injoignable
        logger.warning("YouTube : échec de l'envoi du post %s pas noté (%s)", post_id, type(e).__name__)
    return await _drop(db, post_id, tmp)


async def _discard(db: AsyncSession, token: str, post_id: int, run: int, video_id: str) -> bool:
    """Vidéo qu'une tâche n'a peut-être pas notée : supprimée chez YouTube, sinon elle sortirait sans être suivie ;
    gardée (True) si une autre connexion la lit sur la ligne de la tâche `run` (commit accepté avant une coupure)."""
    noted = select(YouTubePost.id).filter_by(id=post_id, video_id=video_id, upload_run=run)
    with suppress(Exception):       # base injoignable : vidéo traitée comme non notée
        async with db.bind.connect() as conn:
            if (await conn.execute(noted)).first():
                return True
    try:
        await yt.delete_video(token, video_id)
        logger.info("YouTube : vidéo de l'envoi en double du post %s supprimée", post_id)
    except Exception as e:  # noqa: BLE001 — rien d'autre à tenter : l'erreur est journalisée
        logger.error("YouTube : vidéo %s du post %s pas notée ni supprimée (%s) : à supprimer dans YouTube Studio",
                     video_id, post_id, type(e).__name__)
    return False


async def _record(db: AsyncSession, post: YouTubePost, run: int, video: dict, token: str) -> None:
    """Vidéo reçue par YouTube notée sur la ligne ; erreur : `_discard`, puis l'exception (`_Superseded` si notée)."""
    post_id = post.id
    try:
        if not await _own(db, post_id, run):
            raise _Superseded()
        post.video_id = video["id"]
        st = video.get("status") or {}
        post.upload_status = st.get("uploadStatus")
        post.final_privacy = st.get("privacyStatus")
        post.status = POST_PROCESSING
        post.error_message = None
        remove_tmp(post)
        await db.commit()
    except BaseException as e:
        if await _discard(db, token, post_id, run, video["id"]) and isinstance(e, Exception):
            raise _Superseded() from e
        raise


async def process_post(db: AsyncSession, post: YouTubePost, run: Optional[int] = None) -> bool:
    """Session d'envoi + morceaux depuis le fichier temporaire, ou depuis la vidéo du post cm lue sans copie, pour la
    tâche `run` (`upload_run` à son départ). Le fichier temporaire est supprimé dans tous les cas. Ne lève pas :
    l'échec est porté par le post. Rend False si la ligne a été reprise par `resume_stale` (rien n'est écrit, la
    vidéo créée par cette tâche est supprimée chez YouTube) ou si la base n'a pas pu noter la fin de l'envoi, ou pas
    confirmé un commit qu'elle avait accepté."""
    if post.status != POST_QUEUED:
        return True
    post_id, run = post.id, post.upload_run if run is None else run
    # Compte pas encore finalisé (parcours d'inscription cm) : rien ne part, même par une nouvelle tentative.
    from src.services import cm_provisional
    refusal = await cm_provisional.publish_refusal(db, (post.owner_user_id, post.user_id), await _cm_post_id(db, post))
    if refusal:
        return await _settle(db, post_id, run, None, "signup_unfinished", refusal)
    tmp = post.tmp_path
    acc = await db.get(YouTubeAccount, post.youtube_account_id)
    source: Optional[BinaryIO] = None
    if tmp is None:
        try:
            source = await _open_source(db, post)
        except Exception as e:  # noqa: BLE001 — fichier local ou magasin des médias : l'envoi échoue
            logger.warning("YouTube : vidéo du post %s pas ouverte pour l'envoi (%s)", post_id, type(e).__name__)
            return await _settle(db, post_id, run, None, "media_missing",
                                 "La vidéo n'est plus disponible : recréez la publication.")
    try:
        if acc is None:
            raise yt.ReconnectRequired("chaîne supprimée")
        if not await _own(db, post_id, run):
            raise _Superseded()
        post.status = POST_UPLOADING
        await db.commit()
        token = await yt.valid_access_token(db, acc)
        session_url = await yt.start_upload(token, yt.video_resource(post), post.video_size,
                                            post.mime_type, post.notify_subscribers)
        video = await yt.upload_file(session_url, tmp if source is None else source, post.video_size,
                                     post.mime_type)
        if not video.get("id"):
            raise yt.YouTubeError("invalid_response", "Identifiant de vidéo absent")
        await _record(db, post, run, video, token)
    except _Superseded:
        logger.info("YouTube : envoi du post %s repris par une autre tâche, ou vidéo déjà notée", post_id)
        return await _drop(db, post_id, tmp)
    except yt.ReconnectRequired:
        return await _settle(db, post_id, run, tmp, "reconnect_required", yt.ERROR_MESSAGES["invalid_grant"])
    except yt.YouTubeError as e:
        logger.warning("YouTube : envoi du post %s refusé (%s, HTTP %s)", post_id, e.code, e.http_status)
        return await _settle(db, post_id, run, tmp, e.code, e.describe())
    except Exception:
        logger.exception("YouTube : envoi du post %s en échec", post_id)
        return await _settle(db, post_id, run, tmp, "internal_error",
                             "Erreur interne pendant l'envoi de la vidéo à YouTube. Réessayez.")
    finally:
        if source is not None:
            source.close()
    if post.publish_at is not None:
        await _withdraw_if_stopped(db, post)
    return True


async def _withdraw_if_stopped(db: AsyncSession, post: YouTubePost) -> None:
    """Envoi anticipé fini : vidéo retirée si la cible ne doit plus sortir (youtube_ahead.withdraw_just_sent). Une
    erreur ici ne touche pas l'envoi, déjà chez YouTube : le passage suivant du planificateur reprend la vidéo."""
    from src.services import youtube_ahead          # youtube_ahead importe ce module
    try:
        await youtube_ahead.withdraw_just_sent(db, post)
    except Exception:
        logger.exception("YouTube : retrait de la vidéo du post %s après son envoi en échec", post.id)
        await db.rollback()
        await db.refresh(post)


def apply_video_status(post: YouTubePost, item: Optional[dict]) -> None:
    """Met à jour le post d'après la ressource vidéo relue chez YouTube."""
    now = utcnow()
    if item is None:
        if now - post.created_at > NOT_FOUND_GRACE:
            _fail(post, "deleted", yt.ERROR_MESSAGES["deleted"])
        return
    st = item.get("status") or {}
    upload = st.get("uploadStatus")
    post.upload_status = upload
    post.final_privacy = st.get("privacyStatus") or post.final_privacy
    if upload == "processed":
        post.status = POST_PUBLISHED
        # Projet non audité : YouTube force « private ».
        if post.privacy_status != "private" and not post.publish_at and post.final_privacy == "private":
            post.fail_reason = "locked_private"
            post.error_message = yt.ERROR_MESSAGES["locked_private"]
    elif upload == "failed":
        reason = st.get("failureReason") or "failed"
        _fail(post, reason, yt.ERROR_MESSAGES.get(reason, f"Traitement refusé par YouTube ({reason})."))
    elif upload == "rejected":
        reason = st.get("rejectionReason") or "rejected"
        _fail(post, reason, yt.ERROR_MESSAGES.get(reason, f"Vidéo refusée par YouTube ({reason})."))
    elif upload == "deleted":
        _fail(post, "deleted", yt.ERROR_MESSAGES["deleted"])


async def poll_post(db: AsyncSession, post: YouTubePost) -> None:
    if not post.video_id or post.status != POST_PROCESSING:
        return
    acc = await db.get(YouTubeAccount, post.youtube_account_id)
    if acc is None:
        return
    post.updated_at = utcnow()
    try:
        token = await yt.valid_access_token(db, acc)
        item = await yt.video_status(token, post.video_id)
    except yt.ReconnectRequired:
        await db.commit()
        return
    except yt.YouTubeError as e:
        logger.info("YouTube : statut du post %s illisible (%s)", post.id, e.code)
        await db.commit()
        return
    apply_video_status(post, item)
    await db.commit()


async def _heartbeat(post_id: int, run: int, session_factory: Callable) -> None:
    while True:
        await asyncio.sleep(HEARTBEAT.total_seconds())
        try:
            async with session_factory() as db:
                await db.execute(update(YouTubePost).where(
                    YouTubePost.id == post_id, YouTubePost.upload_run == run,
                    YouTubePost.status.in_((POST_QUEUED, POST_UPLOADING)))
                    .values(updated_at=utcnow()))
                await db.commit()
        except Exception:  # noqa: BLE001 — un battement manqué est repris au suivant
            logger.warning("YouTube : envoi du post %s pas signalé vivant", post_id)


async def run_post(post_id: int, session_factory: Callable = AsyncSessionLocal) -> None:
    async with session_factory() as db:
        post = await db.get(YouTubePost, post_id)
        if post is None:
            return
        run = post.upload_run
        beat = asyncio.create_task(_heartbeat(post_id, run, session_factory))
        try:
            kept = await process_post(db, post, run)
        finally:
            beat.cancel()
        if not kept:
            return
        started = time.monotonic()
        while post.status == POST_PROCESSING and time.monotonic() - started < FOLLOW_DURATION:
            await asyncio.sleep(FOLLOW_INTERVAL)
            await db.refresh(post)
            await poll_post(db, post)


def launch(post_id: int) -> None:
    """Point d'entrée du routeur (remplacé dans les tests)."""
    spawn_background(run_post(post_id), error_label=f"YouTube : publication {post_id} en échec")


# --------------------------------------------------------------------------
# Tâches planifiées
# --------------------------------------------------------------------------

async def check_accounts(db: AsyncSession) -> None:
    """Une fois par jour et par chaîne : refresh forcé (détecte une
    autorisation retirée) et nom / avatar à jour."""
    accounts = (await db.execute(
        select(YouTubeAccount).where(
            YouTubeAccount.revoked_at.is_(None),
            YouTubeAccount.needs_reconnect.is_(False),
            YouTubeAccount.updated_at < utcnow() - ACCOUNT_CHECK_EVERY,
        )
    )).scalars().all()
    for acc in accounts:
        try:
            token = await yt.valid_access_token(db, acc, force_refresh=True)
            ch = await yt.my_channel(token)
            acc.title = ch["title"] or acc.title
            acc.handle = ch["handle"] or acc.handle
            acc.thumbnail_url = ch["thumbnail_url"] or acc.thumbnail_url
            acc.updated_at = utcnow()
            await db.commit()
        except yt.ReconnectRequired:
            continue
        except yt.YouTubeError as e:
            logger.warning("YouTube : vérification de la chaîne %s en échec (%s)", acc.id, e.code)


async def resume_stale(db: AsyncSession) -> None:
    """Envois anticipés d'une publication cm sans nouvelles de leur tâche depuis `STALE_AFTER` (arrêt pendant
    l'envoi, ou base injoignable pour ses battements) : relancés depuis le début, une seule fois par arrêt
    (UPDATE conditionnel qui augmente `upload_run`). Une tâche encore vivante voit le nouveau numéro avant d'écrire :
    elle s'arrête et supprime la vidéo qu'elle vient de créer (`process_post`). YouTube ne crée la vidéo qu'une fois
    l'envoi fini, et une tâche qui ne peut pas la noter la supprime ; seule une tâche tuée entre la fin de l'envoi et
    le commit de `video_id` laisse une vidéo que la relance ne voit pas. Au-delà de `UPLOADING_TIMEOUT` après sa
    création, l'envoi est laissé à `cleanup_stale`, qui le passe en échec."""
    now = utcnow()
    stale = (YouTubePost.publish_at.is_not(None), YouTubePost.status.in_((POST_QUEUED, POST_UPLOADING)),
             YouTubePost.updated_at <= now - STALE_AFTER)
    ids = (await db.execute(select(YouTubePost.id).join(CmTarget, CmTarget.youtube_post_id == YouTubePost.id)
                            .where(*stale, YouTubePost.created_at > now - UPLOADING_TIMEOUT))).scalars().all()
    for post_id in ids:
        claimed = (await db.execute(update(YouTubePost).where(YouTubePost.id == post_id, *stale)
                                    .values(status=POST_QUEUED, updated_at=now, upload_run=YouTubePost.upload_run + 1)
                                    .returning(YouTubePost.id)
                                    .execution_options(synchronize_session=False))).first()
        if claimed is None:
            await db.rollback()
            continue
        post = await db.get(YouTubePost, post_id, populate_existing=True)
        remove_tmp(post)
        await db.commit()
        logger.info("YouTube : envoi anticipé du post %s relancé", post_id)
        launch(post_id)


async def poll_pending(db: AsyncSession) -> None:
    now = utcnow()
    posts = (await db.execute(select(YouTubePost).where(YouTubePost.status == POST_PROCESSING))).scalars().all()
    for post in posts:
        if now - post.created_at > PROCESSING_TIMEOUT:
            _fail(post, "timeout", "YouTube n'a pas terminé le traitement de la vidéo dans les 24 h.")
            await db.commit()
            continue
        await poll_post(db, post)


async def cleanup_stale(db: AsyncSession) -> None:
    now = utcnow()
    posts = (await db.execute(select(YouTubePost).where(YouTubePost.status.in_(POST_ACTIVE)))).scalars().all()
    for post in posts:
        if post.status == POST_RECEIVING and now - post.updated_at > RECEIVING_TIMEOUT:
            _fail(post, "upload_abandoned", "Envoi de la vidéo vers Chapote interrompu.")
        elif post.status in (POST_QUEUED, POST_UPLOADING) and now - post.updated_at > UPLOADING_TIMEOUT:
            _fail(post, "upload_interrupted", "Envoi de la vidéo vers YouTube interrompu. Relancez la publication.")
    await db.commit()
    stale = (await db.execute(select(YouTubeAccount).where(
        YouTubeAccount.revoked_at.is_(None), YouTubeAccount.needs_reconnect.is_(True),
        YouTubeAccount.updated_at < now - RECONNECT_GRACE,
    ))).scalars().all()
    for acc in stale:
        yt.clear_tokens(acc)
        acc.revoked_at = now
        acc.needs_reconnect = False
    await db.commit()

    live = {p.tmp_path for p in (await db.execute(
        select(YouTubePost).where(YouTubePost.tmp_path.is_not(None))
    )).scalars().all()}
    for f in tmp_dir().iterdir():
        if str(f) not in live and time.time() - f.stat().st_mtime > 3600:
            f.unlink(missing_ok=True)


async def purge_history(db: AsyncSession) -> None:
    pending = select(CmTarget.youtube_post_id).where(CmTarget.youtube_post_id.is_not(None),
                                                     CmTarget.status.not_in(T_FINAL))
    await db.execute(delete(YouTubePost).where(YouTubePost.created_at < utcnow() - HISTORY_RETENTION,
                                               YouTubePost.id.not_in(pending)))
    # Comptes déconnectés : gardés (liste « Déconnecté », groupes) jusqu'à « Supprimer les données »
    # (services/cm_account_data.py) ; plus de suppression automatique ici.
    await db.commit()


async def tick(db: AsyncSession) -> None:
    for step in (poll_pending, check_accounts, cleanup_stale, purge_history):
        try:
            await step(db)
        except Exception:
            logger.exception("YouTube : tâche planifiée %s en échec", step.__name__)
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
            logger.exception("YouTube : boucle planifiée en échec")
        await asyncio.sleep(TICK_SECONDS)


def start_scheduler() -> None:
    global _scheduler_task
    if yt.is_enabled() and _scheduler_task is None:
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
