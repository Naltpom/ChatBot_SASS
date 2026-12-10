"""Publication reçue depuis l'URL d'un fichier, côté base : le fichier arrive par la tâche de fond de
`cm_post_download`, avec les règles d'un envoi du Composer (POST /posts puis POST /posts/{id}/submit).

- `create_receiving` : publication en réception, cibles en brouillon et état du téléchargement, en une transaction.
- `finish` : fichier vérifié pour chaque compte, renommé à son extension, versé dans le magasin de médias
  (CM_MEDIA_STORE=s3), puis programmation.
- `drop` : publication supprimée avec ses cibles et son état de téléchargement, fichier effacé.
- `drop_orphans` : publications de l'étape Chain en réception dont plus personne n'attend le fichier, supprimées par
  `drop`.
- `start_direct` : téléchargement d'une publication créée par POST /posts avec `media_url` (origine « direct »), fini
  par la tâche elle-même : `finish`, ou publication annulée avec la raison du téléchargement (`cancel_direct`).
- `settle_direct` : ménage des téléchargements directs que leur tâche n'a pas finis (redémarrage) : terminés comme
  par la tâche, ou annulés en `download_failed:timeout` s'ils sont figés ; une fin qui lève est retentée jusqu'à
  `SETTLE_MAX` après le départ, puis la publication est annulée.
"""
from __future__ import annotations

import asyncio
import logging
import os
import uuid
from contextlib import suppress
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Awaitable, Callable, Optional

from fastapi import HTTPException, status
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.models.cm import (
    POST_CANCELLED, POST_KIND_IMAGE, POST_KIND_STORY, POST_KIND_VIDEO, POST_RECEIVING, T_DRAFT, CmPost, CmTarget,
)
from src.models.cm_chain import CmChainRun
from src.models.cm_post_download import ORIGIN_CHAIN, ORIGIN_DIRECT, CmPostDownload
from src.models.user import User
from src.services import cm_post_create
from src.services import cm_post_download
from src.services import cm_post_preview
from src.services import cm_post_store
from src.services import cm_service as cm
from src.services.background import spawn_background
from src.services.cm_post_download import DOWNLOAD_MAX_MIN, STALE
from src.services.cm_post_files import _cancel, _check_file, _final_path, _reject
from src.services.cm_tenant import Tenant

if TYPE_CHECKING:
    from src.services.cm_post_ready import Plan

# Envois en cours par espace, Composer et téléchargements depuis une URL confondus.
MAX_RECEIVING = 3
RECEIVING_BUSY = "Des vidéos sont déjà en cours d'envoi : attendez qu'elles se terminent."
NOT_RECEIVED = "Le fichier n'a pas été entièrement reçu."
# L'étape attend le fichier au plus `DOWNLOAD_MAX_MIN` + `STALE` depuis le départ : un signe de vie plus vieux
# vient d'un transfert arrêté ou fini que seule une reprise due ou en cours peut encore prendre.
ORPHAN_AFTER = timedelta(minutes=DOWNLOAD_MAX_MIN) + STALE
ORPHANS_BATCH = 50
URL_KINDS = (POST_KIND_VIDEO, POST_KIND_IMAGE, POST_KIND_STORY)
URL_MAX = 2000
TIMEOUT = "download_failed:timeout"
UNKNOWN_FAILURE = "download_failed:unreachable"
DOWNLOAD_FAILED = "Fichier non récupéré depuis son adresse ({})."
# Un téléchargement direct borné à `DOWNLOAD_MAX_MIN` : au-delà, avec la marge du signe de vie, sa tâche est perdue.
DIRECT_MAX = timedelta(minutes=DOWNLOAD_MAX_MIN) + STALE
DIRECT_BATCH = 20
# Fin d'un fichier reçu qui lève (magasin de médias, analyse du fichier, programmation) : retentée chaque minute par le
# ménage, puis publication annulée pour libérer sa place de `MAX_RECEIVING`.
SETTLE_MAX = DIRECT_MAX + timedelta(minutes=15)

logger = logging.getLogger(__name__)


class ReceivingBusy(cm_post_create.PostCreateError):
    """`MAX_RECEIVING` publications de l'espace sont déjà en réception : réessayer quand l'une se termine."""

    def __init__(self) -> None:
        super().__init__(status.HTTP_429_TOO_MANY_REQUESTS, RECEIVING_BUSY)


