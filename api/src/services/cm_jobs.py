import asyncio
import logging
import time
from datetime import timedelta
from typing import Callable, Optional

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.models.cm import (
    POST_KIND_CAROUSEL,
    TEXT_POST_KINDS,
    CmComment,
    POST_CANCELLED,
    POST_READY,
    POST_RECEIVING,
    T_AWAITING_ROUTINE,
    T_CANCELLED,
    T_DISPATCHING,
    T_FAILED,
    T_FINAL,
    T_MANUAL,
    T_PUBLISHING,
    T_ROUTINE_CLAIMED,
    T_SCHEDULED,
    CmAccountStat,
    CmExportDay,
    CmPost,
    CmTarget,
    CmVideo,
    IgDeletionRequest,
)
from src.models.cm_media import CmMediaObject
from src.services import account_purge
from src.services import cm_ai_connections
from src.cm.apps.content.archive import service as cm_archive
from src.cm.apps import registry as cm_registry
from src.cm.apps.admin.changelog import diffusion as cm_diffusion
from src.services import cm_events
from src.cm.apps.community.inbox import service as cm_inbox
from src.cm.apps.community.keywords import service as cm_keywords
from src.cm.core import launch as launch_service
from src.cm.core import launch_reminders
from src.cm.apps.admin.legal import service as cm_legal
from src.cm.apps.content.library import service as cm_library
from src.services import cm_media_quota
from src.services import cm_media_store as store
from src.services import cm_platform_access
from src.services import cm_provisional
from src.cm.core import push as cm_push
from src.cm.apps.content.posts import receive as cm_post_receive
from src.cm.apps.content.posts import store as cm_post_store
from src.services import cm_service as cm
from src.cm.apps.content.targets import state as cm_target_state
from src.cm.core import temp_storage as cm_temp_storage
from src.services import cm_waitlist_purge
from src.services import signup_signals
from src.services import db_backups
from src.cm import platforms
from src.services import twitch_service
from src.services import youtube_captions
from src.cm.platforms import base as _platform_base
# Repli TikTok (option fallback_draft) : constantes de l'adaptateur TikTok, ré-exportées (mêmes objets).
from src.cm.platforms.tiktok import DRAFT_FALLBACK_NOTICE, DRAFT_FALLBACK_REASONS  # noqa: F401
from src.services.background import spawn_background
from src.services.rate_limit import SingleUseTokens

logger = logging.getLogger(__name__)

TICK_SECONDS = 60
# Envois à l'heure : boucle à part, calée sur l'horloge (:00, :15, :30, :45), que les tâches lentes du tick ne
# retardent pas. Envois simultanés : un envoi ne tient de connexion qu'entre deux appels aux plateformes ; dans l'API,
# peu, le pool SQLAlchemy (5 + 10) servant aussi les requêtes ; le worker a sa réserve (configure_dispatch).
DISPATCH_SECONDS = 15
DISPATCH_CONCURRENCY = 6
DISPATCH_BATCH = 200
SYNC_BATCH = 10
MAX_ATTEMPTS = 3
DISPATCHING_TIMEOUT = timedelta(minutes=30)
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
# Verrou Postgres (de session) tenu pendant tout un passage : un seul passage à la fois, tous workers confondus,
# même s'il dure plus que DISPATCH_SECONDS ; libéré avec la connexion si le worker tombe.
DISPATCH_LOCK_KEY = 0x636D_6469  # « cmdi »
# Relecture des dossiers Drive : boucle à part, plusieurs minutes pour une grosse bibliothèque, qui bloquerait sinon
# le suivi des publications et les relevés du tick.
LIBRARY_SECONDS = 60
LIBRARY_LOCK_KEY = 0x636D_6C69  # « cmli »
_scheduler_task: Optional[asyncio.Task] = None
_dispatch_task: Optional[asyncio.Task] = None
_library_task: Optional[asyncio.Task] = None
_dispatch_sessions: Callable = AsyncSessionLocal


# Fin d'une cible : MÊMES fonctions que cm_target_state (adaptateurs et tests les lisent ici).
fail_target = cm_target_state.fail_target
_record_published = cm_target_state.record_published

