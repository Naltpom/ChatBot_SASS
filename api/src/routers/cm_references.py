"""cm.chapote.fr — références des publications (services/cm_references.py ; docs/CM.md « Références »,
docs/CM_ROUTINES.md §3 bis). Cookie de session ou jeton de service (Bearer), comme le reste de /api/cm.

  GET    /api/cm/references                    clés du tiroir : {id, key, label, kind, description, used_by_rules, missing_count}
  POST   /api/cm/references                    créer une clé (201 ; 409 key_taken)
  PATCH  /api/cm/references/{id}               libellé, description (la clé ne change jamais)
  DELETE /api/cm/references/{id}               409 reference_in_use tant qu'un mot-clé la cite
  PUT    /api/cm/references/values             valeurs en lot (≤ 500) : {key, value|null} + post_id | ref | {account, media_id}
  GET    /api/cm/references/missing?key=       publications sans valeur (ref_prefix, status published|upcoming, pages)
"""
import logging
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.models.cm import POST_CANCELLED, POST_RECEIVING, T_CANCELLED, CmPost, CmRefKey, CmTarget
from src.models.user import User
from src.services.cm_post_access import _ref_setter
from src.services.cm_post_access import _editable_post
from src.services.cm_posts import _account_by_slug
from src.services import cm_access
from src.services import cm_clients
from src.services import cm_paging as paging
from src.services import cm_references as refs
from src.services import cm_service as cm
from src.services import platforms
from src.services.cm_launch import gate as cm_launch_gate
from src.services.cm_deps import capture_account_scope, get_cm_user
from src.services.cm_tenant import Tenant, tenant as _tenant

logger = logging.getLogger("cm.references")
router = APIRouter(prefix="/api/cm", tags=["cm-references"],
                   dependencies=[Depends(cm_launch_gate), Depends(capture_account_scope)])


def _err(e: refs.RefError, code: int = status.HTTP_400_BAD_REQUEST) -> HTTPException:
    return HTTPException(code, {"code": e.code, "key": e.key, "message": e.message or e.code})


async def _missing_count(db: AsyncSession, tenant: Tenant, key: CmRefKey) -> int:
    conds = refs.missing_conds(key, refs.drawer_of(tenant))
    vis = refs.visible_cond(tenant)
    if vis is not None:
        conds.append(vis)
    return (await db.execute(select(func.count()).select_from(CmPost).where(*conds))).scalar_one()


async def _key_out(db: AsyncSession, tenant: Tenant, k: CmRefKey) -> dict:
    return {"id": k.id, "key": k.key, "label": k.label, "kind": k.kind, "description": k.description,
            "used_by_rules": await refs.rules_using(db, refs.drawer_of(tenant), k.key),
            "missing_count": await _missing_count(db, tenant, k), "created_at": cm.iso(k.created_at)}


async def _key(db: AsyncSession, tenant: Tenant, key_id: int) -> CmRefKey:
    k = await db.get(CmRefKey, key_id)
    if k is None or refs.row_drawer(k) != refs.drawer_of(tenant):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Référence introuvable")
    return k


class KeyIn(BaseModel):
    key: str = Field(min_length=2, max_length=40)
    label: Optional[str] = Field(None, max_length=80)
    kind: Literal["url", "text"] = "text"
    description: Optional[str] = Field(None, max_length=500)


class KeyPatch(BaseModel):
    label: Optional[str] = Field(None, min_length=1, max_length=80)
    description: Optional[str] = Field(None, max_length=500)


@router.get("/references")
async def list_keys(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                    user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    return [await _key_out(db, tenant, k) for k in await refs.drawer_keys(db, refs.drawer_of(tenant))]


@router.post("/references", status_code=201)
async def create_key(body: KeyIn, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    # Une clé vaut pour tout le tiroir (et sa suppression efface ses valeurs sur toutes les publications) : le
    # propriétaire seulement, comme le catalogue des étiquettes ; « Peut publier » pose les valeurs (PUT /values).
    cm_access.require(tenant, "admin")
    try:
        key = refs.clean_key(body.key)
    except refs.RefError as e:
        raise _err(e)
    drawer = refs.drawer_of(tenant)
    if len(await refs.drawer_keys(db, drawer)) >= refs.MAX_KEYS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{refs.MAX_KEYS} références au plus.")
    k = CmRefKey(organization_id=tenant.org_id, owner_user_id=None if tenant.org_id else tenant.owner_user_id, key=key,
                 label=(body.label or "").strip() or key, kind=body.kind,
                 description=(body.description or "").strip() or None, created_by_user_id=user.id)
    db.add(k)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "key_taken", "key": key,
                                                       "message": f"La référence « {key} » existe déjà."})
    return await _key_out(db, tenant, k)


