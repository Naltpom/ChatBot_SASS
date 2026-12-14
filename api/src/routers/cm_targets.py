"""Cibles d'une publication (un compte, une heure) : modification, sous-titres, publication, annulation, essai."""
import re
from datetime import datetime
from typing import Any, NamedTuple, Optional

from fastapi import BackgroundTasks, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm import (
    POST_KIND_VIDEO,
    T_CANCELLED,
    T_INBOX,
    T_PUBLISHED,
    T_SCHEDULED,
    TEXT_POST_KINDS,
    CmPost,
    CmTarget,
)
from src.models.user import User
from src.services import (
    cm_access,
    cm_events,
    cm_jobs,
    cm_platform_access,
    cm_posts,
    cm_remove,
    platforms,
    youtube_captions,
)
from src.services import cm_service as cm
from src.services.cm_deps import bearer, cm_router, get_cm_user, tenant_index
from src.services.cm_post_access import (
    TIKTOK_VIDEO_RE,
    _editable_status,
    _get_target,
    _preview_later,
    _target_out,
    resolve_tiktok_link,
)
from src.services.cm_post_schemas import CANCELLABLE, PublishedIn
from src.services.cm_tenant import Tenant

router = cm_router()


class TargetPatch(BaseModel):
    scheduled_at: Optional[datetime] = None
    options: Optional[dict[str, Any]] = None
    others: Optional[list[int]] = None


ALREADY_GONE = "Cette publication est déjà partie : elle ne peut plus être modifiée."
NOTHING_TO_APPLY = "Rien à reporter sur cette plateforme."
TIME_KEPT = "Déjà publiée : l'heure ne change pas."


class _TargetEdit(NamedTuple):
    t: CmTarget
    adapter: Any
    online: bool
    options: Optional[dict]
    when: Optional[datetime]
    changes: dict


async def _target_edit(db: AsyncSession, user: User, tenant: Tenant, t: CmTarget, post: CmPost,
                       patch: Optional[dict[str, Any]], scheduled_at: Optional[datetime],
                       access: dict) -> _TargetEdit:
    """Modification d'une cible vérifiée sans rien écrire (règles de PATCH /targets/{id}) ; `access` : cache des
    droits aux réseaux (cm_platform_access.require), partagé par les cibles d'une même requête."""
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    adapter = platforms.get(t.platform)
    editable, online = _editable_status(t)
    if not editable:
        raise HTTPException(status.HTTP_409_CONFLICT, ALREADY_GONE)
    await cm_platform_access.require(db, user, t.platform, access)
    acc = await cm.get_account(db, tenant, t.platform, t.account_id)
    options = None
    if patch is not None:
        merged = {**(t.options or {}), **patch}
        merged.pop("username", None)
        options = cm.normalize_options(t.platform, acc, merged, post.title, post.caption or "")
        err = adapter.kind_refused(acc, post.kind or POST_KIND_VIDEO, options) or \
            adapter.video_refused(acc, options, post.duration_sec)
        if not err and post.kind in TEXT_POST_KINDS:     # publication sans fichier : texte vide refusé
            err = adapter.check_text_post(options)
        if err:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, err)
    changes = cm_posts.target_changes(t, options, scheduled_at)
    refusal = adapter.online_edit_refused(acc, t, changes)
    if refusal:
        raise HTTPException(status.HTTP_409_CONFLICT, refusal)
    when = cm.check_schedule(scheduled_at) if scheduled_at is not None and not online else None
    return _TargetEdit(t, adapter, online, options, when, changes)


async def _save_edit(db: AsyncSession, e: _TargetEdit) -> None:
    if e.online and e.changes:
        await e.adapter.target_changed(db, e.t)
    if e.options is not None:
        held = {k: v for k, v in (e.t.options or {}).items() if k in e.adapter.server_options}
        e.t.options = {**e.options, **held}
    if e.when is not None:
        e.t.scheduled_at = e.when