# Exceptions d'envoi : MÊMES objets que celles levées par les adaptateurs (dispatch_target les attrape).
_Fail = _platform_base.Fail
_Retry = _platform_base.Retry
_Later = _platform_base.Later
_meta_fail = _platform_base.meta_fail


def _tenant_of_post(post: CmPost):
    from src.cm.core.tenant import Tenant
    return Tenant(post.organization_id, post.owner_user_id, None)


# --------------------------------------------------------------------------
# Envoi d'une cible
# --------------------------------------------------------------------------

# Envoi propre à chaque plateforme : `dispatch` de son adaptateur (plateforme inconnue : KeyError, attrapée par
# dispatch_target -> internal_error).
_DISPATCH = {a.name: a.dispatch for a in platforms.ALL}


async def claim(db: AsyncSession, target_id: int) -> bool:
    """Prise en charge atomique d'une cible arrivée à son heure."""
    res = await db.execute(
        update(CmTarget).where(CmTarget.id == target_id, CmTarget.status == T_SCHEDULED,
                               CmTarget.scheduled_at <= utcnow())
        .values(status=T_DISPATCHING, attempts=CmTarget.attempts + 1, updated_at=utcnow())
    )
    await db.commit()
    return res.rowcount == 1


async def _too_late(db: AsyncSession, t: CmTarget) -> bool:
    """Départ arrêté trop tard : la plateforme a déjà la publication et la sortira (adaptateur
    `departure_too_late`). La cible part quand même, avec la notice de la plateforme, et suit cette sortie."""
    a = platforms.find(t.platform)
    notice = await a.departure_too_late(db, t) if a is not None else None
    if notice:
        t.notice = notice
    return bool(notice)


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
        if refusal and not await _too_late(db, t):
            raise _Fail("signup_unfinished", refusal)
        missing = await cm_platform_access.departure_refusal(db, t, post)
        if missing and not await _too_late(db, t):
            await cm_platform_access.pause_at_departure(db, t, missing)
            return
        # Publication programmée coupée pour cette plateforme (Administration → Diffusion) : rien n'est envoyé, la
        # personne est prévenue (cm_push, type manual_due) et publie elle-même. Vidéo de la bibliothèque pas
        # téléchargée : la notification n'attend pas le Drive ; seule sa disponibilité est vérifiée.
        manual = not await cm_diffusion.is_scheduled(db, t.platform) and not await _too_late(db, t)
        adapter = platforms.find(t.platform)
        if post.kind in TEXT_POST_KINDS or (adapter is not None and await adapter.sent_ahead(db, t)):
            pass                                   # rien à télécharger, ou la plateforme a déjà la vidéo
        elif post.kind == POST_KIND_CAROUSEL:
            if not cm.item_paths(post) or not all(cm.has_file(p) for p in cm.item_paths(post)):
                raise _Fail("media_missing", "Les fichiers du carrousel ne sont plus disponibles : recréez la publication.")
        elif not cm.has_file(post.media_path) and manual:
            refused = await cm_library.media_refusal(db, post)
            if refused is not None:
                raise _Fail(refused.code, refused.message)
        elif not cm.has_file(post.media_path):
            # Vidéo de la bibliothèque : téléchargée depuis le Drive maintenant (une fois par publication).
            try:
                post = await cm_library.ensure_media(db, post.id)
            except cm_library.MediaError as e:
                raise _Fail(e.code, e.message)
            t = await db.get(CmTarget, target_id)
            err = (cm.check_video_for(t.platform, None, post.mime_type, post.duration_sec or 0, post.video_size)
                   or (adapter.video_refused(None, t.options, post.duration_sec) if adapter else None))
            if err:
                raise _Fail("invalid_video", err)
        if manual:
            t.status = T_MANUAL
            t.attempts = max(0, (t.attempts or 1) - 1)
            t.notice = cm_diffusion.manual_notice(t.platform)
            await db.commit()
            return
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
            acc = await db.get(platforms.get(e.reconnect[0]).model, e.reconnect[1])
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