class FileRefused(Exception):
    """Fichier reçu refusé (illisible, ou refusé par une plateforme) : publication annulée, cibles en échec ;
    `message` est celui que le Composer afficherait."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotReceiving(Exception):
    """La publication a été annulée ou supprimée pendant le téléchargement."""


async def receiving_count(db: AsyncSession, tenant: Tenant) -> int:
    return (await db.execute(select(func.count()).select_from(CmPost).where(
        tenant.where(CmPost), CmPost.status == POST_RECEIVING))).scalar() or 0


async def create_receiving(db: AsyncSession, tenant: Tenant, user: User, plan: Plan, kind: str, caption: str, *,
                           run_id: Optional[int], draft: bool = False, ref: Optional[str] = None,
                           rights: Optional[dict] = None, file_name: Optional[str] = None,
                           origin: str = ORIGIN_CHAIN) -> CmPost:
    """Publication RECEIVING de nature `kind` (vidéo, image ou story), déjà vérifiée par `cm_post_ready.plan` ;
    `run_id` : exécution qui attend le fichier (`drop_orphans` supprime la publication sans elle, sauf en origine
    « direct », sans exécution) ; `ref` : celle du plan si absente ; `rights` : `{"rights", "rights_note"}`. Commit
    fait. Lève ReceivingBusy,
    DailyLimit ou StorageFull sans rien avoir écrit ; la taille étant inconnue, la place réservée est celle du plus
    gros fichier accepté."""
    if await receiving_count(db, tenant) >= MAX_RECEIVING:
        raise ReceivingBusy()
    await cm_post_create.check_capacity(db, tenant, cm.max_upload_bytes())
    ref = plan.ref if ref is None else ref
    now = utcnow()
    try:
        post = CmPost(organization_id=tenant.org_id, owner_user_id=tenant.owner_user_id, user_id=user.id,
                      title=plan.title, caption=caption or None, kind=kind,
                      file_name=os.path.basename(file_name or "")[:255] or None, video_size=0, received_bytes=0,
                      media_path=str(cm.media_dir() / f"{uuid.uuid4().hex}.part"), status=POST_RECEIVING, ref=ref,
                      draft_at=now if draft else None, asset_id=await cm_post_create.asset_by_ref(db, tenant, ref),
                      archive_state="pending" if ref and kind == POST_KIND_VIDEO else None, **(rights or {}))
        db.add(post)
        await db.flush()
        for t, options, when in plan.planned:
            db.add(CmTarget(post_id=post.id, platform=t.platform, account_id=t.account_id, scheduled_at=when,
                            options=options, status=T_DRAFT))
        db.add(CmPostDownload(post_id=post.id, run_id=run_id, state="running", started_at=now, heartbeat_at=now,
                              attempts=1, origin=origin))
        await db.commit()
    except BaseException:
        await db.rollback()
        raise
    return post


async def _locked(db: AsyncSession, post_id: int) -> Optional[CmPost]:
    return (await db.execute(select(CmPost).where(CmPost.id == post_id).with_for_update()
                             .execution_options(populate_existing=True))).scalar_one_or_none()


def _detail_message(detail) -> str:
    return detail.get("message", "") if isinstance(detail, dict) else str(detail)


async def _refuse(db: AsyncSession, post: CmPost, message: str) -> FileRefused:
    """Publication annulée comme par le Composer (`_reject`), si ce n'est pas déjà fait."""
    if post.status != POST_CANCELLED:
        try:
            await _reject(db, post, message)
        except HTTPException:
            pass
    return FileRefused(message)


