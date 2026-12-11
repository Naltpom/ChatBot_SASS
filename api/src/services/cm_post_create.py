"""Création d'une publication vidéo programmée à partir d'un fichier déjà sur le serveur, avec les règles de
POST /posts + PUT /posts/{id}/parts/{n} + POST /posts/{id}/submit, et pièces partagées avec ces routes.

- `create_video_post` : dans la session de l'appelant ; `create_video_post_detached` : sa propre connexion (moteur
  jetable), pour un processus sans requête.
- Tout est vérifié avant d'écrire (droits, titre, référence libre, comptes et options, quotas par compte, stockage,
  limite par 24 h, place sur le disque, couverture, puis vidéo lue sur sa copie) : un refus ne laisse ni ligne en
  base ni fichier.
- Les refus sont des `PostCreateError` nommées qui portent le statut et le détail que POST /posts renverrait ; le
  routeur les convertit en réponse HTTP.
"""
from __future__ import annotations

import os
import shutil
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Iterator, Optional

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import (
    POST_CANCELLED, POST_KIND_VIDEO, POST_READY, POST_RECEIVING, T_CANCELLED, T_DRAFT, T_SCHEDULED, CmAsset,
    CmPost, CmSource, CmTarget,
)
from src.models.user import User
from src.services import cm_access
from src.services import cm_events
from src.services import cm_jobs
from src.services import cm_journeys
from src.services import cm_post_preview
from src.services import cm_quotas
from src.services import cm_post_store
from src.services import cm_service as cm
from src.services import cm_upload_limits as limits
from src.services import cm_storage
from src.services import cm_tenant
from src.services import platforms
from src.services.cm_post_files import _final_path
from src.services.cm_posts import MAX_TARGETS, _check_daily_posts, _plan_targets
from src.services.video_probe import ProbeError, probe

if TYPE_CHECKING:
    from src.services.cm_tenant import Tenant

TITLE_MAX = 200
CAPTION_MAX = 5000

# Aucune routine ne recrée un clip de Clip Maker : la personne qui l'a retiré du planning doit pouvoir le reprogrammer.
RELEASED_REF_PREFIX = "proto-cut/"


class PostCreateError(Exception):
    """Refus métier : `status`, `detail` (texte, ou dict avec `code` et `message`) et `headers` sont ceux de la
    réponse de POST /posts pour le même refus."""

    def __init__(self, status_code: int, detail: Any, headers: Optional[dict] = None):
        super().__init__(detail)
        self.status = status_code
        self.detail = detail
        self.headers = headers

    @property
    def message(self) -> str:
        return self.detail.get("message", "") if isinstance(self.detail, dict) else str(self.detail)


class AccessRefused(PostCreateError):
    """Espace introuvable, ou pas le droit d'y publier."""


class InvalidPost(PostCreateError):
    """Titre, légende ou nombre de comptes refusé."""


class DuplicateRef(PostCreateError):
    """Une publication active porte déjà la référence : `post_id` est la sienne."""

    def __init__(self, ref: str, post_id: int):
        super().__init__(status.HTTP_409_CONFLICT, {"code": "duplicate_ref", "post_id": post_id, "message":
                                                    f"Une publication active porte déjà la référence « {ref} »."})
        self.post_id = post_id


class TargetRefused(PostCreateError):
    """Compte introuvable ou à reconnecter, options, droits, heure."""


class VideoRefused(PostCreateError):
    """Fichier illisible, trop volumineux, ou refusé par une plateforme (type, durée, taille)."""


class DailyLimit(PostCreateError):
    """Limite de publications créées par 24 h atteinte."""


class QuotaReached(PostCreateError):
    """Quota de publications par 24 h atteint sur un compte cible (services/cm_quotas.py)."""


class StorageFull(PostCreateError):
    """Pas de Drive relié, Drive plein, ou plus de place pour les vidéos programmées sur le serveur."""


class CoverRefused(PostCreateError):
    """Couverture vide, trop lourde, ou ni JPEG ni PNG."""


@contextmanager
def _as(kind: type[PostCreateError]) -> Iterator[None]:
    """Les règles partagées lèvent des HTTPException : refus rendu sous son nom, statut et détail gardés."""
    try:
        yield
    except HTTPException as e:
        raise kind(e.status_code, e.detail, e.headers) from None


@dataclass
class TargetSpec:
    """Une cible : compte par `account_id` ou par nom lisible (`account`, ex. « tiktok:@pseudo »), heure UTC (vide =
    tout de suite), options de la plateforme (mêmes clés que POST /posts)."""
    platform: str
    account_id: Optional[int] = None
    account: Optional[str] = None
    scheduled_at: Optional[datetime] = None
    options: dict[str, Any] = field(default_factory=dict)