@router.patch("/references/{key_id}")
async def update_key(key_id: int, body: KeyPatch, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "admin")          # clés du tiroir entier : propriétaire seulement (comme les étiquettes)
    k = await _key(db, tenant, key_id)
    if body.label is not None:
        k.label = body.label.strip() or k.key
    if body.description is not None:
        k.description = body.description.strip() or None
    await db.commit()
    return await _key_out(db, tenant, k)


@router.delete("/references/{key_id}")
async def delete_key(key_id: int, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_cm_user)):
    """Supprime la clé et toutes ses valeurs ; refusé (409 reference_in_use) tant qu'un mot-clé la cite."""
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "admin")          # clés du tiroir entier : propriétaire seulement (comme les étiquettes)
    k = await _key(db, tenant, key_id)
    used = await refs.rules_using(db, refs.drawer_of(tenant), k.key)
    if used:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "reference_in_use", "key": k.key, "rules": used,
                                                       "message": "Des mots-clés citent cette référence : retirez-la d'abord."})
    await db.delete(k)
    await db.commit()
    return {"ok": True}


class ValueItem(BaseModel):
    key: str = Field(min_length=1, max_length=40)
    value: Optional[str] = Field(None, max_length=2000)
    post_id: Optional[int] = None
    ref: Optional[str] = Field(None, min_length=1, max_length=200)
    account: Optional[str] = Field(None, max_length=120)          # « instagram:@pseudo » ou « instagram:9 »
    media_id: Optional[str] = Field(None, min_length=1, max_length=100)


class ValuesIn(BaseModel):
    org_id: Optional[int] = None
    items: list[ValueItem] = Field(min_length=1, max_length=refs.MAX_BULK)


async def _media_account(db: AsyncSession, tenant: Tenant, raw: str) -> tuple[str, int]:
    platform, _, rest = (raw or "").strip().partition(":")
    if platform not in platforms.NAMES or not rest:
        raise LookupError
    if rest.isdigit():
        acc = await cm.get_account(db, tenant, platform, int(rest))
        return platform, acc.id
    return platform, await _account_by_slug(db, tenant, platform, raw)


async def _posts_of_ref(db: AsyncSession, tenant: Tenant, ref: str) -> list[CmPost]:
    """Publications du tiroir (reçues, pas annulées) qui portent exactement cette référence de l'outil."""
    return list((await db.execute(select(CmPost).where(
        tenant.where(CmPost), CmPost.ref == ref.strip(), CmPost.status.not_in((POST_CANCELLED, POST_RECEIVING)))
        .order_by(CmPost.id))).scalars().all())


