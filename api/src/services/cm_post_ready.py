"""Publication prête tout de suite, sans fichier à envoyer : vidéo de la bibliothèque (Drive) ou texte (Threads,
Facebook ; sondage, texte long et fil sur Threads), avec les règles de POST /posts.

- `library_asset` : vidéo de la bibliothèque de l'espace, encore dans son dossier Drive.
- `plan` : nature, taille, titre, référence libre, comptes et options, version d'essai, stockage ; rien n'est écrit.
- `verify` : `library_asset` et `plan`, puis la limite par 24 h, pour un essai à blanc.
- `create_from_library` / `create_text` : publication READY et ses cibles, commit fait ; rendent `(post, targets)`.
L'espace est déjà résolu et le droit d'édition vérifié par l'appelant. Les refus sont des HTTPException au statut
et au détail de POST /posts.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import (
    POST_KIND_TEXT, POST_KIND_VIDEO, POST_READY, T_DRAFT, T_SCHEDULED, TEXT_POST_KINDS, CmAsset, CmPost, CmProposal,
    CmSource, CmTarget,
)
from src.models.user import User
from src.services import cm_access
from src.services import cm_events
from src.services import cm_features
from src.services import cm_jobs
from src.services import cm_journeys
from src.services import cm_post_create
from src.services import cm_quotas
from src.services import cm_upload_limits as limits
from src.services import cm_storage
from src.services.cm_posts import _check_daily_posts, _check_variant, _plan_targets

if TYPE_CHECKING:
    from src.services.cm_tenant import Tenant


@dataclass
class Plan:
    """Ce qui a été vérifié : titre nettoyé, référence (ou None), cibles prévues `(compte, options, heure)` de
    `_plan_targets`, vidéo de la bibliothèque (ou None pour un texte)."""
    title: str
    ref: Optional[str]
    planned: list
    asset: Optional[CmAsset] = None


async def library_asset(db: AsyncSession, tenant: Tenant, asset_id: int) -> CmAsset:
    """Vidéo de la bibliothèque de l'espace : 404 si elle est inconnue, d'un autre espace, d'un groupe interdit ou
    d'un dossier délié ; 409 si elle n'est plus dans le dossier Drive."""
    row = (await db.execute(select(CmAsset, CmSource).join(CmSource, CmSource.id == CmAsset.source_id)
                            .where(CmAsset.id == asset_id))).first()
    if row is None or row[1].revoked_at is not None or not cm_access._same_tenant(row[1], tenant) \
            or not cm_access.group_allowed(tenant, row[1].group_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vidéo introuvable dans la bibliothèque.")
    if row[0].removed_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette vidéo n'est plus dans le dossier Drive.")
    return row[0]


async def check_ref_free(db: AsyncSession, tenant: Tenant, ref: str, post_id: Optional[int] = None) -> None:
    """409 duplicate_ref avec le `post_id` de la publication qui porte déjà la référence, hors `post_id`."""
    try:
        await cm_post_create.check_ref_free(db, tenant, ref, post_id)
    except cm_post_create.PostCreateError as e:
        raise HTTPException(e.status, e.detail, headers=e.headers) from None


async def plan(db: AsyncSession, tenant: Tenant, user: User, *, title: str, caption: str, targets: list,
               kind: str = POST_KIND_VIDEO, asset: Optional[CmAsset] = None, size: int = 0,
               ref: Optional[str] = None, rights: Optional[str] = None, item_count: Optional[int] = None,
               variant_of: Optional[int] = None, consent: Optional[list[int]] = None,
               owner_only: bool = False, upload: str = limits.UPLOAD_API) -> Plan:
    """Contrôles communs de POST /posts, dans son ordre, sans rien écrire. `size` : octets annoncés d'un fichier à
    envoyer (ignoré pour une vidéo de la bibliothèque, qui a sa taille, et pour un texte) ; `rights` : public_domain,
    protected ou unknown ; `item_count` : éléments d'un carrousel. Nature ouverte pour `user` et quotas des comptes
    (cm_quotas) compris. `consent` et `owner_only` : rotation au dépôt (cm_media_quota.check_deposit). `upload` :
    mode d'envoi du fichier (limits.UPLOAD_API ou limits.UPLOAD_DIRECT), qui fixe le plafond de taille."""
    await cm_quotas.require_kind(db, user, kind)
    if asset is not None and kind != POST_KIND_VIDEO:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Une vidéo de la bibliothèque se publie en vidéo.")
    if kind in TEXT_POST_KINDS:
        size = 0
    if asset is not None:
        size = asset.size or 0
    limit, network = limits.upload_max_bytes([t.platform for t in targets], kind, upload)
    if size > limit:
        raise HTTPException(413, limits.too_large_message(limit, network))
    title = title.strip()
    if not title:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Donnez un titre à la publication.")
    ref = (ref or "").strip() or None
    if ref:
        await check_ref_free(db, tenant, ref)
    planned = await _plan_targets(db, tenant, targets, title, caption,
                                  asset.mime_type if asset else None, asset.duration_sec if asset else None, size,
                                  rights, kind, item_count)
    await cm_quotas.check(db, tenant.owner_user_id, kind, [(t.platform, t.account_id) for t, _, _ in planned])
    if variant_of is not None:
        await _check_variant(db, tenant, variant_of, planned,
                             illimite=await cm_features.has(db, user, "ig_trials_unlimited"))
    await cm_storage.check_create(db, tenant.org_id, tenant.owner_user_id, 0 if asset else size,
                                  consent=consent, owner_only=owner_only)
    return Plan(title, ref, planned, asset)