async def finish(db: AsyncSession, tenant: Tenant, user: User, post: CmPost, *,
                 on_done: Optional[Callable[[AsyncSession, CmPost], Awaitable[None]]] = None,
                 ) -> tuple[CmPost, list[CmTarget]]:
    """Fichier entièrement téléchargé (ligne `CmPostDownload` à `done`) : vérifié pour chaque compte, puis
    publication READY et cibles programmées (une heure passée devient maintenant ; un brouillon ne part pas), puis
    miniature en base lancée en tâche de fond dans une session à part, sans l'attendre (jamais d'erreur levée pour
    elle).
    La session ne doit avoir aucune écriture en attente : la publication est relue sous verrou, puis `finish` commite.
    `on_done(db, post)` écrit dans la même transaction, juste avant le commit : s'il lève, rien n'est gardé et le
    fichier reprend son nom de réception. Lève NotReceiving (publication annulée, supprimée, déjà terminée ou
    téléchargement pas fini), ou FileRefused une fois la publication annulée et ses cibles en échec."""
    post = await _locked(db, post.id)
    download = await db.get(CmPostDownload, post.id, with_for_update=True,
                            populate_existing=True) if post is not None else None
    if post is None or post.status != POST_RECEIVING or download is None or download.state != "done":
        await db.rollback()
        raise NotReceiving()
    targets = list((await db.execute(select(CmTarget).where(
        CmTarget.post_id == post.id, CmTarget.status == T_DRAFT))).scalars().all())
    path = post.media_path
    try:
        try:
            size = os.path.getsize(path)
        except (OSError, TypeError):
            raise await _refuse(db, post, NOT_RECEIVED) from None
        try:
            mime, duration = await _check_file(db, post, path, size, post.kind, targets, tenant)
        except HTTPException as e:
            raise await _refuse(db, post, _detail_message(e.detail)) from None
        final = _final_path(path, mime)
        os.replace(path, final)
    except BaseException:
        await db.rollback()
        raise
    post.media_path, post.mime_type = final, mime
    post.video_size = post.received_bytes = size
    post.duration_sec = round(duration, 2) if duration is not None else None
    due = cm_post_create.mark_scheduled(post, targets)
    stored = []
    try:
        if on_done is not None:
            await on_done(db, post)
        stored = await cm_post_store.store_post_files(db, post, source=cm_post_store.SOURCE_URL, user_id=post.user_id)
        await db.commit()
    except BaseException:
        await db.rollback()
        await cm_post_store.undo_store(stored)
        with suppress(OSError):
            os.replace(final, path)
        raise
    cm_post_store.drop_sources(stored)
    await cm_post_create.after_scheduled(db, user, post, due)
    cm_post_preview.refresh_later(db.bind, post.id)
    return post, targets


async def drop(db: AsyncSession, post: CmPost) -> None:
    """Publication supprimée (cibles et état du téléchargement par cascade) et fichier effacé, qu'il soit encore en
    réception ou déjà renommé ; rien si elle est déjà supprimée, ou annulée (elle le reste). La session ne doit avoir
    aucune écriture en attente : la publication est relue sous verrou et ses fichiers sont ceux de la ligne relue.
    Commit à faire par l'appelant."""
    post = await _locked(db, post.id)
    if post is None or post.status == POST_CANCELLED:
        return
    cm.remove_media(post)
    await db.execute(delete(CmPost).where(CmPost.id == post.id))


async def drop_orphans(db: AsyncSession, now: datetime) -> int:
    """Publications en réception avec une ligne de téléchargement d'origine « chain » dont l'exécution est absente ou
    close (ni
    `waiting` ni `running`), ou `waiting` sans reprise due (`resume_at` vide ou à venir) avec un signe de vie de plus
    de `ORPHAN_AFTER` : supprimées par `drop`, qui libère leur place de `MAX_RECEIVING`. Une exécution `running`
    n'est jamais prise par son signe de vie : elle peut être en train de finir l'étape sans verrou sur la
    publication ; restée `running`, elle passe `failed` par le ménage du moteur, puis sa publication est prise par
    son statut. La recherche verrouille les publications : celle que l'étape termine en ce moment est sautée. Commit
    fait ; rend le nombre supprimé."""
    not_due = or_(CmChainRun.resume_at.is_(None), CmChainRun.resume_at > now)
    posts = (await db.execute(
        select(CmPost).join(CmPostDownload, CmPostDownload.post_id == CmPost.id)
        .outerjoin(CmChainRun, CmChainRun.id == CmPostDownload.run_id)
        .where(CmPost.status == POST_RECEIVING, CmPostDownload.origin == ORIGIN_CHAIN,
               or_(CmChainRun.id.is_(None), CmChainRun.status.not_in(("waiting", "running")),
                   and_(CmChainRun.status == "waiting", not_due,
                        CmPostDownload.heartbeat_at < now - ORPHAN_AFTER)))
        .order_by(CmPost.id).limit(ORPHANS_BATCH).with_for_update(of=CmPost, skip_locked=True))).scalars().all()
    for post in posts:
        await drop(db, post)
    await db.commit()
    return len(posts)


async def download_state(db: AsyncSession, post_id: int) -> Optional[dict]:
    """`{state, reason_code}` du téléchargement depuis une URL de la publication, ou None (fichier envoyé)."""
    row = await db.get(CmPostDownload, post_id)
    return {"state": row.state, "reason_code": row.reason_code} if row is not None else None


def start_direct(post_id: int, url: str, kind: str) -> None:
    """Téléchargement d'une publication d'origine « direct » en tâche de fond, fini par `run_direct` (`_settle`)."""
    spawn_background(run_direct(post_id, url, kind),
                     error_label=f"cm : import depuis une adresse de la publication {post_id} en échec")