async def check_ref_free(db: AsyncSession, tenant: Tenant, ref: str, post_id: Optional[int] = None) -> None:
    """DuplicateRef si une autre publication non annulée porte déjà cette référence avec une cible non annulée ou
    retirée par une personne (`removed_at`) ; une référence `proto-cut/…` (clip de Clip Maker) n'est gardée que par
    une cible non annulée."""
    # Une publication retirée par une personne garde sa référence : la routine ne la recrée pas.
    kept = CmTarget.status != T_CANCELLED
    if not ref.startswith(RELEASED_REF_PREFIX):
        kept = or_(kept, CmTarget.removed_at.is_not(None))
    stmt = (select(CmPost.id).join(CmTarget, CmTarget.post_id == CmPost.id).where(
        tenant.where(CmPost), CmPost.ref == ref, CmPost.status != POST_CANCELLED, kept))
    if post_id is not None:
        stmt = stmt.where(CmPost.id != post_id)
    dup = (await db.execute(stmt.limit(1))).scalar_one_or_none()
    if dup:
        raise DuplicateRef(ref, dup)


async def asset_by_ref(db: AsyncSession, tenant: Tenant, ref: Optional[str]) -> Optional[int]:
    """Vidéo du Drive (infos.json) qui porte cette référence, dans l'espace (ou None)."""
    if not ref:
        return None
    return (await db.execute(select(CmAsset.id).join(CmSource, CmSource.id == CmAsset.source_id).where(
        CmAsset.origin_ref == ref, CmAsset.removed_at.is_(None), CmSource.revoked_at.is_(None),
        tenant.where(CmSource)).limit(1))).scalar_one_or_none()


async def check_capacity(db: AsyncSession, tenant: Tenant, size: int) -> None:
    """Limite de publications créées par 24 h, puis place pour `size` octets dans le dossier des médias."""
    with _as(DailyLimit):
        await _check_daily_posts(db, tenant)
    with _as(StorageFull):
        cm.check_space(size)


def cover_kind(data: bytes) -> str:
    """« jpeg » ou « png » d'une couverture acceptable (8 Mo au plus), sinon CoverRefused."""
    if not data or len(data) > cm.COVER_MAX_BYTES:
        raise CoverRefused(status.HTTP_400_BAD_REQUEST, "Couverture : image JPEG ou PNG de 8 Mo au plus.")
    kind = cm.image_kind(data)
    if kind is None:
        raise CoverRefused(status.HTTP_400_BAD_REQUEST, "Couverture : seules les images JPEG ou PNG sont acceptées.")
    return kind


async def write_cover(db: AsyncSession, post: CmPost, data: bytes, kind: str,
                      user_id: Optional[int] = None) -> list[tuple[str, str]]:
    """Remplace la couverture de la publication (servie à Instagram en `cover_url`) ; celle d'une publication prête
    va tout de suite dans le magasin de médias (CM_MEDIA_STORE=s3). Commit à faire par l'appelant, puis
    `cm_post_store.drop_sources` sur ce qui est rendu."""
    await cm_post_store.release_cover(db, post, "replaced")
    path = str(cm.media_dir() / f"{uuid.uuid4().hex}.{'jpg' if kind == 'jpeg' else 'png'}")
    with open(path, "wb") as f:
        f.write(data)
    os.chmod(path, 0o600)
    post.cover_path = path
    if post.status != POST_READY:
        return []
    return await cm_post_store.store_cover(db, post, source=cm_post_store.SOURCE_COMPOSER, user_id=user_id)


def mark_scheduled(post: CmPost, targets: list[CmTarget]) -> list[int]:
    """Vidéo reçue et vérifiée : publication prête, cibles programmées (une heure passée devient maintenant), sauf
    un brouillon dont rien ne part. Rend les ids des cibles dues ; commit à faire par l'appelant."""
    post.status = POST_READY
    if post.draft_at is not None:
        return []
    now = utcnow()
    due = []
    for t in targets:
        t.status = T_SCHEDULED
        cm_events.emit_target(t, "scheduled")
        if t.scheduled_at <= now:
            t.scheduled_at = now
            due.append(t.id)
    return due