async def _other_edits(db: AsyncSession, user: User, tenant: Tenant, post: CmPost, common: dict,
                       ids: list[int], access: dict) -> tuple[list[_TargetEdit], list[dict]]:
    """Changements communs d'une cible (texte, titre, miniature, heure : cm_posts.common_changes) reportés sur les
    cibles `ids` du même post, toutes vérifiées avant d'écrire : un contenu refusé (400) arrête tout et nomme la
    plateforme. Une cible partie, refusée pour une autre raison (droits, plateforme) ou que rien ne change est laissée
    et rendue avec sa raison ; une cible publiée garde son heure."""
    rows = (await db.execute(select(CmTarget).where(CmTarget.id.in_(ids), CmTarget.post_id == post.id)
                             .with_for_update())).scalars().all()
    found = {o.id: o for o in rows if cm_access.account_allowed(tenant, o.platform, o.account_id)}
    if len(found) != len(ids):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    edits, report = [], []
    for o in (found[i] for i in ids):
        adapter = platforms.get(o.platform)
        editable, online = _editable_status(o)
        patch = cm_posts.common_patch(adapter, common)
        when = None if online else common.get("scheduled_at")
        reason = ALREADY_GONE if not editable else NOTHING_TO_APPLY if not patch and when is None else None
        if reason:
            report.append({"id": o.id, "platform": o.platform, "applied": False, "note": reason})
            continue
        try:
            e = await _target_edit(db, user, tenant, o, post, patch or None, when, access)
        except HTTPException as err:
            if err.status_code == status.HTTP_400_BAD_REQUEST:
                raise HTTPException(err.status_code, f"{adapter.label} : {err.detail}")
            report.append({"id": o.id, "platform": o.platform, "applied": False, "note": str(err.detail)})
            continue
        if not e.changes:
            report.append({"id": o.id, "platform": o.platform, "applied": False, "note": NOTHING_TO_APPLY})
            continue
        edits.append(e)
        note = TIME_KEPT if online and "scheduled_at" in common else None
        report.append({"id": o.id, "platform": o.platform, "applied": True, "note": note})
    return edits, report


@router.patch("/targets/{target_id}")
async def update_target(target_id: int, body: TargetPatch, db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_cm_user), background: BackgroundTasks = None):
    """Heure et/ou textes d'une cible pas encore partie (DRAFT, SCHEDULED, PAUSED : elle reste en pause), ou publiée
    sur une plateforme qui la laisse modifier (`editable_online` : l'heure ne change plus, la plateforme reçoit le
    reste au passage suivant du planificateur). `options` partielles, fusionnées avec les options de la cible puis
    revérifiées (mêmes règles que POST /posts) ; une clé à null revient au texte commun du post ; les hashtags ne
    sont ajoutés que s'ils manquent ; les clés tenues par cm (`server_options`) restent celles de la cible. La
    plateforme peut refuser un changement (`online_edit_refused`) ; une cible publiée modifiée lui est signalée
    (`target_changed`).
    `others` : autres cibles du même post qui reçoivent les mêmes changements de texte, titre, miniature et heure
    (`_other_edits`), dans la même écriture ; le texte et le titre deviennent aussi ceux du post. La réponse
    porte alors `others` : [{id, platform, applied, note}]."""
    t, post, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    access: dict = {}
    source = await _target_edit(db, user, tenant, t, post, body.options, body.scheduled_at, access)
    edits, report = [source], None
    ids = [i for i in dict.fromkeys(body.others or []) if i != t.id]
    if ids:
        common = cm_posts.common_changes(source.adapter, source.changes, body.options)
        if source.when is None:                          # heure gardée par la cible : rien à reporter
            common.pop("scheduled_at", None)
        more, report = await _other_edits(db, user, tenant, post, common, ids, access)
        edits += more
        if more and common.get("text") is not None:
            post.caption = str(common["text"])
        if more and common.get("title"):
            post.title = str(common["title"])[:200]
    for e in edits:
        await _save_edit(db, e)
    await db.commit()
    thumb_keys = {a.thumbnail_option for a in platforms.ALL if a.thumbnail_option}
    if any(thumb_keys & e.changes.keys() for e in edits) and not post.cover_path:
        _preview_later(background, db, post.id)          # instant de la miniature choisi : l'image de l'aperçu suit
    _, names = await tenant_index(db, tenant)
    out = _target_out(t, names)
    if report is not None:
        out["others"] = report
    return out


@router.put("/targets/{target_id}/captions")
async def put_target_captions(target_id: int, request: Request, language: str = Query(..., max_length=20),
                              name: Optional[str] = Query(None, max_length=500), db: AsyncSession = Depends(get_db),
                              user: User = Depends(get_cm_user)):
    """Sous-titres d'une cible YouTube (corps brut .srt ou .vtt, 2 Mo au plus), un fichier par langue : un nouveau
    fichier remplace celui de sa langue. Envoyés à la vidéo par le planificateur (services/youtube_captions.py),
    état dans `options.youtube_upload.captions`. 400 : fichier trop lourd ou sans horodatage ; 409 : chaîne sans
    youtube.force-ssl, ou publication fermée. → la cible."""
    t, _, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    await cm_platform_access.require(db, user, t.platform)
    acc = await cm.get_account(db, tenant, t.platform, t.account_id)
    data = await youtube_captions.read_limited(request.stream())
    await youtube_captions.put(db, t, acc, language, name, data)
    await db.commit()
    _, names = await tenant_index(db, tenant)
    return _target_out(t, names)