async def run_direct(post_id: int, url: str, kind: str, *, session_factory: Callable = AsyncSessionLocal,
                     sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
    await cm_post_download.run(post_id, url, cm_post_download.accept_for(kind), 1, session_factory=session_factory,
                               sleep=sleep)
    async with session_factory() as db:
        await _settle(db, post_id, utcnow(), stuck_only=False)


def _stuck(row: CmPostDownload, now: datetime) -> bool:
    return row.state == "running" and (row.heartbeat_at < now - STALE or row.started_at < now - DIRECT_MAX)


async def cancel_direct(db: AsyncSession, post_id: int, reason: str, now: datetime,
                        stuck_only: bool = False) -> bool:
    """Publication d'origine « direct » encore en réception annulée : fichier effacé, cibles en échec avec la raison
    (`fail_reason` = `reason`), ligne de téléchargement `failed` avec cette raison si elle ne l'était pas déjà.
    `stuck_only` : seulement si le téléchargement est toujours figé, jugé sous verrou. Commit fait ; rend True si la
    publication est annulée."""
    post = await _locked(db, post_id)
    row = await db.get(CmPostDownload, post_id, with_for_update=True,
                       populate_existing=True) if post is not None else None
    if post is None or row is None or row.origin != ORIGIN_DIRECT or post.status != POST_RECEIVING \
            or (stuck_only and not _stuck(row, now)):
        await db.rollback()
        return False
    await _cancel(db, post, reason, DOWNLOAD_FAILED.format(reason))
    if row.state != "failed":
        row.state, row.reason_code = "failed", reason
    await db.commit()
    return True


async def _settle(db: AsyncSession, post_id: int, now: datetime, *, stuck_only: bool) -> None:
    """Fin d'un téléchargement direct : fichier reçu, `finish` au nom de la personne qui a créé la publication ;
    échec, `cancel_direct` avec sa raison ; figé (`stuck_only` : seul cas traité pour un téléchargement en cours),
    annulé en `download_failed:timeout`."""
    post = await db.get(CmPost, post_id, populate_existing=True)
    row = await db.get(CmPostDownload, post_id, populate_existing=True) if post is not None else None
    if post is None or row is None or row.origin != ORIGIN_DIRECT or post.status != POST_RECEIVING:
        return
    if row.state == "failed":
        await cancel_direct(db, post_id, row.reason_code or UNKNOWN_FAILURE, now)
    elif row.state == "running":
        if stuck_only:
            await cancel_direct(db, post_id, TIMEOUT, now, stuck_only=True)
    else:
        user = await db.get(User, post.user_id) if post.user_id is not None else None
        if user is None:
            await cancel_direct(db, post_id, UNKNOWN_FAILURE, now)
            return
        with suppress(FileRefused, NotReceiving):
            await finish(db, Tenant(post.organization_id, post.owner_user_id, None), user, post)


async def settle_direct(db: AsyncSession, now: datetime) -> int:
    """Téléchargements directs que leur tâche n'a pas finis depuis `STALE` (arrêtée par un redémarrage entre la fin
    du transfert et la programmation), ou figés : terminés par `_settle`, chacun à part. Une publication qui lève est
    journalisée (type d'exception seul) sans arrêter les suivantes, puis annulée en `download_failed:unreachable` si
    son téléchargement est parti depuis plus de `SETTLE_MAX`. Rend le nombre traité."""
    ids = (await db.execute(
        select(CmPost.id).join(CmPostDownload, CmPostDownload.post_id == CmPost.id)
        .where(CmPost.status == POST_RECEIVING, CmPostDownload.origin == ORIGIN_DIRECT,
               or_(CmPostDownload.heartbeat_at < now - STALE,
                   and_(CmPostDownload.state == "running", CmPostDownload.started_at < now - DIRECT_MAX)))
        .order_by(CmPost.id).limit(DIRECT_BATCH))).scalars().all()
    await db.rollback()
    for post_id in ids:
        try:
            await _settle(db, post_id, now, stuck_only=True)
        except Exception as e:
            await db.rollback()
            logger.error("cm : fin de l'import depuis une adresse de la publication %s en échec (%s)",
                         post_id, type(e).__name__)
            await _give_up(db, post_id, now)
    return len(ids)


async def _give_up(db: AsyncSession, post_id: int, now: datetime) -> None:
    """Publication dont la fin a levé : annulée si son téléchargement est parti depuis plus de `SETTLE_MAX`."""
    try:
        row = await db.get(CmPostDownload, post_id, populate_existing=True)
        if row is not None and row.started_at < now - SETTLE_MAX:
            await cancel_direct(db, post_id, UNKNOWN_FAILURE, now)
        else:
            await db.rollback()
    except Exception as e:
        await db.rollback()
        logger.error("cm : annulation de l'import depuis une adresse de la publication %s en échec (%s)",
                     post_id, type(e).__name__)