async def after_scheduled(db: AsyncSession, user: User, post: CmPost, due: list[int], *, launch: bool = True) -> None:
    """Après le commit de `mark_scheduled` : étape du parcours d'inscription, puis départ des cibles dues."""
    if post.draft_at is not None:
        return
    await cm_journeys.milestone(db, user, cm_journeys.POST_SCHEDULED)
    if launch:
        for target_id in due:
            cm_jobs.launch(target_id)


def _check_text(title: str, caption: str, targets: list) -> str:
    title = (title or "").strip()
    if not title:
        raise InvalidPost(status.HTTP_400_BAD_REQUEST, "Donnez un titre à la publication.")
    if len(title) > TITLE_MAX:
        raise InvalidPost(status.HTTP_400_BAD_REQUEST, f"Titre : {TITLE_MAX} caractères au plus.")
    if len(caption or "") > CAPTION_MAX:
        raise InvalidPost(status.HTTP_400_BAD_REQUEST, f"Légende : {CAPTION_MAX} caractères au plus.")
    if not targets:
        raise InvalidPost(status.HTTP_400_BAD_REQUEST, "Choisissez au moins un compte.")
    if len(targets) > MAX_TARGETS:
        raise InvalidPost(status.HTTP_400_BAD_REQUEST, f"{MAX_TARGETS} comptes au plus par publication.")
    for t in targets:
        if platforms.find(t.platform) is None:
            raise TargetRefused(status.HTTP_400_BAD_REQUEST, "Plateforme inconnue.")
    return title


def _copy_media(source: str, size: int) -> str:
    """Copie `source` dans le dossier des médias sous un nom à part (`.part`), jamais lisible à moitié par un autre
    processus ; le nom final est donné après lecture du type."""
    part = cm.media_dir() / f"{uuid.uuid4().hex}.part"
    fd = os.open(part, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "wb") as out, open(source, "rb") as src:
            shutil.copyfileobj(src, out, 8 * 1024 * 1024)
            out.flush()
            os.fsync(out.fileno())
    except BaseException:
        cm.unlink_quiet(str(part))
        raise
    if os.path.getsize(part) != size:
        cm.unlink_quiet(str(part))
        raise VideoRefused(status.HTTP_409_CONFLICT, "Le fichier a changé pendant la copie : relancez la publication.")
    return str(part)


async def _check_video(db: AsyncSession, tenant: Tenant, planned: list, path: str, size: int) -> tuple[str, float]:
    """(type MIME, durée) de la vidéo, vérifiée pour chaque compte comme à la validation d'un envoi."""
    try:
        video = probe(path)
    except ProbeError as e:
        raise VideoRefused(status.HTTP_400_BAD_REQUEST, f"Vidéo refusée : {e}.") from None
    for t, options, _ in planned:
        with _as(TargetRefused):
            acc = await cm.get_account(db, tenant, t.platform, t.account_id)
        err = (cm.check_video_for(t.platform, acc, video.mime_type, video.duration_sec, size)
               or platforms.get(t.platform).video_refused(acc, options, video.duration_sec))
        if err:
            raise VideoRefused(status.HTTP_400_BAD_REQUEST, err)
    return video.mime_type, video.duration_sec


