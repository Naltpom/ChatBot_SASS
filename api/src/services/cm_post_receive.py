"""Publication reçue depuis l'URL d'un fichier, côté base : le fichier arrive par la tâche de fond de
`cm_post_download`, avec les règles d'un envoi du Composer (POST /posts puis POST /posts/{id}/submit).

- `create_receiving` : publication en réception, cibles en brouillon et état du téléchargement, en une transaction.
- `finish` : fichier vérifié pour chaque compte, renommé à son extension, versé dans le magasin de médias
  (CM_MEDIA_STORE=s3), puis programmation.
- `drop` : publication supprimée avec ses cibles et son état de téléchargement, fichier effacé.
- `drop_orphans` : publications en réception dont plus personne n'attend le fichier, supprimées par `drop`.
"""
from __future__ import annotations

import os
import uuid
from contextlib import suppress
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Awaitable, Callable, Optional

from fastapi import HTTPException, status
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import POST_CANCELLED, POST_KIND_VIDEO, POST_RECEIVING, T_DRAFT, CmPost, CmTarget
from src.models.cm_chain import CmChainRun
from src.models.cm_post_download import CmPostDownload
from src.models.user import User
from src.services import cm_post_create
from src.services import cm_post_preview
from src.services import cm_post_store
from src.services import cm_service as cm
from src.services.cm_post_download import DOWNLOAD_MAX_MIN, STALE
from src.services.cm_post_files import _check_file, _final_path, _reject

if TYPE_CHECKING:
    from src.services.cm_post_ready import Plan
    from src.services.cm_tenant import Tenant

# Envois en cours par espace, Composer et téléchargements depuis une URL confondus.
MAX_RECEIVING = 3
RECEIVING_BUSY = "Des vidéos sont déjà en cours d'envoi : attendez qu'elles se terminent."
NOT_RECEIVED = "Le fichier n'a pas été entièrement reçu."
# L'étape attend le fichier au plus `DOWNLOAD_MAX_MIN` + `STALE` depuis le départ : un signe de vie plus vieux
# vient d'un transfert arrêté ou fini que seule une reprise due ou en cours peut encore prendre.
ORPHAN_AFTER = timedelta(minutes=DOWNLOAD_MAX_MIN) + STALE
ORPHANS_BATCH = 50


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
                           rights: Optional[dict] = None, file_name: Optional[str] = None) -> CmPost:
    """Publication RECEIVING de nature `kind` (vidéo, image ou story), déjà vérifiée par `cm_post_ready.plan` ;
    `run_id` : exécution qui attend le fichier (`drop_orphans` supprime la publication sans elle) ; `ref` : celle du
    plan si absente ; `rights` : `{"rights", "rights_note"}`. Commit fait. Lève ReceivingBusy,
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
                              attempts=1))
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
    """Publications en réception avec une ligne de téléchargement dont l'exécution est absente ou close (ni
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
        .where(CmPost.status == POST_RECEIVING,
               or_(CmChainRun.id.is_(None), CmChainRun.status.not_in(("waiting", "running")),
                   and_(CmChainRun.status == "waiting", not_due,
                        CmPostDownload.heartbeat_at < now - ORPHAN_AFTER)))
        .order_by(CmPost.id).limit(ORPHANS_BATCH).with_for_update(of=CmPost, skip_locked=True))).scalars().all()
    for post in posts:
        await drop(db, post)
    await db.commit()
    return len(posts)
