"""Publication ou cible de cm lue selon le tenant, et sa forme de réponse."""
import re
from typing import Optional

import httpx
from fastapi import BackgroundTasks, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.models.cm import (
    POST_KIND_VIDEO,
    T_DRAFT,
    T_EDITABLE,
    T_FAILED,
    T_INBOX,
    T_MANUAL,
    T_PAUSED,
    T_PUBLISHED,
    T_SCHEDULED,
    CmPost,
    CmTarget,
)
from src.models.user import User
from src.services import (
    cm_access,
    cm_archive,
    cm_clients,
    cm_library,
    cm_post_preview,
    cm_post_store,
    cm_posts,
    cm_references,
    cm_user_mcp_bridge,
    platforms,
)
from src.services import cm_service as cm
from src.services.cm_deps import bearer
from src.services.cm_post_schemas import CANCELLABLE, RIGHTS_WARNING
from src.services.cm_tenant import Tenant, _tenant_for_row


def _target_out(t: CmTarget, names: dict) -> dict:
    return {
        "id": t.id, "post_id": t.post_id, "platform": t.platform, "account_id": t.account_id,
        "account_name": names.get((t.platform, t.account_id)),
        "scheduled_at": cm.iso(t.scheduled_at), "options": {k: v for k, v in (t.options or {}).items()},
        "status": cm_clients.status_out(t.status), "external_id": t.external_id, "url": t.url,
        "fail_reason": t.fail_reason, "error_message": t.error_message, "notice": t.notice,
        "published_at": cm.iso(t.published_at), "updated_at": cm.iso(t.updated_at),
        "can_edit": t.status in T_EDITABLE, "can_retry": t.status == T_FAILED, "can_cancel": t.status in CANCELLABLE,
        "can_modify": _editable_status(t)[0],   # PATCH /targets/{id} accepté (texte, heure : selon la plateforme)
        "is_draft": t.status == T_INBOX,      # brouillon TikTok : à publier dans l'app (légende à copier)
        "is_manual": t.status == T_MANUAL,    # à publier à la main : publication programmée coupée (cm_diffusion)
    }


def _post_out(post: CmPost, targets: list[CmTarget], names: dict, uid: Optional[int] = None) -> dict:
    """`uid` : la personne qui lit (org_id = tiroir de la publication relatif à elle : null = le sien, -N sinon)."""
    return {
        "id": post.id, "ref": post.ref, "org_id": cm_access.space_of(post, uid), "title": post.title,
        "rights": post.rights, "rights_note": post.rights_note,
        "rights_warning": RIGHTS_WARNING if post.rights in ("protected", "unknown") else None, "caption": post.caption, "file_name": post.file_name,
        "video_size": post.video_size, "duration_sec": post.duration_sec, "status": post.status,
        "has_media": bool(post.media_path), "has_cover": cm.has_file(post.cover_path),
        "asset_id": post.asset_id, "created_at": cm.iso(post.created_at), "variant_of": post.variant_of,
        "kind": post.kind or POST_KIND_VIDEO, "item_count": len(post.items or []) or None,
        "mime_type": post.mime_type, "media_available": cm_library.media_available(post),
        "items": cm_library.items_out(post),
        "preview": None,           # rempli par _with_files (une requête par page)
        "draft_at": cm.iso(post.draft_at) if post.draft_at else None,
        "archive": cm_archive.archive_out(post),
        **cm_posts.media_state(post),
        "references": {},          # rempli par _with_refs (une requête par page)
        "targets": [_target_out(t, names)
                    for t in sorted(cm_clients.targets(targets), key=lambda x: (x.scheduled_at, x.id))],
    }


async def _with_refs(db: AsyncSession, outs: list[dict]) -> list[dict]:
    """Références posées sur chaque publication rendue (les siennes ; une version d'essai les hérite à la lecture
    des commentaires, pas ici)."""
    vals = await cm_references.post_values(db, [o["id"] for o in outs if o.get("id")])
    for o in outs:
        o["references"] = vals.get(o.get("id"), {})
    return outs


async def _with_files(db: AsyncSession, outs: list[dict], posts: list[CmPost]) -> list[dict]:
    """Fichier principal lisible d'après la base (dossier de la bibliothèque retiré, son de l'épisode) et miniature
    en base de chaque publication rendue."""
    avail = await cm_library.availability(db, posts)
    previews = await cm_post_preview.previews_out(db, [p.id for p in posts])
    for o in outs:
        if o.get("id") in avail:
            o["media_available"] = avail[o["id"]]
        o["preview"] = previews.get(o.get("id"))
    return outs


def _preview_later(background: Optional[BackgroundTasks], db: AsyncSession, post_id: int) -> None:
    """Miniature en base refaite après la réponse, dans sa propre session : la requête n'attend ni ffmpeg ni le
    Drive. Appel direct d'une route depuis un autre routeur (pas de tâches de réponse) ou appel ponté du MCP
    utilisateur (ses tâches de réponse tourneraient dans l'appel, attendues par l'outil, au nom de la personne et au
    canal mcp) : en tâche de fond. Session sans moteur (simulée) : rien."""
    bind = getattr(db, "bind", None)
    if bind is None:
        return
    if background is not None and cm_user_mcp_bridge.PRINCIPAL.get() is None:
        background.add_task(cm_post_preview.refresh_detached, bind, post_id)
    else:
        cm_post_preview.refresh_later(bind, post_id)