async def dispatch_due(db: AsyncSession, session_factory: Optional[Callable] = None) -> list[int]:
    seen: set[int] = set()
    sem = asyncio.Semaphore(DISPATCH_CONCURRENCY)

    async def chain(ids: list[int]) -> None:
        async with sem:
            for target_id in ids:
                try:
                    await run_dispatch(target_id, session_factory)
                except Exception:
                    # Erreur hors de dispatch_target (prise en charge, pool de connexions) : la cible reste due.
                    logger.exception("cm : envoi de la cible %s en échec", target_id)

    while True:
        rows = (await db.execute(
            select(CmTarget.id, CmTarget.platform, CmTarget.account_id, CmPost.organization_id, CmPost.owner_user_id)
            .join(CmPost, CmPost.id == CmTarget.post_id)
            .where(CmTarget.status == T_SCHEDULED, CmTarget.scheduled_at <= utcnow(), CmTarget.id.not_in(seen or [0]))
            .order_by(CmTarget.scheduled_at, CmTarget.id).limit(DISPATCH_BATCH)
        )).all()
        if not rows:
            return list(seen)
        seen.update(r.id for r in rows)
        if session_factory is None:
            for r in rows:
                await dispatch_target(db, r.id)
            continue
        await db.rollback()
        groups: dict[tuple, list[int]] = {}
        for r in rows:
            a = platforms.find(r.platform)
            owner = (r.organization_id, r.owner_user_id) if a is not None and a.limits_active_posts else r.account_id
            groups.setdefault((r.platform, owner), []).append(r.id)
        await asyncio.gather(*(chain(ids) for ids in groups.values()))


# --------------------------------------------------------------------------
# Suivi
# --------------------------------------------------------------------------

async def follow_target(db: AsyncSession, t: CmTarget) -> None:
    post = await db.get(CmPost, t.post_id)
    now = utcnow()
    # Suivi propre à la plateforme (adaptateur, sans commit) ; plateforme inconnue : rien, commit quand même.
    a = platforms.find(t.platform)
    if a is not None:
        await a.follow(db, t, post, now)
    await db.commit()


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
    for a in platforms.ALL:
        platform, model = a.name, a.model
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
            if not a.stats_sync_eligible(acc):        # Instagram « routine », TikTok sans statistiques autorisées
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
    """Jetons longue durée arrivant à échéance, plateforme par plateforme dans l'ordre du registre (Instagram puis
    Threads, jeton de 60 jours ; les autres ne font rien : jetons rafraîchis à l'usage ou sans expiration)."""
    for a in platforms.ALL:
        await a.refresh_tokens_due(db)


