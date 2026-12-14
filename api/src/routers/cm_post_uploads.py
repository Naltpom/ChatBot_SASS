"""Envoi des fichiers d'une publication : morceaux, vidéo de remplacement, couverture, liens d'envoi."""
import os
import uuid

from fastapi import BackgroundTasks, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm import (
    POST_READY,
    T_PUBLISHED,
    CmPost,
    CmTarget,
)
from src.models.user import User
from src.services import cm_post_store, cm_post_upload, cm_posts, cm_storage, platforms
from src.services import cm_service as cm
from src.services.cm_deps import cm_router, get_cm_user, tenant_index
from src.services.cm_post_access import (
    _commit_stored,
    _editable_post,
    _get_post,
    _owner_only,
    _post_out,
    _preview_later,
    _rotation_consent,
    _visible_targets,
)
from src.services.cm_post_schemas import RotationConsent
from src.services.video_probe import ProbeError, probe

router = cm_router()


@router.put("/posts/{post_id}/items/{item}/parts/{index}")
async def upload_item_part(post_id: int, item: int, index: int, request: Request, db: AsyncSession = Depends(get_db),
                           user: User = Depends(get_cm_user)):
    """Carrousel : un morceau (8 Mio) de l'élément `item`, dans l'ordre, comme PUT /posts/{id}/parts/{n}."""
    post, tenant = await _get_post(db, user, post_id, lock=True)
    await _editable_post(db, tenant, post)
    received = await cm_post_upload.write_item_part(db, post, item, index, await request.body())
    return {"ok": True, "received_bytes": received}


@router.put("/posts/{post_id}/parts/{index}")
async def upload_part(post_id: int, index: int, request: Request, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user)):
    post, tenant = await _get_post(db, user, post_id, lock=True)
    await _editable_post(db, tenant, post)
    received = await cm_post_upload.write_part(db, post, index, await request.body())
    return {"ok": True, "received_bytes": received}


class VideoIn(BaseModel):
    video_size: int = Field(gt=0)
    confirm_rotation: RotationConsent = False
    replace: bool = False