def _rotation_consent(request: Optional[Request], body: BaseModel) -> Optional[list[int]]:
    """Accord de rotation d'un dépôt (cm_media_quota.check_deposit) : None, rotation automatique, pour un jeton de
    service, un appel interne ou un client qui n'envoie pas `confirm_rotation` ; sinon les publications acceptées,
    aucune pour `false` ou `true`."""
    if request is None or bearer(request) is not None or "confirm_rotation" not in body.model_fields_set:
        return None
    return list(body.confirm_rotation) if isinstance(body.confirm_rotation, list) else []


def _owner_only(request: Optional[Request], tenant: Tenant) -> bool:
    """Dépôt d'une personne dans le tiroir d'une autre, partagé avec elle : faire de la place revient au
    propriétaire, rien ne lui est montré ni retiré."""
    return (request is not None and bearer(request) is None and not tenant.org_id
            and tenant.owner_user_id != tenant.user_id)


async def _get_post(db: AsyncSession, user: User, post_id: int, *, lock: bool = False) -> tuple[CmPost, Tenant]:
    stmt = select(CmPost).where(CmPost.id == post_id)
    if lock:
        stmt = stmt.with_for_update()
    post = (await db.execute(stmt)).scalar_one_or_none()
    tenant = await _tenant_for_row(db, user, post) if post is not None else None
    if tenant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    return post, tenant


async def _get_target(db: AsyncSession, user: User, target_id: int) -> tuple[CmTarget, CmPost, Tenant]:
    t = (await db.execute(select(CmTarget).where(CmTarget.id == target_id).with_for_update())).scalar_one_or_none()
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    post, tenant = await _get_post(db, user, t.post_id)
    if not cm_access.account_allowed(tenant, t.platform, t.account_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    return t, post, tenant


async def _targets_of(db: AsyncSession, post_ids: list[int]) -> dict[int, list[CmTarget]]:
    out: dict[int, list[CmTarget]] = {}
    if not post_ids:
        return out
    for t in (await db.execute(select(CmTarget).where(CmTarget.post_id.in_(post_ids)))).scalars().all():
        out.setdefault(t.post_id, []).append(t)
    return out


async def _visible_targets(db: AsyncSession, tenant: Tenant, post: CmPost) -> list[CmTarget]:
    """Cibles de la publication visibles par ce membre (comptes permis) ; aucune = publication introuvable."""
    targets = [t for t in (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars().all()
               if cm_access.account_allowed(tenant, t.platform, t.account_id)]
    if not targets:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    return targets


async def _editable_post(db: AsyncSession, tenant: Tenant, post: CmPost) -> list[CmTarget]:
    """Écriture qui touche toute la publication (vidéo, couverture, référence, archive) : il faut pouvoir publier sur
    CHACUN de ses comptes. Dans un tiroir partagé, « Peut publier » sur un groupe ne donne rien sur la publication
    d'un compte d'un autre groupe (Lecture seule, ou pas partagé). Rend les cibles visibles."""
    cm_access.require(tenant, "edit")
    targets = (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars().all()
    if getattr(tenant, "allowed", None) is None:
        return list(targets)          # tout l'espace : le rôle d'espace (vérifié ci-dessus) vaut sur chaque compte
    visible = [t for t in targets if cm_access.account_allowed(tenant, t.platform, t.account_id)]
    if not visible:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publication introuvable")
    if len(visible) < len(targets):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Cette publication vise aussi des comptes que vous ne gérez pas : demandez à son propriétaire.")
    for t in visible:
        cm_access.require_account(tenant, t.platform, t.account_id, "edit")
    return visible


async def _commit_stored(db: AsyncSession, stored: list[tuple[str, str]]) -> None:
    """Commit d'une écriture qui a versé des fichiers dans le magasin : copies locales effacées après, objets retirés
    si le commit échoue."""
    try:
        await db.commit()
    except BaseException:
        await db.rollback()
        await cm_post_store.undo_store(stored)
        raise
    cm_post_store.drop_sources(stored)


def _only_targets(raw: Optional[str]) -> Optional[set[int]]:
    """`only_targets=1,2` → {1, 2} ; vide → rien ; absent → None (toutes les cibles)."""
    if raw is None:
        return None
    try:
        return {int(x) for x in raw.split(",") if x.strip()}
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "only_targets : identifiants de cibles séparés par des virgules.")


def _editable_status(t: CmTarget) -> tuple[bool, bool]:
    """(modifiable, publiée et modifiable en ligne) : cible pas encore partie, ou publiée sur une plateforme qui la
    laisse modifier."""
    adapter = platforms.find(t.platform)
    online = t.status == T_PUBLISHED and adapter is not None and adapter.editable_online
    return t.status in (T_DRAFT, T_SCHEDULED, T_PAUSED) or online, online


TIKTOK_VIDEO_RE = platforms.tiktok.MANUAL_LINK_RE   # même objet (^https://(www.|m.|vm.|vt.)?tiktok.com/…)


TIKTOK_FULL_RE = re.compile(r"^https://(?:www\.)?tiktok\.com/@[\w.]+/video/\d+")


async def resolve_tiktok_link(url: str) -> Optional[str]:
    """Lien court de partage TikTok (vm.tiktok.com/…) → https://www.tiktok.com/@compte/video/<id>, d'après sa
    redirection (une seule, sans la suivre). None si TikTok ne répond pas comme prévu."""
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as c:
            resp = await c.get(url, headers={"User-Agent": "Mozilla/5.0"})
    except httpx.HTTPError:
        return None
    m = TIKTOK_FULL_RE.match(resp.headers.get("location") or "")
    return m.group(0) if m else None


def _ref_setter(request: Optional[Request]) -> str:
    """Qui pose une valeur de référence : human (session) ou ai:<client> (jeton de service)."""
    if request is not None and bearer(request) is not None:
        return f"ai:{settings.CM_SERVICE_CLIENT or 'routine'}"[:48]
    return "human"