async def cleanup(db: AsyncSession) -> None:
    now = utcnow()
    # Envoi de vidéo abandonné.
    stale = (await db.execute(
        select(CmPost).where(CmPost.status == POST_RECEIVING, CmPost.updated_at < now - RECEIVING_TIMEOUT)
    )).scalars().all()
    for post in stale:
        post.status = POST_CANCELLED
        await cm_post_store.release_media(db, post, "cancelled")
        await db.execute(update(CmTarget).where(CmTarget.post_id == post.id).values(status=T_CANCELLED))
    await db.commit()

    # Vidéos dont toutes les publications sont terminées.
    posts = (await db.execute(
        select(CmPost).where((CmPost.media_path.is_not(None)) | (CmPost.items.is_not(None)),
                             CmPost.status.in_((POST_READY, POST_CANCELLED)))
        .with_for_update(skip_locked=True)   # un ajout de cible en cours (POST /posts/{id}/targets) garde la vidéo
    )).scalars().all()
    drives: dict[tuple, bool] = {}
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
        if await cm_archive.adopt(db, post, targets):   # publiée sans référence : archivée aussi (gardée d'ici là)
            continue
        if cm_archive.keep_media(post):       # pas encore archivée dans le Drive
            continue
        if cm_temp_storage.in_area(post.media_path):   # publication de test d'un compte provisoire : la vidéo
            continue                                   # part dans le Drive à la finalisation, ou au ménage
        if await _only_copy_in_store(db, post, drives):
            continue
        await cm_post_store.release_media(db, post, "done")
    await db.commit()

    # Fichiers orphelins.
    # Vidéos ET couvertures encore rattachées à une publication : une couverture envoyée la veille au soir
    # (routines) doit survivre jusqu'à l'heure de publication, sinon Instagram prend une image de la vidéo.
    # Sous-titres YouTube : effacés avec la vidéo du post, sauf ceux pas encore envoyés à une vidéo publiée.
    live = {p for p in (await db.execute(select(CmPost.media_path).where(CmPost.media_path.is_not(None)))).scalars()}
    live |= await youtube_captions.live_paths(db)
    live |= {p for p in (await db.execute(select(CmPost.cover_path).where(CmPost.cover_path.is_not(None)))).scalars()}
    for items in (await db.execute(select(CmPost.items).where(CmPost.items.is_not(None)))).scalars():
        live |= {str(it["path"]) for it in (items or []) if isinstance(it, dict) and it.get("path")}
    for f in cm.media_dir().iterdir():
        # Sous-dossiers (zone temporaire des parcours : cm_temp_storage, ménage à part) : laissés tels quels.
        if f.is_file() and str(f) not in live and time.time() - f.stat().st_mtime > 3600:
            f.unlink(missing_ok=True)

    # Données des comptes déconnectés des plateformes qui l'exigent, et des comptes qui n'existent plus.
    for a in platforms.ALL:
        platform, model = a.name, a.model
        if a.purges_data_on_disconnect:
            gone = select(model.id).where(model.revoked_at.is_not(None))
            await db.execute(delete(CmVideo).where(CmVideo.platform == platform, CmVideo.account_id.in_(gone)))
            await db.execute(delete(CmComment).where(CmComment.platform == platform, CmComment.account_id.in_(gone)))
            await db.execute(delete(CmAccountStat).where(CmAccountStat.platform == platform,
                                                         CmAccountStat.account_id.in_(gone)))
            await db.execute(delete(CmExportDay).where(CmExportDay.platform == platform,
                                                       CmExportDay.account_id.in_(gone)))
        alive = select(model.id)
        await db.execute(delete(CmVideo).where(CmVideo.platform == platform, CmVideo.account_id.not_in(alive)))
        await db.execute(delete(CmComment).where(CmComment.platform == platform, CmComment.account_id.not_in(alive)))
        await db.execute(delete(CmAccountStat).where(CmAccountStat.platform == platform,
                                                     CmAccountStat.account_id.not_in(alive)))
        await db.execute(delete(CmExportDay).where(CmExportDay.platform == platform,
                                                   CmExportDay.account_id.not_in(alive)))
    # Demandes de suppression Meta : données effacées par le rappel lui-même, terminées au premier ménage.
    await db.execute(update(IgDeletionRequest).where(IgDeletionRequest.status == "received",
                                                   IgDeletionRequest.created_at <= now)
                     .values(status="done", completed_at=now))
    # Commentaires relevés il y a plus de 12 mois (pages de confidentialité).
    await db.execute(delete(CmComment).where(CmComment.created_at < now - timedelta(days=365)))
    # Publications de plus de 12 mois : objets du magasin rendus (registre, journal, quota) avant la suppression.
    await _release_history(db, now - HISTORY_RETENTION)
    await db.execute(delete(CmPost).where(CmPost.created_at < now - HISTORY_RETENTION,
                                          CmPost.media_path.is_(None)))
    # Assistant Chapote CM : conversations « mes données » au-delà de la durée de conservation.
    from src.cm.apps.espace.assistant import service as cm_assistant
    await cm_assistant.purge_expired(db)
    await db.commit()


async def direct_downloads(db: AsyncSession) -> None:
    await cm_post_receive.settle_direct(db, utcnow())


async def _release_history(db: AsyncSession, before) -> None:
    live = select(CmMediaObject.post_id).where(CmMediaObject.post_id.is_not(None), CmMediaObject.deleted_at.is_(None))
    posts = (await db.execute(select(CmPost).where(CmPost.created_at < before, CmPost.id.in_(live)))).scalars().all()
    for post in posts:
        await cm_post_store.release_media(db, post, "history")