@router.put("/posts/{post_id}/video")
async def reupload_start(post_id: int, body: VideoIn, request: Request, db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_cm_user)):
    """Renvoyer la vidéo d'une publication qui n'est plus sur le serveur (pour l'archiver, relancer un brouillon
    TikTok…), ou la remplacer (`replace`) tant qu'aucune cible n'est partie (409 `already_released` sinon). Même
    découpage que la création : PUT …/video/parts/{n}, puis POST …/video/complete. Rotation à confirmer comme
    POST /posts (`confirm_rotation` dans le corps)."""
    post, tenant = await _get_post(db, user, post_id, lock=True)
    await _editable_post(db, tenant, post)
    if post.status != POST_READY:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette publication n'est pas prête : envoyez la vidéo par la création.")
    if not cm_posts.reuploadable(post):
        raise HTTPException(status.HTTP_409_CONFLICT, cm_posts.MEDIA_REMOVED_OTHER if post.media_removed_at
                            else "Seule la vidéo d'une publication vidéo peut être redéposée.")
    if body.replace:
        await cm_posts.check_replacement(db, post)
    elif cm.has_file(post.media_path):
        raise HTTPException(status.HTTP_409_CONFLICT, "La vidéo est encore sur le serveur : rien à renvoyer.")
    if body.video_size > cm.max_upload_bytes():
        raise HTTPException(413, f"Vidéo trop volumineuse ({settings.CM_MAX_UPLOAD_MB} Mo maximum).")
    cm.check_space(body.video_size)
    await cm_storage.check_create(db, tenant.org_id, tenant.owner_user_id, body.video_size,
                                  consent=_rotation_consent(request, body), owner_only=_owner_only(request, tenant))
    a = dict(post.archive or {})
    old = (a.get("upload") or {}).get("path")
    if old:
        cm.unlink_quiet(old)
    path = cm.media_dir() / f"{uuid.uuid4().hex}.part"
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    a["upload"] = {"path": str(path), "size": body.video_size, "received": 0, "replace": body.replace}
    post.archive = a
    await db.commit()
    return {"post_id": post.id, "part_size": cm.PART_SIZE, "part_count": -(-body.video_size // cm.PART_SIZE)}


def _upload_of(post: CmPost) -> dict:
    up = (post.archive or {}).get("upload")
    if not up or not os.path.exists(up.get("path") or ""):
        raise HTTPException(status.HTTP_409_CONFLICT, "Aucun renvoi de vidéo en cours : commencez par PUT /posts/{id}/video.")
    return up


@router.put("/posts/{post_id}/video/parts/{index}")
async def reupload_part(post_id: int, index: int, request: Request, db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_cm_user)):
    post, tenant = await _get_post(db, user, post_id, lock=True)
    await _editable_post(db, tenant, post)
    up = _upload_of(post)
    start, size = index * cm.PART_SIZE, up["size"]
    if index < 0 or start >= size:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Morceau hors limites.")
    expected = min(cm.PART_SIZE, size - start)
    content = await request.body()
    if len(content) != expected:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"Taille du morceau {index} incorrecte ({len(content)} octets, {expected} attendus).")
    if start + expected <= up["received"]:
        return {"ok": True, "received_bytes": up["received"]}
    if start != up["received"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Morceaux reçus dans le désordre : recommencez le renvoi.")
    with open(up["path"], "r+b") as f:
        f.seek(start)
        f.write(content)
    post.archive = {**post.archive, "upload": {**up, "received": start + expected}}
    await db.commit()
    return {"ok": True, "received_bytes": start + expected}


@router.post("/posts/{post_id}/video/complete")
async def reupload_complete(post_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user),
                            background: BackgroundTasks = None):
    """Vidéo renvoyée complète : vérifiée, remise à la publication ; archivée au prochain passage si elle a une ref.
    Remplacement : vérifiée pour chaque compte, l'ancienne retirée (vidéo YouTube envoyée à l'avance supprimée puis
    renvoyée par le planificateur ; 409 en gardant l'envoi si YouTube ne la laisse pas retirer)."""
    post, tenant = await _get_post(db, user, post_id, lock=True)
    await _editable_post(db, tenant, post)
    up = _upload_of(post)
    a = {k: v for k, v in post.archive.items() if k != "upload"}
    if up["received"] != up["size"] or os.path.getsize(up["path"]) != up["size"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "La vidéo n'a pas été entièrement reçue.")
    replace = bool(up.get("replace"))
    try:
        video = probe(up["path"])
        if replace:
            await cm_posts.check_replacement(db, post, video, up["size"])
    except (ProbeError, HTTPException) as e:
        cm.unlink_quiet(up["path"])
        post.archive = a
        await db.commit()
        if isinstance(e, HTTPException):
            raise
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Vidéo refusée : {e}.")
    if replace:
        await cm_posts.withdraw_sent_videos(db, post)
    old = post.media_path if replace else None
    final = up["path"][:-5] + ".mp4"
    os.replace(up["path"], final)
    post.media_path = final
    post.video_size = post.received_bytes = up["size"]
    post.mime_type, post.duration_sec = video.mime_type, round(video.duration_sec, 2)
    post.media_removed_at = post.media_removed_reason = None
    if replace and a.get("video_id"):
        a["video_stale"] = True                    # déjà rangée dans le Drive : renvoyée au passage suivant
    if (post.ref and not a.get("video_id")) or a.get("video_stale"):
        post.archive_state, post.archive_synced_at = "pending", None
        a["kept_since"] = cm.iso(utcnow())         # gardée 7 j au plus en attendant l'archivage
    post.archive = a
    stored = await cm_post_store.store_post_files(db, post, source=cm_post_store.SOURCE_COMPOSER, user_id=user.id)
    if old:
        await cm_post_store.release_paths(db, [old], "replaced")
    await _commit_stored(db, stored)
    cm.unlink_quiet(old)
    _preview_later(background, db, post.id)
    targets = await _visible_targets(db, tenant, post)
    _, names = await tenant_index(db, tenant)
    return _post_out(post, targets, names, user.id)


