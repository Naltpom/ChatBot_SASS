"""Publications de cm : création, modification, liste, lecture, envoi et suppression."""
import os
import uuid
from datetime import datetime, timedelta
from typing import Literal, Optional

from fastapi import BackgroundTasks, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm import (
    POST_CANCELLED,
    POST_KIND_AUDIO,
    POST_KIND_CAROUSEL,
    POST_KIND_DOCUMENT,
    POST_KIND_IMAGE,
    POST_KIND_STORY,
    POST_KIND_TEXT,
    POST_KIND_VIDEO,
    POST_RECEIVING,
    T_CANCELLED,
    T_DRAFT,
    T_EDITABLE,
    T_FAILED,
    T_FINAL,
    T_INBOX,
    T_MANUAL,
    T_PUBLISHED,
    TEXT_POST_KINDS,
    CmAsset,
    CmPost,
    CmTarget,
)
from src.models.cm_post_download import ORIGIN_DIRECT, CmPostDownload
from src.models.user import User
from src.services import cm_clients, cm_events, cm_quotas
from src.cm import platforms
from src.cm.core import access as cm_access
from src.cm.apps.content.archive import service as cm_archive
from src.cm.apps.content.posts import create as cm_post_create
from src.cm.apps.content.posts import ready as cm_post_ready
from src.cm.apps.content.posts import receive as cm_post_receive
from src.cm.apps.content.posts import store as cm_post_store
from src.cm.apps.content.posts import service as cm_posts
from src.cm.apps.community.references import service as cm_references
from src.cm.apps.content.posts import trials as cm_trials
from src.cm.core import paging
from src.services import cm_service as cm
from src.services.cm_account_stats import _account_filter
from src.cm.core.deps import ACCOUNT_SCOPE, bearer, cm_router, get_cm_user, tenant_index
from src.cm.apps.content.posts.access import _commit_stored, _editable_post, _get_post, _only_targets, _owner_only, _post_out, _preview_later, _ref_setter, _rotation_consent, _target_out, _targets_of, _visible_targets, _with_files, _with_refs
from src.cm.apps.content.post_files.service import _check_carousel, _check_file, _final_path, _reject
from src.cm.apps.content.posts.receive import check_receiving
from src.cm.apps.content.posts.schemas import ArchiveIn, PostIn, Rights, TargetIn
from src.cm.apps.content.posts.service import CAROUSEL_MIN, MAX_TARGETS, _rights_refused
from src.cm.core.tenant import Tenant, _same
from src.cm.core.tenant import tenant as _tenant
from src.services.safe_fetch import check_download_url

router = cm_router()


def carousel_max() -> int:
    """Éléments d'un carrousel au plus, toutes plateformes (Instagram, Threads : 20) ; chaque plateforme vérifie sa limite
    (`carousel_max` de son adaptateur, Facebook : 10) dans _plan_targets."""
    return max((a.carousel_max or 0 for a in platforms.ALL), default=0) or CAROUSEL_MIN


def _ref_error(e) -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, {"code": e.code, "key": e.key, "message": e.message})


async def _ready_out(db: AsyncSession, tenant: Tenant, user: User, post: CmPost, targets: list[CmTarget]) -> dict:
    _, names = await tenant_index(db, tenant)
    return {"post_id": post.id, "ready": True, "post": _post_out(post, targets, names, user.id)}


async def _create_from_asset(db: AsyncSession, tenant: Tenant, user: User, asset: CmAsset, title: str,
                             caption: str, planned: list, ref: Optional[str] = None, rights: Optional[dict] = None,
                             variant_of: Optional[int] = None, draft: bool = False) -> dict:
    post, targets = await cm_post_ready.create_from_library(db, tenant, user, asset, title, caption, planned, ref=ref,
                                                            rights=rights, variant_of=variant_of, draft=draft)
    return await _ready_out(db, tenant, user, post, targets)