async def verify(db: AsyncSession, tenant: Tenant, user: User, *, title: str, caption: str, targets: list,
                 asset_id: Optional[int] = None, ref: Optional[str] = None, rights: Optional[str] = None,
                 variant_of: Optional[int] = None, kind: Optional[str] = None) -> Plan:
    """Essai à blanc d'une création : vidéo de la bibliothèque `asset_id`, sinon publication texte. Mêmes refus que
    `create_from_library` ou `create_text`, limite par 24 h comprise ; rien n'est écrit. `kind` : nature contrôlée
    par `plan` ; sans elle, vidéo pour la bibliothèque et texte sinon."""
    asset = await library_asset(db, tenant, asset_id) if asset_id is not None else None
    if kind is None:
        kind = POST_KIND_VIDEO if asset is not None else POST_KIND_TEXT
    ready = await plan(db, tenant, user, title=title, caption=caption, targets=targets, kind=kind, asset=asset,
                       ref=ref, rights=rights, variant_of=variant_of)
    await _check_daily_posts(db, tenant)
    return ready


def _add_targets(db: AsyncSession, post: CmPost, planned: list, now: datetime, draft: bool) -> list[CmTarget]:
    """Une heure passée devient maintenant ; un brouillon garde ses cibles DRAFT et n'émet rien."""
    targets = []
    for t, options, when in planned:
        row = CmTarget(post_id=post.id, platform=t.platform, account_id=t.account_id, scheduled_at=max(when, now),
                       options=options, status=T_DRAFT if draft else T_SCHEDULED)
        db.add(row)
        targets.append(row)
        if not draft:
            cm_events.emit_target(row, "scheduled")
    return targets


async def _start(db: AsyncSession, user: User, targets: list[CmTarget], now: datetime, draft: bool) -> None:
    """Après le commit : étape du parcours d'inscription, puis départ des cibles dues."""
    if draft:
        return
    await cm_journeys.milestone(db, user, cm_journeys.POST_SCHEDULED)
    for row in targets:
        if row.scheduled_at <= now:
            cm_jobs.launch(row.id)


async def create_from_library(db: AsyncSession, tenant: Tenant, user: User, asset: CmAsset, title: str,
                              caption: str, planned: list, *, ref: Optional[str] = None,
                              rights: Optional[dict] = None, variant_of: Optional[int] = None,
                              draft: bool = False) -> tuple[CmPost, list[CmTarget]]:
    """Publication d'une vidéo de la bibliothèque, déjà vérifiée par `plan` : rien à envoyer, le fichier est
    téléchargé depuis le Drive à l'heure de la 1re publication. `rights` : `{"rights", "rights_note"}`."""
    await _check_daily_posts(db, tenant)
    post = CmPost(organization_id=tenant.org_id, owner_user_id=tenant.owner_user_id, user_id=user.id,
                  title=title, caption=caption or None, file_name=asset.name[:255], video_size=asset.size or 0,
                  received_bytes=asset.size or 0, mime_type=asset.mime_type, duration_sec=asset.duration_sec,
                  media_path=None, asset_id=asset.id, status=POST_READY, ref=ref, variant_of=variant_of,
                  **(rights or {}))
    now = utcnow()
    if draft:
        post.draft_at = now
    db.add(post)
    await db.flush()
    targets = _add_targets(db, post, planned, now, draft)
    # Le brouillon automatique proposé pour cette vidéo est consommé, même par une publication en brouillon.
    await db.execute(update(CmProposal).where(CmProposal.asset_id == asset.id, CmProposal.status == "open")
                     .values(status="used"))
    await db.commit()
    await _start(db, user, targets, now, draft)
    return post, targets


async def create_text(db: AsyncSession, tenant: Tenant, user: User, title: str, caption: str, planned: list, *,
                      ref: Optional[str] = None, rights: Optional[dict] = None,
                      draft: bool = False, kind: str = POST_KIND_TEXT) -> tuple[CmPost, list[CmTarget]]:
    """Publication sans fichier (texte, sondage, texte long, fil), déjà vérifiée par `plan` : rien à envoyer."""
    await _check_daily_posts(db, tenant)
    post = CmPost(organization_id=tenant.org_id, owner_user_id=tenant.owner_user_id, user_id=user.id,
                  title=title, caption=caption or None, kind=kind, video_size=0, received_bytes=0,
                  media_path=None, status=POST_READY, ref=ref, **(rights or {}))
    now = utcnow()
    if draft:
        post.draft_at = now
    db.add(post)
    await db.flush()
    targets = _add_targets(db, post, planned, now, draft)
    await db.commit()
    await _start(db, user, targets, now, draft)
    return post, targets