async def _cover_changed(db: AsyncSession, post: CmPost) -> None:
    """Couverture changée : les cibles publiées sur une plateforme qui se modifie en ligne la reçoivent (YouTube :
    miniature reposée)."""
    for t in (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id,
                                                      CmTarget.status == T_PUBLISHED))).scalars():
        adapter = platforms.find(t.platform)
        if adapter is not None and adapter.editable_online:
            await adapter.target_changed(db, t)


@router.put("/posts/{post_id}/cover")
async def upload_cover(post_id: int, request: Request, db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_cm_user), background: BackgroundTasks = None):
    """Couverture personnalisée (JPEG ou PNG, 8 Mo max), utilisée par Instagram (`cover_url`)."""
    post, tenant = await _get_post(db, user, post_id, lock=True)
    await _editable_post(db, tenant, post)
    cm_post_upload.refuse_cancelled(post)
    data = await request.body()
    stored = await cm_post_upload.write_cover(db, post, data, user.id)
    await _cover_changed(db, post)
    await _commit_stored(db, stored)
    _preview_later(background, db, post.id)
    return {"ok": True, "size": len(data)}


@router.post("/posts/{post_id}/upload-links")
async def post_upload_links(post_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Liens d'envoi signés (2 h) du fichier et de la couverture, pour un agent qui envoie sans session
    (services/cm_post_upload.py) : réservés à une personne qui peut utiliser le MCP de cm et modifier la
    publication."""
    post, tenant = await _get_post(db, user, post_id)
    await _editable_post(db, tenant, post)
    await cm_post_upload.require_mcp_access(db, user)
    return cm_post_upload.links(post, user.id)


async def _post_by_link(db: AsyncSession, post_id: int, target: str, uid: int, exp: int,
                        sig: str) -> tuple[User, CmPost]:
    user = await cm_post_upload.link_user(db, uid, post_id, target, exp, sig)
    post, tenant = await _get_post(db, user, post_id, lock=True)
    await _editable_post(db, tenant, post)
    return user, post


@router.put("/uploads/{post_id}/{target}/parts/{index}")
async def upload_part_by_link(post_id: int, target: str, index: int, request: Request,
                              uid: int = Query(...), exp: int = Query(...), sig: str = Query(..., max_length=128),
                              db: AsyncSession = Depends(get_db)):
    """Morceau `index` par lien d'envoi signé (`parts_url` de POST /posts/{id}/upload-links), sans session : mêmes
    règles que PUT /posts/{id}/parts/{n} (`target` = main) ou PUT /posts/{id}/items/{i}/parts/{n} (`item-<i>`)."""
    item = cm_post_upload.part_target(target)
    _, post = await _post_by_link(db, post_id, target, uid, exp, sig)
    content = await request.body()
    if item is None:
        received = await cm_post_upload.write_part(db, post, index, content)
    else:
        received = await cm_post_upload.write_item_part(db, post, item, index, content)
    return {"ok": True, "received_bytes": received}


@router.put("/uploads/{post_id}/cover")
async def upload_cover_by_link(post_id: int, request: Request, uid: int = Query(...), exp: int = Query(...),
                               sig: str = Query(..., max_length=128), db: AsyncSession = Depends(get_db),
                               background: BackgroundTasks = None):
    """Couverture par lien d'envoi signé (`cover_url`), sans session : mêmes règles que PUT /posts/{id}/cover."""
    user, post = await _post_by_link(db, post_id, cm_post_upload.COVER, uid, exp, sig)
    cm_post_upload.refuse_cancelled(post)
    data = await request.body()
    stored = await cm_post_upload.write_cover(db, post, data, user.id)
    await _cover_changed(db, post)
    await _commit_stored(db, stored)
    _preview_later(background, db, post.id)
    return {"ok": True, "size": len(data)}