async def _create_text(db: AsyncSession, tenant: Tenant, user: User, title: str, caption: str, planned: list,
                       ref: Optional[str], rights: dict, draft: bool = False, kind: str = POST_KIND_TEXT) -> dict:
    post, targets = await cm_post_ready.create_text(db, tenant, user, title, caption, planned, ref=ref, rights=rights,
                                                    draft=draft, kind=kind)
    return await _ready_out(db, tenant, user, post, targets)


def _refusal(e: cm_post_create.PostCreateError) -> HTTPException:
    return HTTPException(e.status, e.detail, headers=e.headers)


MEDIA_URL_ALONE = "media_url ne se combine pas avec asset_id, video_size, items, variant_of ni archive."
MEDIA_URL_KINDS = "media_url : une vidéo, une image ou une story seulement."
MEDIA_URL_REFUSED = "Adresse du fichier refusée ({})."


def _check_media_url(body: "PostIn") -> None:
    """Refus d'un import depuis une adresse sans aucune connexion : autre source du fichier, nature sans fichier
    unique, adresse qui n'est pas en https:// vers un hôte public (`url_refused:<raison>`, jugée sans DNS ; l'adresse
    résolue est contrôlée au téléchargement)."""
    if body.asset_id is not None or body.video_size or body.items or body.variant_of is not None \
            or body.archive is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, MEDIA_URL_ALONE)
    if body.kind not in cm_post_receive.URL_KINDS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, MEDIA_URL_KINDS)
    reason = check_download_url(body.media_url)
    if reason:
        code = f"url_refused:{reason}"
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {"code": code, "message": MEDIA_URL_REFUSED.format(code)})


async def _create_from_url(db: AsyncSession, tenant: Tenant, user: User, ready, body: "PostIn",
                           rights: dict) -> dict:
    """Publication en réception, fichier téléchargé en tâche de fond puis programmée, ou annulée avec la raison de
    l'échec (services/cm_post_receive.start_direct) ; l'adresse n'est ni gardée ni journalisée."""
    try:
        post = await cm_post_receive.create_receiving(
            db, tenant, user, ready, body.kind, body.caption, run_id=None, draft=body.draft, ref=ready.ref,
            rights=rights, file_name=body.file_name, origin=ORIGIN_DIRECT)
    except cm_post_create.PostCreateError as e:
        raise _refusal(e)
    cm_post_receive.start_direct(post.id, body.media_url, body.kind)
    return {"post_id": post.id, "download": {"state": "running", "reason_code": None}}


