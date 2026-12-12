"""cm.chapote.fr — bibliothèque : vidéos des dossiers Google Drive partagés avec le robot.

Même authentification et mêmes règles de tenant que routers/cm.py (session ou jeton de la
routine ; `org_id` absent = espace perso ; ressource d'un autre tenant = 404).

  GET    /api/cm/library/robot             adresse du robot à qui partager les dossiers
  GET    /api/cm/sources                   dossiers reliés
  POST   /api/cm/sources                   relier un dossier (lien) -> vérifié et relu tout de suite
  PATCH  /api/cm/sources/{id}              groupe par défaut, rangement dans « Publié »
  POST   /api/cm/sources/{id}/scan         relire maintenant
  DELETE /api/cm/sources/{id}              retirer (publications à venir de ses vidéos annulées)
  GET    /api/cm/assets                    vidéos (filtre dossier / état / recherche, pagination)
  GET    /api/cm/assets/{id}
  PATCH  /api/cm/assets/{id}               titre, légende
  GET    /api/cm/assets/{id}/thumbnail     miniature (relayée depuis Drive)

  GET    /api/cm/drive/archive         Drive d'archivage de l'espace (connexion drive.file)
  POST   /api/cm/drive/oauth/start     -> adresse Google ; POST /api/cm/drive/oauth/exchange {code, state}
  DELETE /api/cm/drive/archive         déconnecter (les fichiers déjà archivés restent dans le Drive)

Publier une vidéo de la bibliothèque : POST /api/cm/posts avec `asset_id` (routers/cm.py).
"""
import uuid
from datetime import timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from jose import JWTError, jwt
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.services.cm_launch import gate as cm_launch_gate
from src.core.config import settings
from src.core.database import get_db
from src.core.security import _encode
from src.core.time import utcnow
from src.models.cm import CmAsset, CmGoogleIdentity, CmGroup, CmPost, CmProposal, CmSource
from src.models.user import User
from src.routers.cm import _capture_account_scope, _same, get_cm_user
from src.routers.tiktok import Tenant, _tenant, _tenant_of
from src.services import cm_access
from src.services import cm_archive
from src.services import cm_service as cm
from src.services import cm_paging as paging
from src.services import cm_library as lib
from src.services import gdrive_service as gd
from src.services.google_oauth import GoogleAuthError, verify_google_id_token
from src.services.rate_limit import RateLimiter, SingleUseTokens

router = APIRouter(prefix="/api/cm", tags=["cm-library"], dependencies=[Depends(cm_launch_gate), Depends(_capture_account_scope)])

link_limiter = RateLimiter("rl:cmsrclink:", 30, 3600)
scan_limiter = RateLimiter("rl:cmsrcscan:", 20, 3600)
ident_limiter = RateLimiter("rl:cmgident:", 20, 3600)
analyze_limiter = RateLimiter("rl:cmanalyze:", 20, 3600)