async def create_video_post(db: AsyncSession, user: User, source: str, *, title: str, targets: list,
                            caption: str = "", org_id: Optional[int] = None, ref: Optional[str] = None,
                            cover: Optional[str] = None, file_name: Optional[str] = None,
                            rights: Optional[str] = None, rights_note: Optional[str] = None,
                            launch: bool = True, wait_preview: bool = False) -> tuple[CmPost, list[CmTarget]]:
    """Publication vidéo programmée de `user` dans l'espace `org_id` (null = le sien, -N = celui de la personne N),
    à partir du fichier `source` (copié dans le dossier des médias ; `source` reste en place). `targets` : des
    `TargetSpec` (ou tout objet aux mêmes attributs). `cover` : chemin d'une couverture JPEG ou PNG. `ref` : référence
    de l'outil (refusée si déjà prise, rangée dans le Drive de l'espace comme une publication de routine).
    Rend la publication READY et ses cibles SCHEDULED, commit fait ; les cibles dues partent tout de suite si `launch`,
    sinon au prochain passage de la tâche planifiée. Miniature en base faite ensuite dans une session à part, jamais
    d'erreur levée pour elle : en tâche de fond, ou attendue si `wait_preview` (boucle qui va se fermer). Lève une
    PostCreateError sans rien avoir écrit."""
    with _as(AccessRefused):
        tenant = await cm_tenant.tenant(db, user, org_id)
        cm_access.require(tenant, "edit")
    title = _check_text(title, caption, targets)
    try:
        size = os.path.getsize(source)
    except OSError:
        raise VideoRefused(status.HTTP_400_BAD_REQUEST, "Choisissez une vidéo.") from None
    if size <= 0:
        raise VideoRefused(status.HTTP_400_BAD_REQUEST, "Choisissez une vidéo.")
    limit, network = limits.upload_max_bytes([t.platform for t in targets])
    if size > limit:
        raise VideoRefused(413, limits.too_large_message(limit, network))
    ref = (ref or "").strip() or None
    if ref:
        await check_ref_free(db, tenant, ref)
    with _as(TargetRefused):
        planned = await _plan_targets(db, tenant, targets, title, caption, None, None, size, rights)
    with _as(QuotaReached):
        await cm_quotas.check(db, tenant.owner_user_id, POST_KIND_VIDEO,
                              [(t.platform, t.account_id) for t, _, _ in planned])
    owner_id = tenant.owner_user_id                                    # le Drive est celui du propriétaire du tiroir
    owner = await db.get(User, owner_id) if owner_id and owner_id != user.id else None
    with _as(StorageFull):
        await cm_storage.check_create(db, tenant.org_id, tenant.owner_user_id, size,
                                      [(t.platform, t.account_id) for t, _, _ in planned],
                                      owner_name=(owner.name or owner.email) if owner else None)
    await check_capacity(db, tenant, size)
    cover_data = kind = None
    if cover is not None:
        try:
            with open(cover, "rb") as f:
                cover_data = f.read(cm.COVER_MAX_BYTES + 1)
        except OSError:
            cover_data = b""
        kind = cover_kind(cover_data)

    path = _copy_media(source, size)
    try:
        mime, duration = await _check_video(db, tenant, planned, path, size)
        final = _final_path(path, mime)
        os.replace(path, final)
        path = final
    except BaseException:
        cm.unlink_quiet(path)
        raise
    stored: list[tuple[str, str]] = []
    cover_path = None
    try:
        post = CmPost(organization_id=tenant.org_id, owner_user_id=tenant.owner_user_id, user_id=user.id,
                      title=title, caption=caption or None, kind=POST_KIND_VIDEO,
                      file_name=os.path.basename(file_name or source)[:255] or None, video_size=size,
                      received_bytes=size, media_path=path, mime_type=mime,
                      duration_sec=round(duration, 2) if duration is not None else None, status=POST_RECEIVING,
                      ref=ref, rights=rights, rights_note=(rights_note or "").strip() or None,
                      asset_id=await asset_by_ref(db, tenant, ref),
                      # Publication de l'outil : archivée dans le Drive de l'espace (cm_archive).
                      archive_state="pending" if ref else None)
        if cover_data is not None:
            await write_cover(db, post, cover_data, kind)
            cover_path = post.cover_path
        db.add(post)
        await db.flush()
        rows = []
        for t, options, when in planned:
            row = CmTarget(post_id=post.id, platform=t.platform, account_id=t.account_id, scheduled_at=when,
                           options=options, status=T_DRAFT)
            db.add(row)
            rows.append(row)
        await db.flush()
        due = mark_scheduled(post, rows)
        stored = await cm_post_store.store_post_files(db, post, source=cm_post_store.SOURCE_CLIP, user_id=user.id)
        await db.commit()
    except BaseException:
        await db.rollback()
        await cm_post_store.undo_store(stored)
        cm.unlink_quiet(path)
        cm.unlink_quiet(cover_path)
        raise
    cm_post_store.drop_sources(stored)
    await after_scheduled(db, user, post, due, launch=launch)
    if wait_preview:
        await cm_post_preview.refresh_detached(db.bind, post.id)
    else:
        cm_post_preview.refresh_later(db.bind, post.id)
    return post, rows


async def create_video_post_detached(user_id: int, source: str, **kw: Any) -> tuple[CmPost, list[CmTarget]]:
    """`create_video_post` hors requête (processus de travail, `asyncio.run`) : sa propre connexion à la base, fermée
    à la fin. Les cibles dues partent au prochain passage de la tâche planifiée de l'API : une tâche lancée dans une
    boucle qui va se fermer serait coupée en plein envoi ; la miniature est attendue pour la même raison."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)() as db:
            user = await db.get(User, user_id)
            if user is None or not user.is_active:
                raise AccessRefused(status.HTTP_404_NOT_FOUND, "Personne introuvable.")
            return await create_video_post(db, user, source, launch=False, wait_preview=True, **kw)
    finally:
        await engine.dispose()