@router.post("/posts")
async def create_post(body: PostIn, request: Request = None, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user), background: BackgroundTasks = None):
    tenant = await _tenant(db, user, body.org_id)
    cm_access.require(tenant, "edit")
    asset = None
    if body.media_url is not None:
        _check_media_url(body)
    elif body.asset_id is not None:
        asset = await cm_post_ready.library_asset(db, tenant, body.asset_id)
    elif body.kind == POST_KIND_CAROUSEL:
        # Bornes larges ici (la plus grande des plateformes) ; celles de chaque plateforme dans _plan_targets.
        if not (CAROUSEL_MIN <= len(body.items) <= carousel_max()):
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                f"Un carrousel compte de {CAROUSEL_MIN} à {carousel_max()} images ou vidéos.")
        body.video_size = sum(i.size for i in body.items)
    elif body.kind not in TEXT_POST_KINDS and body.video_size <= 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            {POST_KIND_IMAGE: "Choisissez une image.", POST_KIND_STORY: "Choisissez une photo ou une vidéo.",
                             POST_KIND_AUDIO: "Choisissez un son (MP3 ou M4A).",
                             POST_KIND_DOCUMENT: "Choisissez un document PDF."}.get(body.kind, "Choisissez une vidéo."))
    if body.kind == POST_KIND_DOCUMENT:
        # Taille annoncée contrôlée avant l'envoi, après la nature (403 feature_off d'abord) et avant le contrôle de
        # place ; le type et les pages le sont à la réception (cm_post_files). Une plateforme sans document est
        # refusée ensuite par check_kind.
        await cm_quotas.require_kind(db, user, body.kind)
        err = next((e for t in body.targets if (a := platforms.find(t.platform)) and POST_KIND_DOCUMENT in a.kinds
                    and (e := a.check_document("application/pdf", body.video_size))), None)
        if err:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, err)
    ready = await cm_post_ready.plan(db, tenant, user, title=body.title, caption=body.caption, targets=body.targets,
                                     kind=body.kind, asset=asset, size=body.video_size, ref=body.ref,
                                     rights=body.rights, variant_of=body.variant_of,
                                     item_count=len(body.items) if body.kind == POST_KIND_CAROUSEL else None,
                                     consent=_rotation_consent(request, body),
                                     owner_only=_owner_only(request, tenant))
    title, ref, planned = ready.title, ready.ref, ready.planned
    rights = {"rights": body.rights, "rights_note": (body.rights_note or "").strip() or None}
    drawer = cm_references.drawer_of(tenant)
    try:
        await cm_references.check_post_refs(db, drawer, body.references)
    except cm_references.RefError as e:
        raise _ref_error(e)

    async def _refs_on(out: dict) -> dict:
        if body.references:
            await cm_references.set_post_refs(db, drawer, out["post_id"], body.references,
                                              set_by=_ref_setter(request), user_id=user.id)
            await db.commit()
            if out.get("post"):
                await _with_refs(db, [out["post"]])
        return out
    if body.media_url is not None:
        return await _refs_on(await _create_from_url(db, tenant, user, ready, body, rights))
    if asset is not None:
        out = await _create_from_asset(db, tenant, user, asset, title, body.caption, planned, ref, rights,
                                       body.variant_of, draft=body.draft)
        _preview_later(background, db, out["post_id"])         # couverture du dossier Drive, si la vidéo en a une
        return await _refs_on(out)
    if body.kind in TEXT_POST_KINDS:
        return await _refs_on(await _create_text(db, tenant, user, title, body.caption, planned, ref, rights,
                                                 draft=body.draft, kind=body.kind))
    try:
        await check_receiving(db, tenant, user)
        await cm_post_create.check_capacity(db, tenant, body.video_size)
    except cm_post_create.PostCreateError as e:
        raise _refusal(e)

    def _new_part() -> str:
        p = cm.media_dir() / f"{uuid.uuid4().hex}.part"
        fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        return str(p)

    items = None
    if body.kind == POST_KIND_CAROUSEL:
        items = [{"name": os.path.basename(i.file_name)[:255] or None, "size": i.size, "received": 0,
                  "path": _new_part(), "mime": None, "duration": None} for i in body.items]
        path = None
    else:
        path = _new_part()
    post = CmPost(organization_id=tenant.org_id, owner_user_id=tenant.owner_user_id, user_id=user.id,
                  title=title, caption=body.caption or None, kind=body.kind, items=items,
                  file_name=os.path.basename(body.file_name)[:255] or None, video_size=body.video_size,
                  received_bytes=0, media_path=path, status=POST_RECEIVING, ref=ref, **rights,
                  variant_of=body.variant_of, draft_at=utcnow() if body.draft else None,
                  asset_id=await cm_post_create.asset_by_ref(db, tenant, ref),
                  # Publication de l'outil : archivée dans le Drive de l'espace (cm_archive).
                  archive_state="pending" if ref and body.kind == POST_KIND_VIDEO else None,
                  archive={"conte": body.archive.model_dump(exclude_none=True)}
                  if ref and body.archive and body.kind == POST_KIND_VIDEO else None)
    db.add(post)
    await db.flush()
    for t, options, when in planned:
        db.add(CmTarget(post_id=post.id, platform=t.platform, account_id=t.account_id, scheduled_at=when,
                        options=options, status=T_DRAFT))
    await db.commit()
    if items is not None:
        return await _refs_on({"post_id": post.id, "part_size": cm.PART_SIZE, "part_count": 0,
                               "items": [{"index": i, "part_count": -(-it["size"] // cm.PART_SIZE)} for i, it in enumerate(items)]})
    return await _refs_on({"post_id": post.id, "part_size": cm.PART_SIZE, "part_count": -(-body.video_size // cm.PART_SIZE)})


async def _check_ref_free(db: AsyncSession, tenant: Tenant, ref: str, post_id: Optional[int] = None) -> None:
    """409 duplicate_ref (règle : cm_post_create.check_ref_free)."""
    await cm_post_ready.check_ref_free(db, tenant, ref, post_id)


class PostPatch(BaseModel):
    title: Optional[str] = Field(None, max_length=200)
    ref: Optional[str] = Field(None, min_length=1, max_length=200)
    archive: Optional[ArchiveIn] = None
    rights: Optional[Rights] = None
    rights_note: Optional[str] = Field(None, max_length=300)
    # Références {clé: valeur} fusionnées (null efface une clé) ; à tout statut, comme rights.
    references: Optional[dict[str, Optional[str]]] = Field(None, max_length=30)


async def _retitle(db: AsyncSession, tenant, post: CmPost, targets: list, title: str) -> None:
    new = title.strip()
    if not new:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Le titre ne peut pas être vide.")
    old = post.title
    for t in targets:
        adapter = platforms.find(t.platform)
        key = adapter.title_option if adapter is not None else None
        if not key or t.status not in T_EDITABLE or (t.options or {}).get(key) != old:
            continue
        acc = await cm.get_account(db, tenant, t.platform, t.account_id)
        merged = {**t.options, key: new}
        merged.pop("username", None)
        try:
            options = cm.normalize_options(t.platform, acc, merged, new, post.caption or "")
        except HTTPException as err:
            raise HTTPException(err.status_code, f"{adapter.label} : {err.detail}")
        held = {k: v for k, v in t.options.items() if k in adapter.server_options}
        t.options = {**options, **held}
    post.title = new


@router.patch("/posts/{post_id}")
async def update_post(post_id: int, body: PostPatch, request: Request = None, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user)):
    """Pose une référence (« compte/id ») et, pour un conte, le bloc archive sur une publication déjà créée,
    quel que soit son statut (même publiée). Elle est alors rangée dans le Drive comme les autres.
    `references` : valeurs des références de la publication (fusion ; null efface).
    `title` : titre de la publication, à tout statut ; une cible pas encore partie qui reprenait l'ancien titre
    (YouTube, Facebook, podcast) prend le nouveau."""
    post, tenant = await _get_post(db, user, post_id, lock=True)
    targets = await _editable_post(db, tenant, post)
    if not cm_clients.targets(targets):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    if body.ref is None and body.archive is None and body.rights is None and body.rights_note is None \
            and body.references is None and body.title is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Rien à modifier : donnez « title », « ref », « archive », « rights » ou « references ».")
    if body.title is not None:
        await _retitle(db, tenant, post, targets, body.title)
    if body.references:
        try:
            await cm_references.set_post_refs(db, cm_references.row_drawer(post), post.id, body.references,
                                              set_by=_ref_setter(request), user_id=user.id)
        except cm_references.RefError as e:
            await db.rollback()
            raise _ref_error(e)
    if body.rights is not None:
        if body.rights != "public_domain":   # chaîne « domaine public seulement » déjà visée : refus
            for t in targets:
                adapter = platforms.find(t.platform)
                if adapter is not None and adapter.has_rights_policy and t.status not in T_FINAL:
                    acc = await cm.get_account(db, tenant, t.platform, t.account_id)
                    if adapter.rights_refused(acc, body.rights):
                        raise _rights_refused(acc)
        post.rights = body.rights
    if body.rights_note is not None:
        post.rights_note = body.rights_note.strip() or None
    if body.ref is not None:
        ref = body.ref.strip()
        if "/" not in ref:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Référence attendue sous la forme « compte/id ».")
        await _check_ref_free(db, tenant, ref, post.id)
        post.ref = ref
    only_refs = body.ref is None and body.archive is None and body.rights is None and body.rights_note is None
    if post.ref and not only_refs:          # références seules : rien à ranger de nouveau dans le Drive
        a = dict(post.archive or {})
        if body.archive is not None:
            a["conte"] = body.archive.model_dump(exclude_none=True)
        post.archive = a
        if post.status != POST_RECEIVING and post.archive_state in (None, "error"):
            post.archive_state, post.archive_synced_at = "pending", None    # rangé au prochain passage
    await db.commit()
    _, names = await tenant_index(db, tenant)
    return (await _with_files(db, await _with_refs(db, [_post_out(post, targets, names, user.id)]), [post]))[0]


@router.post("/posts/{post_id}/archive/retry")
async def archive_retry(post_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Relance l'archivage Drive d'une publication (en erreur ou en attente) : repris dans la minute."""
    post, tenant = await _get_post(db, user, post_id, lock=True)
    targets = await _editable_post(db, tenant, post)
    if not post.ref:
        raise HTTPException(status.HTTP_409_CONFLICT, "Publication sans référence : posez-la d'abord (PATCH /posts/{id}).")
    cm_archive.retry_now(post)
    await db.commit()
    _, names = await tenant_index(db, tenant)
    return _post_out(post, targets, names, user.id)


class ArchiveRetryIn(BaseModel):
    org_id: Optional[int] = None


@router.post("/archive/retry")
async def archive_retry_all(body: ArchiveRetryIn = ArchiveRetryIn(), db: AsyncSession = Depends(get_db),
                            user: User = Depends(get_cm_user)):
    """Relance l'archivage de toutes les publications en erreur de l'espace (reprises par lots, dans les minutes)."""
    tenant = await _tenant(db, user, body.org_id)
    cm_access.require(tenant, "edit")
    posts = (await db.execute(select(CmPost).where(tenant.where(CmPost), CmPost.archive_state == "error"))).scalars().all()
    relaunched = 0
    for post in posts:
        # Tiroir partagé : seulement les publications dont je peux modifier chaque compte (comme POST /posts/{id}/archive/retry).
        if getattr(tenant, "allowed", None) is not None:
            try:
                await _editable_post(db, tenant, post)
            except HTTPException:
                continue
        cm_archive.retry_now(post)
        relaunched += 1
    await db.commit()
    return {"relaunched": relaunched}


@router.post("/posts/{post_id}/submit")
async def submit_post(post_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user),
                      background: BackgroundTasks = None):
    """Vidéo reçue : format et durée vérifiés pour chaque compte, puis programmation."""
    post, tenant = await _get_post(db, user, post_id, lock=True)
    targets = await _editable_post(db, tenant, post)
    if post.status != POST_RECEIVING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication a déjà été validée.")
    if await db.get(CmPostDownload, post.id) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication reçoit son fichier depuis une adresse.")
    if post.kind == POST_KIND_CAROUSEL:
        await _check_carousel(db, tenant, post, targets)
    else:
        if post.received_bytes != post.video_size or not post.media_path:
            raise HTTPException(status.HTTP_409_CONFLICT, "Le fichier n'a pas été entièrement reçu.")
        if os.path.getsize(post.media_path) != post.video_size:
            await _reject(db, post, "Taille du fichier reçu incorrecte : relancez la publication.")
        mime, duration = await _check_file(db, post, post.media_path, post.video_size, post.kind, targets, tenant)
        final = _final_path(post.media_path, mime)
        os.replace(post.media_path, final)
        post.media_path = final
        post.mime_type = mime
        post.duration_sec = round(duration, 2) if duration is not None else None
    due = cm_post_create.mark_scheduled(post, targets)
    await _commit_stored(db, await cm_post_store.store_post_files(db, post, source=cm_post_store.SOURCE_COMPOSER,
                                                                  user_id=user.id))
    _preview_later(background, db, post.id)
    await cm_post_create.after_scheduled(db, user, post, due)
    _, names = await tenant_index(db, tenant)
    return _post_out(post, targets, names, user.id)


class TargetsAddIn(BaseModel):
    targets: list[TargetIn] = Field(min_length=1, max_length=MAX_TARGETS)


@router.post("/posts/{post_id}/targets")
async def add_targets(post_id: int, body: TargetsAddIn, request: Request, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user)):
    post, tenant = await _get_post(db, user, post_id, lock=True)
    added, skipped, visible = await cm_posts.add_targets(db, tenant, post, body.targets, user=user,
                                                         skip_removed=bearer(request) is not None)
    _, names = await tenant_index(db, tenant)
    return {"added": [_target_out(r, names) for r in added], "skipped": skipped,
            "post": _post_out(post, visible + added, names, user.id)}


@router.get("/posts")
async def list_posts(org_id: Optional[int] = Query(None), start: Optional[datetime] = None,
                     end: Optional[datetime] = None, group_id: Optional[int] = Query(None),
                     q: Optional[str] = Query(None, max_length=100),
                     ref: Optional[str] = Query(None, max_length=200),
                     ref_prefix: Optional[str] = Query(None, min_length=1, max_length=200),
                     status_: Optional[Literal["upcoming", "published", "failed", "inbox", "action"]] = Query(None, alias="status"),
                     order: Literal["asc", "desc"] = "asc",
                     limit: int = Query(200, ge=1, le=500), cursor: Optional[str] = Query(None, max_length=300),
                     response: Response = None, request: Request = None,
                     db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    now = utcnow()
    by_ref = bool(ref or ref_prefix)
    if org_id is None and request is not None and bearer(request) is not None:
        # Jeton de service sans org_id : tous les tiroirs qu'il voit (le sien, ceux partagés avec lui), pour retrouver
        # une publication par sa référence où qu'elle soit (comme GET /posts/{id}).
        tenants = await cm_access._all_tenants(db, user)
    else:
        tenants = [await _tenant(db, user, org_id)]
    tenant = tenants[0]
    conds = [or_(*[t.where(CmPost) for t in tenants]), CmPost.status != POST_RECEIVING]
    if not by_ref:
        conds.append(CmPost.draft_at.is_(None))     # brouillons : GET /drafts (une référence les retrouve toujours)
    # Par référence de l'outil (« compte/ » : toutes les publications d'un compte) : sans fenêtre de dates par défaut.
    if ref:
        conds.append(CmPost.ref == ref.strip())
    if ref_prefix:
        conds.append(CmPost.ref.like(paging.escape_like(ref_prefix.strip()) + "%", escape="\\"))
    if start or not by_ref:
        conds.append(CmTarget.scheduled_at >= (cm.to_utc_naive(start) or now - timedelta(days=30)))
    if end or not by_ref:
        conds.append(CmTarget.scheduled_at <= (cm.to_utc_naive(end) or now + timedelta(days=90)))
    accounts, names = await tenant_index(db, tenant, group_id)
    per = [(tenant, accounts)]
    for other in tenants[1:]:
        more, more_names = await tenant_index(db, other, None)
        per.append((other, more))
        accounts, names = accounts + more, {**names, **more_names}
    narrowed = len(tenants) == 1 and (group_id is not None or tenant.allowed is not None or ACCOUNT_SCOPE.get() is not None)
    if narrowed:
        conds.append(_account_filter(CmTarget, accounts))
    elif len(tenants) > 1:
        # Plusieurs tiroirs : dans un tiroir partagé avec moi, seulement les cibles de ses comptes que je vois.
        conds[0] = or_(*[t.where(CmPost) if t.allowed is None else and_(t.where(CmPost), _account_filter(CmTarget, accs))
                         for t, accs in per])
    if cm_clients.hidden():
        conds.append(CmTarget.platform.not_in(cm_clients.hidden()))
    if status_ == "upcoming":
        conds.append(CmTarget.status.not_in(T_FINAL))
    elif status_ == "published":
        conds.append(CmTarget.status == T_PUBLISHED)
    elif status_ == "failed":
        conds.append(CmTarget.status == T_FAILED)
    elif status_ == "inbox":
        conds.append(CmTarget.status == T_INBOX)
    elif status_ == "action":
        conds.append(CmTarget.status.in_((T_FAILED, T_INBOX, T_MANUAL)))
    pattern = paging.like(q)
    if pattern:
        conds.append(or_(CmPost.title.ilike(pattern, escape="\\"), CmPost.caption.ilike(pattern, escape="\\")))
    first = func.min(CmTarget.scheduled_at)
    sub = (select(CmTarget.post_id.label("pid"), first.label("first_at"))
           .join(CmPost, CmPost.id == CmTarget.post_id).where(*conds).group_by(CmTarget.post_id).subquery())
    stmt = paging.apply(select(sub.c.pid, sub.c.first_at), sub.c.first_at, "dt", sub.c.pid, order, cursor, limit)
    page = paging.page(response, list((await db.execute(stmt)).all()), limit, lambda r: r[1], lambda r: r[0], cursor)
    ids = [r[0] for r in page]
    posts = {p.id: p for p in (await db.execute(select(CmPost).where(CmPost.id.in_(ids)))).scalars()} if ids else {}
    targets = {pid: cm_clients.targets(ts) for pid, ts in (await _targets_of(db, ids)).items()}
    if narrowed:
        keep = {(p, a.id) for p, a in accounts}
        targets = {pid: [t for t in ts if (t.platform, t.account_id) in keep] for pid, ts in targets.items()}
    elif len(tenants) > 1:
        for pid, ts in list(targets.items()):
            post = posts.get(pid)
            t_accs = next(((t, accs) for t, accs in per if post is not None and _same(post, t)), None)
            if t_accs is not None and t_accs[0].allowed is not None:
                keep = {(p, a.id) for p, a in t_accs[1]}
                targets[pid] = [t for t in ts if (t.platform, t.account_id) in keep]
    outs = [_post_out(posts[i], targets.get(i, []), names, user.id) for i in ids if i in posts]
    return await _with_files(db, await _with_refs(db, outs), list(posts.values()))


@router.get("/posts/{post_id}")
async def get_post(post_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    post, tenant = await _get_post(db, user, post_id)
    targets = cm_clients.targets(await _visible_targets(db, tenant, post))
    if not targets:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    _, names = await tenant_index(db, tenant)
    total = (await db.execute(select(func.count()).select_from(CmTarget).where(CmTarget.post_id == post.id))).scalar_one()
    # `hidden_targets` : cibles sur des comptes que cette personne ne voit pas (tiroir partagé), ou sur une plateforme
    # que son client ne sait pas afficher ; le menu du planning ne propose alors jamais de supprimer la publication
    # (elle n'en connaît pas tout).
    out = (await _with_files(db, await _with_refs(db, [_post_out(post, targets, names, user.id)]), [post]))[0]
    return {**out, "hidden_targets": total - len(targets), "received_bytes": post.received_bytes,
            "download": await cm_post_receive.download_state(db, post.id)}


@router.get("/posts/{post_id}/variants/stats")
async def post_variants_stats(post_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Versions d'essai Instagram de la publication (principale ou version) et leurs derniers chiffres, côte à côte."""
    post, tenant = await _get_post(db, user, post_id)
    await _visible_targets(db, tenant, post)
    return await cm_trials.comparison(db, tenant, post)


@router.delete("/posts/{post_id}")
async def delete_post(post_id: int, request: Request, only_targets: Optional[str] = Query(None, max_length=2000),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    only = _only_targets(only_targets)
    person = bearer(request) is None
    post, tenant = await _get_post(db, user, post_id, lock=True)
    cm_access.require(tenant, "edit")
    targets = (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id).with_for_update())).scalars().all()
    for t in targets:
        if t.status in T_EDITABLE and cm_access.can_edit_account(tenant, t.platform, t.account_id) \
                and (only is None or t.id in only):
            t.status = T_CANCELLED
            cm_events.emit_target(t, "cancelled")
            if person:
                t.removed_at = t.removed_at or utcnow()
    deleted = all(t.status in T_FINAL for t in targets)
    if deleted:
        await cm_post_store.release_media(db, post, "cancelled")
        if post.status == POST_RECEIVING:
            post.status = POST_CANCELLED
    await db.commit()
    return {"ok": True, "deleted": deleted}