async def _source(db: AsyncSession, tenant: Tenant, source_id: int) -> CmSource:
    s = await db.get(CmSource, source_id)
    if s is None or s.revoked_at is not None or not _same(s, tenant) or not cm_access.group_allowed(tenant, s.group_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dossier introuvable")
    return s


FOLDER_ROLE = "Votre niveau sur le groupe de ce dossier ({}) ne permet pas de modifier ses vidéos."


def _require_folder_edit(tenant: Tenant, src: CmSource) -> None:
    """Écrire dans un dossier (vidéos, relecture, brouillons) : « Peut publier » ou Admin sur le groupe auquel il est
    rattaché. Dans un tiroir partagé, le rôle sur le tiroir (le plus haut de mes groupes) ne suffit pas : « Peut
    publier » sur le groupe A ne donne rien sur le dossier du groupe B partagé en « Lecture seule »."""
    cm_access.require(tenant, "edit")
    if getattr(tenant, "group_ids", None) is None:
        return                          # tout le tiroir : le rôle vérifié ci-dessus vaut pour chaque dossier
    role = cm_access.role_for_group(tenant, src.group_id) if src.group_id is not None else "viewer"
    if cm_access.LEVEL.get(role, 0) < 1:
        raise HTTPException(status.HTTP_403_FORBIDDEN, FOLDER_ROLE.format(cm_access.ROLE_LABEL.get(role, role)))


def _visible_sources_clause(tenant: Tenant):
    """Condition SQL « brouillon d'un dossier d'un de mes groupes » (None : tous ceux du tiroir)."""
    if getattr(tenant, "group_ids", None) is None:
        return None
    return CmProposal.source_id.in_(select(CmSource.id).where(CmSource.group_id.in_(tenant.group_ids or [-1])))


def _editable_sources_clause(tenant: Tenant):
    """Condition SQL « brouillon d'un dossier où je peux écrire » (None : tous ceux du tiroir)."""
    if getattr(tenant, "group_ids", None) is None:
        return None
    groups = [g for g in tenant.group_ids if cm_access.LEVEL.get(cm_access.role_for_group(tenant, g), 0) >= 1]
    return CmProposal.source_id.in_(select(CmSource.id).where(CmSource.group_id.in_(groups or [-1])))


async def _check_group(db: AsyncSession, tenant: Tenant, group_id: Optional[int]) -> Optional[int]:
    if group_id is None:
        return None
    g = await db.get(CmGroup, group_id)
    if g is None or not _same(g, tenant):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Groupe introuvable")
    return g.id


@router.get("/library/robot")
async def robot(user: User = Depends(get_cm_user)):
    return {"enabled": gd.is_enabled(), "email": gd.robot_email()}


# --------------------------------------------------------------------------
# Adresses Google associées (relier automatiquement les dossiers partagés)
# --------------------------------------------------------------------------

async def _identities_out(db: AsyncSession, user: User) -> dict:
    rows = (await db.execute(select(CmGoogleIdentity).where(CmGoogleIdentity.user_id == user.id)
                             .order_by(CmGoogleIdentity.created_at))).scalars().all()
    return {
        "account_email": user.email,
        # Les dossiers partagés depuis une de ces adresses vont toujours dans mon tiroir.
        "identities": [{"id": i.id, "email": i.email, "created_at": i.created_at.isoformat() + "Z"} for i in rows],
    }


@router.get("/google-identities")
async def list_identities(db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    return await _identities_out(db, user)


class IdentityIn(BaseModel):
    credential: str = Field(min_length=20, max_length=8000)   # ID token Google (Google Identity Services)
    org_id: Optional[int] = None                               # anciens clients : tiroir où il faut être admin


@router.post("/google-identities")
async def add_identity(body: IdentityIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Associe une adresse Google PROUVÉE par Google (ID token vérifié : signature, audience,
    adresse vérifiée) : les dossiers partagés au robot depuis cette adresse sont reliés tout seuls."""
    if not await ident_limiter.check(f"{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop d’essais : réessayez dans une heure.")
    if body.org_id is not None:                       # anciens clients : seulement mon tiroir (404 ou 403 sinon)
        cm_access.require(await _tenant(db, user, body.org_id), "admin")
    try:
        claims = await verify_google_id_token(body.credential)
    except GoogleAuthError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Connexion Google refusée : {e}")
    email = claims["email"].strip().lower()
    row = (await db.execute(select(CmGoogleIdentity).where(CmGoogleIdentity.email == email))).scalar_one_or_none()
    if row is not None and row.user_id != user.id:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Cette adresse Google est déjà associée à un autre compte Chapote.")
    if row is None:
        row = CmGoogleIdentity(user_id=user.id, email=email)
        db.add(row)
    row.google_sub = claims.get("sub")
    await db.commit()
    return await _identities_out(db, user)


@router.delete("/google-identities/{identity_id}")
async def remove_identity(identity_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    row = await db.get(CmGoogleIdentity, identity_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Adresse introuvable")
    await db.delete(row)
    await db.commit()
    return await _identities_out(db, user)


@router.get("/sources")
async def list_sources(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    rows = (await db.execute(select(CmSource).where(tenant.where(CmSource), CmSource.revoked_at.is_(None))
                             .order_by(CmSource.created_at))).scalars().all()
    rows = [r for r in rows if cm_access.group_allowed(tenant, r.group_id)]
    counts = await lib.source_counts(db, [s.id for s in rows])
    return [lib.source_out(s, counts.get(s.id)) for s in rows]


class SourceIn(BaseModel):
    org_id: Optional[int] = None
    url: str = Field(min_length=5, max_length=1000)
    group_id: Optional[int] = None


DRIVE_CLOSED_MESSAGE = "Google Drive n'est plus proposé : vos médias sont rangés par Chapote."
DRIVE_RECONNECT_MESSAGE = "Aucun Drive relié : reconnectez votre Drive pour régler son stockage."


async def _require_drive(db: AsyncSession, tenant) -> None:
    """Relier un Drive reste possible seulement pour un tiroir qui en a déjà relié un (stockage ou dossier)."""
    if not await cm_archive.drive_available(db, tenant.org_id, tenant.owner_user_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "drive_closed", "message": DRIVE_CLOSED_MESSAGE})


@router.post("/sources")
async def add_source(body: SourceIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, body.org_id)
    cm_access.require(tenant, "admin")
    await _require_drive(db, tenant)
    if not await link_limiter.check(f"{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop d’essais : réessayez dans une heure.")
    group_id = await _check_group(db, tenant, body.group_id)
    src = await lib.link_source(db, tenant, user, body.url, group_id)
    result = await lib.scan_source(db, src)
    counts = await lib.source_counts(db, [src.id])
    return {**lib.source_out(src, counts.get(src.id)), "scan": result}


class SourcePatch(BaseModel):
    group_id: Optional[int] = None
    clear_group: bool = False
    move_published: Optional[bool] = None


@router.patch("/sources/{source_id}")
async def update_source(source_id: int, body: SourcePatch, org_id: Optional[int] = Query(None),
                        db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "admin")
    src = await _source(db, tenant, source_id)
    if body.clear_group:
        src.group_id = None
    elif body.group_id is not None:
        src.group_id = await _check_group(db, tenant, body.group_id)
    if body.move_published is not None:
        if body.move_published and src.role != "writer":
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                "Pour ranger les vidéos publiées, partagez le dossier avec le robot en Éditeur.")
        src.move_published = body.move_published
    await db.commit()
    counts = await lib.source_counts(db, [src.id])
    return lib.source_out(src, counts.get(src.id))


@router.post("/sources/{source_id}/scan")
async def scan_now(source_id: int, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                   user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "edit")
    src = await _source(db, tenant, source_id)
    _require_folder_edit(tenant, src)
    if not await scan_limiter.check(f"{src.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Dossier relu il y a peu : réessayez dans quelques minutes.")
    result = await lib.scan_source(db, src)
    counts = await lib.source_counts(db, [src.id])
    return {**lib.source_out(src, counts.get(src.id)), "scan": result}


@router.delete("/sources/{source_id}")
async def remove_source(source_id: int, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "admin")
    src = await _source(db, tenant, source_id)
    from src.models.cm import CmDriveLink
    if (await db.execute(select(CmDriveLink.id).where(CmDriveLink.source_id == src.id,
                                                      CmDriveLink.revoked_at.is_(None)).limit(1))).first():
        # Dossier d'archives du stockage : les vidéos des publications y sont rangées, cm les y relit pour publier.
        # Le retirer annulait toutes les publications à venir dont la vidéo n'est plus sur le serveur.
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "storage_folder", "message":
                            "C'est le dossier où Chapote range vos vidéos (Stockage) : il ne peut pas être retiré de la "
                            "bibliothèque. Pour changer de Drive, passez par Réglages → Stockage."})
    src.revoked_at = utcnow()
    await lib.cancel_pending_of_source(db, src.id)
    await db.commit()
    return {"ok": True, "hint": "Vous pouvez aussi retirer le robot du partage du dossier dans Google Drive."}


ASSET_SORTS = {"recent": "dt", "name": "str", "duration": "float", "size": "int"}


@router.get("/assets")
async def list_assets(response: Response, org_id: Optional[int] = Query(None), source_id: Optional[int] = None,
                      state: Literal["all", "new", "used"] = "all", q: Optional[str] = Query(None, max_length=100),
                      sort: Literal["recent", "name", "duration", "size"] = "recent",
                      order: Optional[Literal["asc", "desc"]] = None,
                      limit: int = Query(40, ge=1, le=100), cursor: Optional[str] = Query(None, max_length=300),
                      folder: Optional[str] = Query(None, max_length=500),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Vidéos de la bibliothèque (`folder` : seulement celles de ce sous-dossier, « » = à la racine du dossier relié) : recherche (nom, titre, légende, dossier), tri dans les deux sens,
    pages par curseur. En SQL (index d'expression) pour tenir sur de très gros dossiers."""
    tenant = await _tenant(db, user, org_id)
    sources = {s.id: s for s in (await db.execute(select(CmSource).where(
        tenant.where(CmSource), CmSource.revoked_at.is_(None)))).scalars().all() if cm_access.group_allowed(tenant, s.group_id)}
    if source_id is not None and source_id not in sources:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dossier introuvable")
    ids = [source_id] if source_id is not None else list(sources)
    if not ids:
        return []
    order = order or ("asc" if sort == "name" else "desc")
    col = {"recent": CmAsset.drive_created_at, "name": func.lower(func.coalesce(CmAsset.title, CmAsset.name)),
           "duration": CmAsset.duration_sec, "size": CmAsset.size}[sort]
    key = paging.nulls_last(col, ASSET_SORTS[sort], order).label("_k")
    stmt = select(CmAsset, key).where(CmAsset.source_id.in_(ids), CmAsset.removed_at.is_(None))
    if folder is not None:
        f = folder.strip("/")
        stmt = stmt.where(CmAsset.folder_path == f if f else or_(CmAsset.folder_path.is_(None), CmAsset.folder_path == ""))
    used = select(CmPost.id).where(CmPost.asset_id == CmAsset.id).exists()
    elsewhere = CmAsset.kind.in_(("published", "routine", "waiting"))   # gérées par l'outil de publication
    if state == "new":
        stmt = stmt.where(~used, ~elsewhere | CmAsset.kind.is_(None))
    elif state == "used":
        stmt = stmt.where(used | elsewhere)
    pattern = paging.like(q)
    if pattern:
        stmt = stmt.where(or_(*(c.ilike(pattern, escape="\\") for c in
                                (CmAsset.name, CmAsset.title, CmAsset.caption, CmAsset.folder_path))))
    stmt = paging.apply(stmt, key, ASSET_SORTS[sort], CmAsset.id, order, cursor, limit)
    rows = paging.page(response, list((await db.execute(stmt)).all()), limit, lambda r: r[1], lambda r: r[0].id, cursor)
    rows = [a for a, _ in rows]
    usage = await lib.usage_of(db, [a.id for a in rows])
    return [lib.asset_out(a, sources.get(a.source_id), usage.get(a.id)) for a in rows]


@router.get("/sources/{source_id}/folders")
async def source_folders(source_id: int, path: str = Query("", max_length=500), org_id: Optional[int] = Query(None),
                         db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Vue « comme dans le Drive » : les sous-dossiers directs de `path` dans un dossier relié, avec le
    nombre de vidéos de chacun (sous-dossiers compris), et le nombre de vidéos posées directement dans `path`."""
    tenant = await _tenant(db, user, org_id)
    src = await db.get(CmSource, source_id)
    if src is None or src.revoked_at is not None or not _same(src, tenant) or not cm_access.group_allowed(tenant, src.group_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dossier introuvable")
    base = path.strip("/")
    rows = (await db.execute(select(func.coalesce(CmAsset.folder_path, ""), func.count()).where(
        CmAsset.source_id == source_id, CmAsset.removed_at.is_(None)).group_by(CmAsset.folder_path))).all()
    here, children = 0, {}
    for fp, n in rows:
        fp = (fp or "").strip("/")
        if fp == base:
            here += n
            continue
        if base and not fp.startswith(base + "/"):
            continue
        rest = fp[len(base) + 1:] if base else fp
        name = rest.split("/", 1)[0]
        children[name] = children.get(name, 0) + n
    folders = [{"name": k, "path": f"{base}/{k}" if base else k, "videos": v}
               for k, v in sorted(children.items(), key=lambda kv: kv[0].lower())]
    return {"source_id": source_id, "name": src.name, "path": base, "videos": here, "folders": folders}


@router.get("/library/elsewhere")
async def library_elsewhere(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                            user: User = Depends(get_cm_user)):
    """Bibliothèque vide ici : les autres tiroirs que voit la personne (partagés avec elle) qui ont des vidéos
    (identifiant, nombre), pour lui montrer où sont les dossiers Drive au lieu d'un simple « aucune vidéo »."""
    from src.services import cm_access as acc
    here = await _tenant(db, user, org_id)
    out = []
    for t in await acc._all_tenants(db, user):
        if t.key == here.key:
            continue
        ids = [s.id for s in (await db.execute(select(CmSource).where(t.where(CmSource), CmSource.revoked_at.is_(None)))).scalars()
               if acc.group_allowed(t, s.group_id)]
        if not ids:
            continue
        n = (await db.execute(select(func.count()).select_from(CmAsset).where(
            CmAsset.source_id.in_(ids), CmAsset.removed_at.is_(None)))).scalar() or 0
        if n:
            out.append({"org_id": t.space_id, "folders": len(ids), "videos": n})
    return out


async def _asset(db: AsyncSession, tenant: Tenant, asset_id: int) -> tuple[CmAsset, CmSource]:
    row = (await db.execute(select(CmAsset, CmSource).join(CmSource, CmSource.id == CmAsset.source_id)
                            .where(CmAsset.id == asset_id))).first()
    if row is None or row[1].revoked_at is not None or not _same(row[1], tenant) \
            or not cm_access.group_allowed(tenant, row[1].group_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vidéo introuvable")
    return row[0], row[1]


@router.get("/assets/{asset_id}")
async def get_asset(asset_id: int, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                    user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    a, src = await _asset(db, tenant, asset_id)
    usage = await lib.usage_of(db, [a.id])
    return lib.asset_out(a, src, usage.get(a.id))


class AssetPatch(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    caption: Optional[str] = Field(default=None, max_length=5000)


@router.patch("/assets/{asset_id}")
async def update_asset(asset_id: int, body: AssetPatch, org_id: Optional[int] = Query(None),
                       db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "edit")
    a, src = await _asset(db, tenant, asset_id)
    _require_folder_edit(tenant, src)
    if body.title is not None:
        a.title = body.title.strip() or None
    if body.caption is not None:
        a.caption = body.caption or None
        a.caption_from = "user"          # le .txt du Drive ne l'écrase plus
    await db.commit()
    usage = await lib.usage_of(db, [a.id])
    return lib.asset_out(a, src, usage.get(a.id))


@router.get("/assets/{asset_id}/stream")
async def stream_asset(asset_id: int, request: Request, org_id: Optional[int] = Query(None),
                       db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Lire la vidéo dans cm (lecteur intégré), sans passer par Google Drive.
    Sans org_id (lien `stream` de la vidéo, mis tel quel dans <video>) : l'espace se déduit du dossier, comme la miniature."""
    if org_id is not None:
        tenant = await _tenant(db, user, org_id)
        a, _ = await _asset(db, tenant, asset_id)
    else:
        row = (await db.execute(select(CmAsset, CmSource).join(CmSource, CmSource.id == CmAsset.source_id)
                                .where(CmAsset.id == asset_id))).first()
        t = await _tenant_of(db, user, row[1]) if row is not None and row[1].revoked_at is None else None
        if t is None or not cm_access.group_allowed(t, row[1].group_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Vidéo introuvable")
        a = row[0]
    try:
        code, headers, body = await gd.open_stream(a.file_id, request.headers.get("range"))
    except gd.DriveError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND if e.code in ("not_shared", "not_found") else 502, e.describe())
    headers = {**headers, "Accept-Ranges": "bytes", "Cache-Control": "private, max-age=300"}
    media = headers.pop("content-type", None) or a.mime_type or "video/mp4"
    return StreamingResponse(body, status_code=206 if code == 206 else 200, media_type=media, headers=headers)


@router.get("/assets/{asset_id}/thumbnail")
async def asset_thumbnail(asset_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Sans org_id (utilisée dans <img>) : l'accès se déduit du dossier (membre de son espace)."""
    row = (await db.execute(select(CmAsset, CmSource).join(CmSource, CmSource.id == CmAsset.source_id)
                            .where(CmAsset.id == asset_id))).first()
    t = await _tenant_of(db, user, row[1]) if row is not None and row[1].revoked_at is None else None
    if t is None or not cm_access.group_allowed(t, row[1].group_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vidéo introuvable")
    a = row[0]
    if not a.thumbnail_link:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pas de miniature")
    try:
        data, ctype = await gd.thumbnail(a.thumbnail_link)
    except gd.DriveError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Miniature indisponible")
    if not ctype.startswith("image/"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Miniature indisponible")
    return Response(content=data, media_type=ctype, headers={"Cache-Control": "private, max-age=3600"})



# --------------------------------------------------------------------------
# Brouillons automatiques : recette par dossier, propositions à valider
# --------------------------------------------------------------------------

async def _names(db: AsyncSession, tenant: Tenant) -> tuple[dict[str, str], dict[str, str]]:
    accounts = {f"{p}:{a.id}": cm.account_name(p, a) for p, a in await cm.tenant_accounts(db, tenant)}
    groups = {f"group:{g.id}": g.name for g in (await db.execute(select(CmGroup).where(tenant.where(CmGroup)))).scalars()}
    return accounts, groups


async def _examples(db: AsyncSession, tenant: Tenant, src: CmSource, recipe: dict, n: int = 4) -> list[dict]:
    from src.services import cm_recipe
    accounts, groups = await _names(db, tenant)
    members = await cm_recipe.group_members(db, tenant.where(CmGroup))
    rows = (await db.execute(select(CmAsset).where(CmAsset.source_id == src.id, CmAsset.removed_at.is_(None))
                             .order_by(CmAsset.drive_created_at.desc().nulls_last(), CmAsset.id.desc()).limit(n))).scalars().all()
    out = []
    for a in rows:
        got = cm_recipe.apply(recipe, a, members, members.get(src.group_id, []) if src.group_id else [])
        out.append({"asset_id": a.id, "path": "/".join(x for x in (a.folder_path, a.name) if x),
                    "accounts": [accounts.get(k, k) for k in got["accounts"]], "folder": got["folder"],
                    "scheduled_at": cm.iso(got["scheduled_at"]), "when_from": got["when_from"],
                    "title": got["title"], "caption": (got["caption"] or "")[:160] or None, "cover": bool(a.cover_file_id)})
    return out


@router.post("/sources/{source_id}/analyze")
async def analyze_source(source_id: int, org_id: Optional[int] = Query(None),
                         db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Comprend le rangement du dossier (noms et chemins seulement) et propose une recette."""
    from src.services import cm_recipe
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "admin")
    src = await _source(db, tenant, source_id)
    if not await analyze_limiter.check(f"{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop d'analyses : réessayez dans une heure.")
    assets = (await db.execute(select(CmAsset).where(CmAsset.source_id == src.id, CmAsset.removed_at.is_(None))
                               .order_by(CmAsset.drive_created_at.desc().nulls_last()).limit(150))).scalars().all()
    paths = ["/".join(x for x in (a.folder_path, a.name) if x) for a in assets]
    extra = [f"{'/'.join(x for x in (a.folder_path, 'légende.txt') if x)}" for a in assets if a.sidecar_file_id][:40]
    extra += [f"{'/'.join(x for x in (a.folder_path, 'couverture.jpg') if x)}" for a in assets if a.cover_file_id][:40]
    accounts, groups = await _names(db, tenant)
    valid = set(accounts) | set(groups)
    folders = {str(lvl): sorted({p.split("/")[lvl - 1] for p in paths if p.count("/") >= lvl})[:200] for lvl in (1, 2, 3)}
    answer = await cm_recipe.ask_gemini("\n".join(paths + extra), accounts, groups) if paths else None
    engine = "gemini" if answer else "regles"
    recipe = cm_recipe.clean(answer, valid) if answer else cm_recipe.heuristic(paths, accounts, groups)
    explanation = (answer or {}).get("explication") if answer else None
    return {"engine": engine, "recipe": recipe, "explanation": (explanation or "")[:400] or None,
            "examples": await _examples(db, tenant, src, recipe), "folders": folders,
            "accounts": [{"key": k, "name": v} for k, v in accounts.items()],
            "groups": [{"key": k, "name": v} for k, v in groups.items()],
            "patterns": cm_recipe.PATTERN_LABEL, "videos": len(paths)}


class RecipeIn(BaseModel):
    recipe: dict
    auto_drafts: bool = True
    backlog: bool = False             # aussi pour les vidéos déjà dans le dossier


@router.post("/sources/{source_id}/recipe/preview")
async def preview_recipe(source_id: int, body: RecipeIn, org_id: Optional[int] = Query(None),
                         db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    from src.services import cm_recipe
    tenant = await _tenant(db, user, org_id)
    src = await _source(db, tenant, source_id)
    accounts, groups = await _names(db, tenant)
    recipe = cm_recipe.clean(body.recipe, set(accounts) | set(groups))
    return {"recipe": recipe, "examples": await _examples(db, tenant, src, recipe)}


@router.put("/sources/{source_id}/recipe")
async def save_recipe(source_id: int, body: RecipeIn, org_id: Optional[int] = Query(None),
                      db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    from src.services import cm_recipe
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "admin")
    src = await _source(db, tenant, source_id)
    accounts, groups = await _names(db, tenant)
    src.recipe = cm_recipe.clean(body.recipe, set(accounts) | set(groups))
    if body.auto_drafts and not src.auto_drafts:
        src.drafts_since = None if body.backlog else utcnow()
    src.auto_drafts = body.auto_drafts
    await db.commit()
    proposed = await cm_recipe.propose(db, src)
    return {"source": lib.source_out(src), "proposed": proposed}


async def _proposal_out(db: AsyncSession, p: CmProposal, names: dict[str, str], uid: Optional[int] = None) -> dict:
    a = await db.get(CmAsset, p.asset_id)
    src = await db.get(CmSource, p.source_id)
    return {"id": p.id, "org_id": cm_access.space_of(p, uid), "status": p.status, "title": p.title, "caption": p.caption,
            "scheduled_at": cm.iso(p.scheduled_at), "when_from": p.when_from,
            "accounts": [{"key": k, "name": names.get(k), "platform": k.split(":")[0]} for k in p.accounts or [] if k in names],
            "asset": lib.asset_out(a, src) if a else None, "created_at": cm.iso(p.created_at),
            "options": p.options or {}, "origin": p.origin or "auto"}


async def _proposal_scope(db: AsyncSession, tenant: Tenant, group_id: Optional[int]):
    """Filtre SQL des brouillons qui visent au moins un compte du groupe / du compte choisi (ou None)."""
    from sqlalchemy import cast
    from sqlalchemy.dialects.postgresql import ARRAY, JSONB
    from sqlalchemy import String as _S, literal
    from src.routers.cm import _ACCOUNT_SCOPE, _tenant_index
    if group_id is None and _ACCOUNT_SCOPE.get() is None and not getattr(tenant, "multi", False):
        return None
    accounts, _ = await _tenant_index(db, tenant, group_id)
    keys = [f"{p}:{a.id}" for p, a in accounts] or ["-"]
    return cast(CmProposal.accounts, JSONB).has_any(literal(keys, ARRAY(_S)))


@router.get("/proposals")
async def list_proposals(response: Response, org_id: Optional[int] = Query(None), group_id: Optional[int] = Query(None),
                         limit: int = Query(30, ge=1, le=100), cursor: Optional[str] = Query(None, max_length=300),
                         db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Brouillons à valider (heure proposée d'abord) ; filtrés par groupe / compte s'il y en a un."""
    tenant = await _tenant(db, user, org_id)
    key = paging.nulls_last(CmProposal.scheduled_at, "dt", "asc").label("_k")
    stmt = select(CmProposal, key).where(tenant.where(CmProposal), CmProposal.status == "open")
    scope = await _proposal_scope(db, tenant, group_id)
    if scope is not None:
        stmt = stmt.where(scope)
    stmt = paging.apply(stmt, key, "dt", CmProposal.id, "asc", cursor, limit)
    rows = paging.page(response, list((await db.execute(stmt)).all()), limit, lambda r: r[1], lambda r: r[0].id, cursor)
    accounts, _ = await _names(db, tenant)
    out = []
    for p, _ in rows:
        src = await db.get(CmSource, p.source_id)
        if src is None or not cm_access.group_allowed(tenant, src.group_id):
            continue
        out.append(await _proposal_out(db, p, accounts, user.id))
    return out


@router.get("/proposals/count")
async def count_proposals(org_id: Optional[int] = Query(None), group_id: Optional[int] = Query(None),
                          db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Brouillons à valider ; avec un groupe ou un compte (barre de filtres), seulement ceux qui le visent."""
    tenant = await _tenant(db, user, org_id)
    base = [tenant.where(CmProposal), CmProposal.status == "open"]
    visible = _visible_sources_clause(tenant)
    if visible is not None:
        base.append(visible)
    conds = list(base)
    scope = await _proposal_scope(db, tenant, group_id)
    if scope is not None:
        conds.append(scope)
    total = (await db.execute(select(func.count()).select_from(CmProposal).where(*conds))).scalar() or 0
    # Par groupe (pour cacher l'onglet « À valider » d'un groupe sans brouillon).
    from sqlalchemy import String as _S, cast, literal
    from sqlalchemy.dialects.postgresql import ARRAY, JSONB
    from src.models.cm import CmGroupAccount
    by_group = {}
    for g in (await db.execute(select(CmGroup).where(tenant.where(CmGroup)))).scalars():
        if not cm_access.group_allowed(tenant, g.id) and not getattr(tenant, "multi", False):
            continue
        keys = [f"{p}:{a}" for p, a in (await db.execute(select(CmGroupAccount.platform, CmGroupAccount.account_id)
                                                          .where(CmGroupAccount.group_id == g.id))).all()
                if cm_access.account_allowed(tenant, p, a)]
        if not keys:
            continue
        by_group[str(g.id)] = (await db.execute(select(func.count()).select_from(CmProposal).where(
            *base,
            cast(CmProposal.accounts, JSONB).has_any(literal(keys, ARRAY(_S)))))).scalar() or 0
    return {"open": total, "by_group": by_group}


async def _proposal(db: AsyncSession, tenant: Tenant, proposal_id: int) -> CmProposal:
    p = await db.get(CmProposal, proposal_id)
    src = await db.get(CmSource, p.source_id) if p is not None and _same(p, tenant) else None
    if src is None or not cm_access.group_allowed(tenant, src.group_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brouillon introuvable")
    return p


@router.get("/proposals/{proposal_id}")
async def get_proposal(proposal_id: int, org_id: Optional[int] = Query(None),
                       db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    tenant = None
    if org_id is None:
        # Lien d'un brouillon de l'assistant (/brouillon/12) : l'espace n'est pas dans l'adresse, on prend
        # celui du brouillon s'il est accessible (sinon 404 comme pour tout brouillon d'un autre espace).
        row = await db.get(CmProposal, proposal_id)
        tenant = await _tenant_of(db, user, row) if row is not None else None
    if tenant is None:
        tenant = await _tenant(db, user, org_id)
    accounts, _ = await _names(db, tenant)
    out = await _proposal_out(db, await _proposal(db, tenant, proposal_id), accounts, user.id)
    out["org_id"] = tenant.space_id
    return out


class ArchiveIn(BaseModel):
    source_id: Optional[int] = None


@router.post("/proposals/archive")
async def archive_proposals(body: ArchiveIn, org_id: Optional[int] = Query(None), group_id: Optional[int] = Query(None),
                            db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Range en archive tous les brouillons « à valider » (de la sélection, ou d'un dossier) : rien n'est publié,
    les vidéos restent dans la bibliothèque et ne sont plus proposées."""
    from sqlalchemy import update as sa_update
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "edit")
    conds = [tenant.where(CmProposal), CmProposal.status == "open"]
    if body.source_id is not None:
        _require_folder_edit(tenant, await _source(db, tenant, body.source_id))
        conds.append(CmProposal.source_id == body.source_id)
    editable = _editable_sources_clause(tenant)       # tiroir partagé : seulement les dossiers de mes groupes modifiables
    if editable is not None:
        conds.append(editable)
    scope = await _proposal_scope(db, tenant, group_id)
    if scope is not None:
        conds.append(scope)
    res = await db.execute(sa_update(CmProposal).where(*conds).values(status="archived", updated_at=utcnow())
                           .execution_options(synchronize_session=False))
    await db.commit()
    return {"archived": res.rowcount or 0}


class LaunchIn(BaseModel):
    s: str = Field(min_length=10, max_length=100)


@router.post("/proposals/{proposal_id}/launch")
async def launch_proposal(proposal_id: int, body: LaunchIn, db: AsyncSession = Depends(get_db),
                          user: User = Depends(get_cm_user)):
    """« Lancer la programmation » depuis le lien donné par l'Assistant : programme le brouillon tel quel.
    Le lien est signé par le serveur, lié au brouillon et à la personne, et ne vaut plus si le brouillon a changé ;
    la publication passe par exactement les mêmes vérifications qu'une publication faite à la main."""
    import hmac as _hmac
    from src.routers.cm import PostIn, TargetIn, create_post
    from src.services.cm_assistant_drafts import launch_sig
    p = await db.get(CmProposal, proposal_id)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brouillon introuvable")
    tenant = await _tenant_of(db, user, p)
    if tenant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brouillon introuvable")
    await _proposal(db, tenant, proposal_id)
    cm_access.require(tenant, "edit")
    if not _hmac.compare_digest(body.s, launch_sig(p.id, user.id, p.updated_at)):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Ce lien ne correspond plus au brouillon (il a été modifié) : ouvrez le brouillon pour le vérifier.")
    if p.status != "open":
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce brouillon a déjà été programmé ou écarté.")
    asset = await db.get(CmAsset, p.asset_id)
    opts = p.options or {}
    from datetime import timezone as _tz
    when = p.scheduled_at.replace(tzinfo=_tz.utc) if p.scheduled_at else None
    targets = [TargetIn(platform=k.split(":")[0], account_id=int(k.split(":")[1]), scheduled_at=when,
                        options=opts.get(k) or {}) for k in (p.accounts or [])]
    if not targets:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ce brouillon ne vise aucun compte : ouvrez-le pour choisir.")
    # Tiroir du brouillon tel que create_post l'attend (null = le mien, -N = celui de la personne N).
    body_post = PostIn(org_id=tenant.space_id, title=(p.title or (asset.title if asset else None) or "Vidéo")[:200],
                       caption=p.caption or "", asset_id=p.asset_id, targets=targets)
    out = await create_post(body_post, db=db, user=user)
    p = await db.get(CmProposal, proposal_id)
    if p is not None and p.status == "open":
        p.status = "used"
        await db.commit()
    return out


@router.post("/proposals/{proposal_id}/dismiss")
async def dismiss_proposal(proposal_id: int, org_id: Optional[int] = Query(None),
                           db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Écarte le brouillon (la vidéo reste dans la bibliothèque, elle ne sera plus proposée)."""
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "edit")
    p = await _proposal(db, tenant, proposal_id)
    _require_folder_edit(tenant, await db.get(CmSource, p.source_id))
    p.status = "dismissed"
    await db.commit()
    return {"ok": True}


# --------------------------------------------------------------------------
# Drive d'archivage (publications de l'outil rangées par cm, cm_archive)
# --------------------------------------------------------------------------

DRIVE_STATE_SCOPE = "cm_drive_oauth"
drive_state_store = SingleUseTokens("rl:cmdrivestate:", 600)
drive_oauth_limiter = RateLimiter("rl:cmdriveoauth:", 20, 3600)
_BAD_DRIVE_STATE = "Lien de connexion Google Drive invalide ou expiré : relancez « Connecter Google Drive »."


@router.get("/drive/archive")
async def drive_archive(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "admin")     # l'adresse Google reliée n'est montrée qu'aux administrateurs
    return cm_archive.link_out(await cm_archive.active_link(db, tenant.org_id, tenant.owner_user_id))


class DriveStartIn(BaseModel):
    org_id: Optional[int] = None
    name: Optional[str] = Field(None, max_length=60)     # nom du nouveau stockage (2e Drive, autre compte Google)


@router.post("/drive/oauth/start")
async def drive_oauth_start(body: DriveStartIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    if not cm_archive.oauth_enabled():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "La connexion Google Drive n'est pas encore configurée sur Chapote.")
    tenant = await _tenant(db, user, body.org_id)
    cm_access.require(tenant, "admin")
    await _require_drive(db, tenant)
    if not await drive_oauth_limiter.check(f"{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de tentatives : réessayez dans une heure.")
    state = _encode({"sub": str(user.id), "scope": DRIVE_STATE_SCOPE, "org": tenant.space_id, "jti": uuid.uuid4().hex,
                     "name": (body.name or "").strip() or None},
                    timedelta(seconds=600))
    return {"authorize_url": cm_archive.authorize_url(state)}


class DriveExchangeIn(BaseModel):
    code: str = Field(min_length=1, max_length=2048)
    state: str = Field(min_length=1, max_length=2048)


@router.post("/drive/oauth/exchange")
async def drive_oauth_exchange(body: DriveExchangeIn, request: Request, response: Response,
                               db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    if not cm_archive.oauth_enabled():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "La connexion Google Drive n'est pas encore configurée sur Chapote.")
    try:
        claims = jwt.decode(body.state, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, _BAD_DRIVE_STATE)
    if claims.get("scope") != DRIVE_STATE_SCOPE or claims.get("sub") != str(user.id) or not claims.get("jti"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, _BAD_DRIVE_STATE)
    tenant = await _tenant(db, user, claims.get("org"))
    cm_access.require(tenant, "admin")
    if not await drive_state_store.claim(claims["jti"]):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, _BAD_DRIVE_STATE)
    try:
        tok = await cm_archive.exchange_code(body.code, state=body.state)
        link = await cm_archive.connect(db, tenant, user, tok, claims.get("name"))
    except cm_archive.ArchiveError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST if e.code != "drive_error" else status.HTTP_502_BAD_GATEWAY, e.message)
    # Parcours d'inscription : étape mesurée ; un compte provisoire prêt est finalisé ici (vidéo vers ce Drive,
    # accès bêta, session normale : services/cm_provisional.py).
    from src.services import cm_provisional
    await cm_provisional.on_drive_connected(db, user, request, response)
    return {**cm_archive.link_out(link), "org_id": tenant.space_id}


@router.delete("/drive/archive")
async def drive_disconnect(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                           user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "admin")
    link = await cm_archive.active_link(db, tenant.org_id, tenant.owner_user_id)
    if link is not None:
        await cm_archive.disconnect(db, link)
    return cm_archive.link_out(None)


# --------------------------------------------------------------------------
# Stockage de l'espace (stockage chapote, Drive pour les tiroirs qui en ont un : cm_storage)
# --------------------------------------------------------------------------

from src.services import cm_media_quota  # noqa: E402
from src.services import cm_storage  # noqa: E402


@router.get("/drive/storage")
async def get_storage(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user)):
    """État du stockage : Drive connecté, Go réservés, octets rangés par cm, espace libre du Drive, conservation."""
    tenant = await _tenant(db, user, org_id)
    return _seen_by(tenant, await cm_storage.status_of(db, tenant.org_id, tenant.owner_user_id, refresh=True))


def _seen_by(tenant, st: dict) -> dict:
    """Tiroir d'une autre personne partagé avec moi : pas de liste de ses publications que la rotation retirerait."""
    if not tenant.org_id and tenant.owner_user_id != tenant.user_id:
        return {**st, "rotation_next": []}
    return st


class StorageIn(BaseModel):
    quota_gb: Optional[int] = Field(None, ge=1, le=100_000)
    retention: Literal["keep", "delete_after_publish", "delete_after_days"] = "keep"
    delete_after_days: Optional[int] = Field(None, ge=1, le=365)


@router.put("/drive/storage")
async def put_storage(body: StorageIn, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user)):
    """Réglages (administrateur) : quota réservé à Chapote (borné par l'espace libre du Drive), conservation."""
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "admin")
    link = await cm_archive.active_link(db, tenant.org_id, tenant.owner_user_id)
    if link is None:
        await _require_drive(db, tenant)
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "drive_reconnect", "message": DRIVE_RECONNECT_MESSAGE})
    await cm_storage.update_settings(db, link, body.quota_gb, body.retention, body.delete_after_days)
    return await cm_storage.status_of(db, tenant.org_id, tenant.owner_user_id)


class RetentionIn(BaseModel):
    retention_days: Optional[Literal[7, 30, 90]]


@router.put("/storage/retention")
async def put_retention(body: RetentionIn, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_cm_user)):
    """Durée de conservation des médias du stockage chapote de l'espace (null = jamais) : la personne pour son
    tiroir, un administrateur pour celui d'une équipe ; 403 pour le tiroir d'une autre personne partagé avec moi."""
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "admin")
    await cm_media_quota.set_retention(db, tenant.org_id, tenant.owner_user_id, body.retention_days)
    return await cm_storage.status_of(db, tenant.org_id, tenant.owner_user_id)


# Plusieurs stockages par espace : liste, nouveau dossier dans un Drive déjà relié, réglages, retrait.

class StorageAddIn(BaseModel):
    from_id: int                                       # stockage dont on reprend le compte Google
    name: str = Field(min_length=1, max_length=60)


class StoragePatch(BaseModel):
    name: Optional[str] = Field(None, max_length=80)
    quota_gb: Optional[int] = Field(None, ge=1, le=100_000)
    clear_quota: bool = False
    retention: Optional[Literal["keep", "delete_after_publish", "delete_after_days"]] = None
    delete_after_days: Optional[int] = Field(None, ge=1, le=365)
    position: Optional[int] = Field(None, ge=0, le=1000)
    assign: Optional[dict] = None                      # {"accounts": [["instagram", 3]], "groups": [12]} ; {} = tous
    set_assign: bool = False


async def _storage(db: AsyncSession, tenant: Tenant, storage_id: int):
    from src.models.cm import CmDriveLink
    link = await db.get(CmDriveLink, storage_id)
    if link is None or link.revoked_at is not None or not _same(link, tenant):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stockage introuvable")
    return link


@router.get("/drive/storages")
async def list_storages(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_cm_user)):
    """Stockages de l'espace (ordre de remplissage, attribution, place) et résumé."""
    tenant = await _tenant(db, user, org_id)
    return _seen_by(tenant, await cm_storage.status_of(db, tenant.org_id, tenant.owner_user_id, refresh=True))


@router.post("/drive/storages")
async def add_storage(body: StorageAddIn, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user)):
    """Nouveau stockage dans un Drive déjà relié : un dossier créé par cm (ex. un par compte ou par groupe)."""
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "admin")
    await _require_drive(db, tenant)
    src = await _storage(db, tenant, body.from_id)
    try:
        await cm_archive.add_folder(db, src, body.name.strip(), user)
    except cm_archive.ArchiveError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY if e.code == "drive_error" else 400, e.message)
    return await cm_storage.status_of(db, tenant.org_id, tenant.owner_user_id)


@router.patch("/drive/storages/{storage_id}")
async def update_storage(storage_id: int, body: StoragePatch, org_id: Optional[int] = Query(None),
                         db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "admin")
    link = await _storage(db, tenant, storage_id)
    await cm_storage.update_settings(
        db, link, None if body.clear_quota else (body.quota_gb if body.quota_gb is not None else link.quota_gb),
        body.retention or link.retention,
        body.delete_after_days if body.delete_after_days is not None else link.delete_after_days,
        name=body.name, position=body.position, assign=body.assign, set_assign=body.set_assign)
    return await cm_storage.status_of(db, tenant.org_id, tenant.owner_user_id)


@router.delete("/drive/storages/{storage_id}")
async def remove_storage(storage_id: int, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                         user: User = Depends(get_cm_user)):
    """Retire un stockage (les fichiers déjà rangés restent dans le Drive)."""
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "admin")
    await cm_archive.disconnect(db, await _storage(db, tenant, storage_id))
    return await cm_storage.status_of(db, tenant.org_id, tenant.owner_user_id)