@router.delete("/targets/{target_id}/captions/{language}")
async def delete_target_captions(target_id: int, language: str, db: AsyncSession = Depends(get_db),
                                 user: User = Depends(get_cm_user)):
    """Sous-titres d'une langue retirés d'une cible YouTube : supprimés chez YouTube s'ils y sont (409 : chaîne sans
    youtube.force-ssl ; 502 : refus de YouTube), sinon seulement le fichier gardé par cm. → la cible."""
    t, _, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    acc = await cm.get_account(db, tenant, t.platform, t.account_id)
    await youtube_captions.remove(db, t, acc, language)
    await db.commit()
    _, names = await tenant_index(db, tenant)
    return _target_out(t, names)


@router.post("/targets/{target_id}/publish-now")
async def publish_now(target_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    t, post, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    if t.status != T_SCHEDULED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication n'est pas en attente.")
    await cm_platform_access.require(db, user, t.platform)
    cm_posts.refuse_removed_media(post)
    t.scheduled_at = utcnow()
    await db.commit()
    cm_jobs.launch(t.id)
    _, names = await tenant_index(db, tenant)
    return _target_out(t, names)


@router.post("/targets/{target_id}/cancel")
async def cancel_target(target_id: int, request: Request, db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_cm_user)):
    """Annule une cible pas encore partie, ou retire une cible en échec ou un brouillon TikTok (INBOX) : elle sort du
    planning. Brouillon : rien n'est supprimé dans l'app TikTok (l'API ne le permet pas).
    Par une personne (session) : définitif (`removed_at`), la routine (jeton de service) ne peut pas la rajouter par
    POST /posts/{id}/targets ; une personne le peut. Par le jeton : la plateforme peut être rajoutée."""
    t, post, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    if t.status not in CANCELLABLE:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication est déjà partie : elle ne peut plus être annulée.")
    t.status = T_CANCELLED
    cm_events.emit_target(t, "cancelled")
    if bearer(request) is None:
        t.removed_at = t.removed_at or utcnow()
    await db.commit()
    _, names = await tenant_index(db, tenant)
    return _target_out(t, names)


@router.delete("/targets/{target_id}/published")
async def remove_published_target(target_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """« Supprimer » une publication déjà en ligne (cible PUBLISHED) : retirée du calendrier seulement, définitivement
    (services/cm_remove.py) ; elle reste en ligne chez la plateforme (rien n'y est supprimé). → {platform}"""
    t, post, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    if t.status != T_PUBLISHED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication n'est pas en ligne.")
    out = await cm_remove.remove_online(db, user.id, t.platform, t.account_id, t.external_id, target=t)
    await db.commit()
    return out


class RetryIn(BaseModel):
    scheduled_at: Optional[datetime] = None


@router.post("/targets/{target_id}/retry")
async def retry_target(target_id: int, body: RetryIn = RetryIn(), db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_cm_user)):
    t, post, tenant = await _get_target(db, user, target_id)
    await cm_platform_access.require(db, user, t.platform)
    await cm_posts.retry_target(db, tenant, t, post, body.scheduled_at)
    _, names = await tenant_index(db, tenant)
    return _target_out(t, names)


@router.post("/targets/{target_id}/published")
async def mark_published(target_id: int, body: PublishedIn = PublishedIn(), db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_cm_user)):
    """Brouillon TikTok (INBOX) publié à la main dans l'app : TikTok ne le signale pas, on le note ici
    (lien facultatif, heure = maintenant par défaut)."""
    t, post, tenant = await _get_target(db, user, target_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    if t.status != T_INBOX:
        raise HTTPException(status.HTTP_409_CONFLICT, "Seul un brouillon envoyé dans l'app TikTok peut être marqué publié.")
    url = (body.url or "").strip() or None
    if url and not TIKTOK_VIDEO_RE.match(url):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Lien TikTok non reconnu (https://www.tiktok.com/@compte/video/…).")
    if url and "/video/" not in url:
        url = await resolve_tiktok_link(url) or url   # lien court de partage (vm.tiktok.com/…) : lien complet
    m = re.search(r"/video/(\d+)", url or "")
    t.url = url or t.url
    t.external_id = m.group(1) if m else t.external_id
    t.published_at = cm.to_utc_naive(body.published_at) or utcnow()
    t.notice = None
    await cm_jobs._record_published(db, t, post)
    await db.commit()
    _, names = await tenant_index(db, tenant)
    return _target_out(t, names)