@router.put("/references/values")
async def put_values(body: ValuesIn, request: Request, org_id: Optional[int] = Query(None),
                     db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Valeurs en lot. Cible de chaque élément : `post_id`, OU `ref` (toutes les publications actives qui portent
    exactement cette référence), OU `account` + `media_id` (média en ligne sans publication cm). `value` null ou vide :
    effacée. Résultat par élément : {ok, error?: not_found | forbidden | invalid, changed, posts?}."""
    tenant = await _tenant(db, user, body.org_id if body.org_id is not None else org_id)
    cm_access.require(tenant, "edit")
    drawer = refs.drawer_of(tenant)
    keys = {k.key: k for k in await refs.drawer_keys(db, drawer)}
    setter = _ref_setter(request)
    user_id = user.id                     # lu avant la boucle : un rollback expire les objets chargés
    out = []
    for i, it in enumerate(body.items):
        res: dict = {"index": i, "key": it.key, "ok": False, "changed": False}
        k = keys.get((it.key or "").strip().lower())
        if k is None:
            out.append({**res, "error": "not_found", "message": "Référence inconnue."})
            continue
        try:
            value = refs.clean_value(k.kind, it.value)
        except refs.RefError as e:
            out.append({**res, "error": "invalid", "message": e.message})
            continue
        targets = sum(x is not None for x in (it.post_id, it.ref, it.media_id))
        if targets != 1 or (it.media_id is not None and not it.account):
            out.append({**res, "error": "invalid", "message": "Donnez post_id, ref, ou account + media_id."})
            continue
        try:
            if it.media_id is not None:
                try:
                    platform, acc_id = await _media_account(db, tenant, it.account)
                except (LookupError, HTTPException):
                    out.append({**res, "error": "not_found", "message": "Compte introuvable."})
                    continue
                if not cm_access.can_edit_account(tenant, platform, acc_id) or cm_access.LEVEL.get(tenant.cm_role, 0) < 1:
                    out.append({**res, "error": "forbidden"})
                    continue
                changed = await refs.set_value(db, k, value, set_by=setter, user_id=user_id, platform=platform,
                                               account_id=acc_id, media_id=it.media_id.strip())
                await db.commit()
                out.append({**res, "ok": True, "changed": changed})
                continue
            if it.post_id is not None:
                post = await db.get(CmPost, it.post_id)
                posts = [post] if post is not None and refs.row_drawer(post) == drawer \
                    and post.status not in (POST_CANCELLED, POST_RECEIVING) else []
            else:
                posts = await _posts_of_ref(db, tenant, it.ref)
            if not posts:
                out.append({**res, "error": "not_found", "message": "Publication introuvable."})
                continue
            try:
                for p in posts:
                    await _editable_post(db, tenant, p)
            except HTTPException as e:
                out.append({**res, "error": "not_found" if e.status_code == 404 else "forbidden"})
                continue
            changed = False
            for p in posts:
                changed = await refs.set_value(db, k, value, set_by=setter, user_id=user_id, post_id=p.id) or changed
            await db.commit()
            out.append({**res, "ok": True, "changed": changed, "posts": [p.id for p in posts]})
        except IntegrityError:
            await db.rollback()
            out.append({**res, "error": "invalid", "message": "Écriture concurrente : réessayez."})
            # Le rollback expire les clés chargées (kind, id relus paresseusement : impossible en asynchrone) : relues.
            keys = {k.key: k for k in await refs.drawer_keys(db, drawer)}
    return out


@router.get("/references/missing")
async def missing(response: Response, key: str = Query(min_length=2, max_length=40), org_id: Optional[int] = Query(None),
                  ref_prefix: Optional[str] = Query(None, min_length=1, max_length=200),
                  status_: Optional[Literal["published", "upcoming"]] = Query(None, alias="status"),
                  limit: int = Query(200, ge=1, le=500), cursor: Optional[str] = Query(None, max_length=300),
                  db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Publications du tiroir (reçues, pas annulées) sans valeur pour `key` (ni héritée de leur publication principale),
    les plus récentes d'abord : {post_id, ref, title, variant_of, targets: [{platform, account_id, external_id, url,
    status, published_at}]}. Page suivante : en-tête X-Next-Cursor."""
    tenant = await _tenant(db, user, org_id)
    k = await refs.key_named(db, refs.drawer_of(tenant), key)
    if k is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Référence introuvable")
    conds = refs.missing_conds(k, refs.drawer_of(tenant))
    vis = refs.visible_cond(tenant)
    if vis is not None:
        conds.append(vis)
    if ref_prefix:
        conds.append(CmPost.ref.like(paging.escape_like(ref_prefix.strip()) + "%", escape="\\"))
    st = refs.status_cond(status_)
    if st is not None:
        conds.append(st)
    stmt = paging.apply(select(CmPost, CmPost.id.label("_k")).where(*conds), CmPost.id, "int", CmPost.id, "desc", cursor, limit)
    rows = paging.page(response, list((await db.execute(stmt)).all()), limit, lambda r: r[0].id, lambda r: r[0].id, cursor)
    posts = [r[0] for r in rows]
    targets: dict[int, list] = {}
    if posts:
        for t in (await db.execute(select(CmTarget).where(CmTarget.post_id.in_([p.id for p in posts]),
                                                          CmTarget.status != T_CANCELLED)
                                   .order_by(CmTarget.scheduled_at, CmTarget.id))).scalars().all():
            if cm_access.account_allowed(tenant, t.platform, t.account_id):
                targets.setdefault(t.post_id, []).append(t)
    return [{"post_id": p.id, "ref": p.ref, "title": p.title, "variant_of": p.variant_of,
             "targets": [{"platform": t.platform, "account_id": t.account_id, "external_id": t.external_id, "url": t.url,
                          "status": cm_clients.status_out(t.status), "published_at": cm.iso(t.published_at)} for t in targets.get(p.id, [])]}
            for p in posts]