async def _only_copy_in_store(db: AsyncSession, post: CmPost, drives: dict) -> bool:
    """Fichier dans le magasin d'un tiroir sans Drive : c'est la seule copie, gardée jusqu'à sa rotation."""
    if not any(store.is_stored(p) for p in (post.media_path, post.cover_path, *cm.item_paths(post))):
        return False
    drawer = (post.organization_id, post.owner_user_id)
    if drawer not in drives:
        drives[drawer] = bool(await cm_archive.links_of(db, *drawer))
    return not drives[drawer]


HOUSEKEEPING_EVERY = 3600.0
_housekeeping_at = 0.0


async def housekeeping(db: AsyncSession) -> None:
    global _housekeeping_at
    if time.time() - _housekeeping_at < HOUSEKEEPING_EVERY:
        return
    _housekeeping_at = time.time()
    from src.services import auth_sessions
    from src.cm.core import push as cm_push
    await auth_sessions.purge_expired(db)
    await cm_push.purge(db)
    # « Supprimer les données » : copies masquées arrivées au bout de la durée légale.
    from src.cm.core import account_data as cm_account_data
    await cm_account_data.purge_expired(db)
    # Relevés datés des vidéos (prévisions, cm/apps/content/stats/predictions.py) au-delà de leur durée de conservation.
    from src.cm.apps.content.stats import predictions as cm_predictions
    await cm_predictions.purge(db)
    await cm_events.purge(db)
    await signup_signals.purge(db)
    await cm_ai_connections.APP.purge_unused_clients(db)
    await db.commit()
    try:
        await db_backups.watch(db)
    except Exception as e:  # noqa: BLE001 — les purges passent quand même ; message SQL non loggé
        logger.error("sauvegardes : surveillance en échec (%s)", type(e).__name__)
        await db.rollback()
    await cm_media_quota.housekeeping(db)
    # Un seul budget pour les deux purges. Liste d'attente d'abord : account_purge reprend dans le même passage un
    # compte qu'elle a fermé sans pouvoir le purger.
    deadline = time.monotonic() + account_purge.PASS_BUDGET_SECONDS
    try:
        await cm_waitlist_purge.purge_due(
            db, budget=min(cm_waitlist_purge.PASS_BUDGET_SECONDS, max(0.0, deadline - time.monotonic())))
    except Exception as e:  # noqa: BLE001 — la purge des comptes fermés passe quand même ; message SQL non loggé
        logger.error("cm : purge de la liste d'attente en échec (%s)", type(e).__name__)
        await db.rollback()
    await account_purge.purge_due(db, budget=max(0.0, deadline - time.monotonic()))


async def waitlist_reminders(db: AsyncSession) -> None:
    for step in (launch_reminders.remind_due, launch_service.send_tickets_due, cm_waitlist_purge.confirm_reminders_due,
                 launch_reminders.notify_admins_due):
        try:
            await step(db)
        except Exception:
            logger.exception("cm : liste d'attente, %s en échec", step.__name__)
            await db.rollback()


async def upload_ahead(db: AsyncSession) -> None:
    """Envois avant l'heure de sortie, plateforme par plateforme : l'échec de l'une n'arrête pas les autres."""
    now = utcnow()
    for a in platforms.ALL:
        try:
            await a.upload_ahead(db, now)
        except Exception:
            logger.exception("cm : envoi anticipé %s en échec", a.name)
            await db.rollback()


SLOW_TICK_SECONDS = 30


async def tick(db: AsyncSession) -> None:
    durations: list[tuple[str, float]] = []
    for step in (follow_pending, upload_ahead, refresh_instagram_tokens, sync_due, cleanup,
                 direct_downloads, cm_library.organize_published,
                 cm_inbox.sync_due, cm_keywords.auto_due,
                 cm_archive.launch_due, cm_legal.send_due, cm_provisional.purge_expired, waitlist_reminders,
                 *cm_registry.jobs(), twitch_service.validate_due, housekeeping):
        started = time.monotonic()
        try:
            await step(db)
        except Exception:
            logger.exception("cm : tâche planifiée %s en échec", step.__name__)
            await db.rollback()
        durations.append((step.__name__, time.monotonic() - started))
    total = sum(d for _, d in durations)
    slowest = ", ".join(f"{name} {d:.1f} s" for name, d in sorted(durations, key=lambda x: -x[1])[:5] if d >= 1)
    log = logger.warning if total >= SLOW_TICK_SECONDS else logger.info
    log("cm : tick en %.1f s%s", total, f" ({slowest})" if slowest else "")


def _until_next(period: int) -> float:
    """Secondes jusqu'au prochain multiple de `period` (heure murale), un peu après pour qu'une cible programmée
    pile à ce moment soit déjà due."""
    return period - time.time() % period + 0.2


async def scheduler_loop() -> None:
    while True:
        await asyncio.sleep(_until_next(TICK_SECONDS))
        try:
            if await _tick_lock.claim(str(int(time.time() // TICK_SECONDS))):
                async with AsyncSessionLocal() as db:
                    await tick(db)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("cm : boucle planifiée en échec")


async def dispatch_pass(session_factory: Callable = AsyncSessionLocal) -> list[int]:
    """Un passage d'envoi, s'il n'y en a pas déjà un en cours, puis les notifications des cibles traitées (à publier
    à la main, échec, publiée) tout de suite, sans attendre le passage suivant de cm_push."""
    async with session_factory() as lock_db:
        conn = await lock_db.connection()
        if not (await conn.execute(select(func.pg_try_advisory_lock(DISPATCH_LOCK_KEY)))).scalar():
            return []
        try:
            async with session_factory() as db:
                done = await dispatch_due(db, session_factory)
            if done:
                async with session_factory() as db:
                    await cm_push.notify_targets(db, done)
        finally:
            await conn.execute(select(func.pg_advisory_unlock(DISPATCH_LOCK_KEY)))
    return done


async def library_pass(session_factory: Callable = AsyncSessionLocal) -> None:
    async with session_factory() as lock_db:
        conn = await lock_db.connection()
        if not (await conn.execute(select(func.pg_try_advisory_lock(LIBRARY_LOCK_KEY)))).scalar():
            return
        try:
            for step in (cm_library.detect_shared, cm_library.scan_due):
                async with session_factory() as db:
                    try:
                        await step(db)
                    except Exception:
                        logger.exception("cm : tâche de la bibliothèque %s en échec", step.__name__)
        finally:
            await conn.execute(select(func.pg_advisory_unlock(LIBRARY_LOCK_KEY)))


async def library_loop() -> None:
    while True:
        await asyncio.sleep(_until_next(LIBRARY_SECONDS))
        try:
            await library_pass()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("cm : boucle de la bibliothèque en échec")


def configure_dispatch(concurrency: int, session_factory: Callable) -> None:
    """Worker (src/worker.py) : envois simultanés de `dispatch_loop` et réserve de connexions qui leur est propre."""
    global DISPATCH_CONCURRENCY, _dispatch_sessions
    DISPATCH_CONCURRENCY, _dispatch_sessions = concurrency, session_factory


async def dispatch_loop() -> None:
    while True:
        await asyncio.sleep(_until_next(DISPATCH_SECONDS))
        try:
            await dispatch_pass(_dispatch_sessions)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("cm : boucle d'envoi en échec")


def start_scheduler() -> None:
    global _scheduler_task, _dispatch_task, _library_task
    if _scheduler_task is None:
        _scheduler_task = asyncio.create_task(scheduler_loop())
    if _dispatch_task is None:
        _dispatch_task = asyncio.create_task(dispatch_loop())
    if _library_task is None:
        _library_task = asyncio.create_task(library_loop())


async def stop_scheduler() -> None:
    global _scheduler_task, _dispatch_task, _library_task
    for task in (_scheduler_task, _dispatch_task, _library_task):
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
    _scheduler_task = _dispatch_task = _library_task = None
