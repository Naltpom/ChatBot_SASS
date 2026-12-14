"""Groupes de comptes de cm."""
import os
import uuid
from typing import Literal, Optional

from fastapi import Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm import (
    CmGroup,
    CmGroupAccount,
    CmGroupShare,
)
from src.models.user import User
from src.routers.cm_invite_links import link_allows
from src.services import cm_access, cm_account_data, cm_clients, cm_flags, cm_group_avatars, cm_share, platforms
from src.services import cm_service as cm
from src.services.cm_deps import cm_router, get_cm_user, get_group
from src.services.cm_share import GROUP_COLORS, MAX_GROUP_ACCOUNTS, MAX_GROUPS, _visible_groups
from src.services.cm_tenant import Tenant
from src.services.cm_tenant import tenant as _tenant
from src.services.platforms import PlatformName

router = cm_router()


class GroupAccountIn(BaseModel):
    platform: PlatformName
    account_id: int


GROUP_DESCRIPTION_MAX = 500
GROUP_AVATAR_MAX_BYTES = 2 * 1024 * 1024


class GroupIn(BaseModel):
    org_id: Optional[int] = None
    # Sans nom, un groupe créé depuis un seul compte prend le nom de ce compte.
    name: Optional[str] = Field(default=None, max_length=60)
    color: Optional[Literal["blue", "orange", "green", "purple", "pink", "teal", "amber", "slate", "red", "indigo", "cyan", "lime", "rose", "sky", "emerald", "brown"]] = None
    accounts: list[GroupAccountIn] = Field(default_factory=list, max_length=MAX_GROUP_ACCOUNTS)
    # Ancien champ : une photo se donne en envoyant une image (PUT /groups/{id}/avatar) ; une adresse est refusée.
    avatar_url: Optional[str] = Field(default=None, max_length=2000)
    description: Optional[str] = Field(default=None, max_length=GROUP_DESCRIPTION_MAX)


class GroupPatch(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=60)
    color: Optional[Literal["blue", "orange", "green", "purple", "pink", "teal", "amber", "slate", "red", "indigo", "cyan", "lime", "rose", "sky", "emerald", "brown"]] = None
    accounts: Optional[list[GroupAccountIn]] = Field(default=None, max_length=MAX_GROUP_ACCOUNTS)
    # Photo : null efface l'image envoyée (les interfaces montrent alors celle du premier compte) ; une adresse est
    # refusée (envoyer une image : PUT /groups/{id}/avatar). Description : 500 caractères au plus (vide ou null : aucune).
    avatar_url: Optional[str] = Field(default=None, max_length=2000)
    description: Optional[str] = Field(default=None, max_length=GROUP_DESCRIPTION_MAX)


async def _groups_out(db: AsyncSession, tenant: Tenant, groups: list[CmGroup]) -> list[dict]:
    active = {(p, a.id) for p, a in cm_clients.accounts(await cm.tenant_accounts(db, tenant))}
    gone = {(p, a.id) for p, a in cm_clients.accounts(await cm_account_data.disconnected_accounts(db, tenant))}
    members: dict[int, list[dict]] = {}
    asleep: dict[int, list[dict]] = {}
    if groups:
        rows = (await db.execute(
            select(CmGroupAccount).where(CmGroupAccount.group_id.in_([g.id for g in groups]))
            .order_by(CmGroupAccount.id)
        )).scalars().all()
        for m in rows:
            if (m.platform, m.account_id) in active:
                members.setdefault(m.group_id, []).append({"platform": m.platform, "id": m.account_id})
            elif (m.platform, m.account_id) in gone:
                # Déconnecté mais gardé : toujours membre (il revient tel quel s'il est reconnecté), à part pour que
                # rien ne publie dessus ; « Supprimer les données » l'en retire.
                asleep.setdefault(m.group_id, []).append({"platform": m.platform, "id": m.account_id})
    owners: dict = {}
    for g in groups:
        if g.owner_user_id and g.owner_user_id not in owners:
            owners[g.owner_user_id] = cm_share.display_name(await db.get(User, g.owner_user_id))
    uid = getattr(tenant, "user_id", None)
    return [{"id": g.id, "org_id": cm_access.space_of(g, uid), "name": g.name, "color": g.color,
             "avatar_url": g.avatar_url, "description": g.description,
             "mine": g.owner_user_id is not None and g.owner_user_id == uid,
             "owner_name": owners.get(g.owner_user_id), "accounts": members.get(g.id, []),
             "disconnected_accounts": asleep.get(g.id, []),
             "created_at": cm.iso(g.created_at), **_group_rights(tenant, g)} for g in groups]


def _group_rights(tenant: Tenant, g: CmGroup) -> dict:
    """Mon rôle sur le groupe et ce que je peux y faire (renommer / supprimer : créateur = administrateur de l'espace)."""
    t = next((x for x in tenant.tenants if cm_access._same_tenant(g, x)), None) if getattr(tenant, "multi", False) else tenant
    role = cm_access.role_for_group(t, g.id) if t is not None else "viewer"
    return {"my_role": role, "can_share": role == "admin", "can_rename": t is not None and t.cm_role == "admin"}


async def _validate_members(db: AsyncSession, tenant: Tenant, accounts: list[GroupAccountIn]) -> list[tuple[str, int]]:
    """Comptes demandés, dédoublonnés ; 404 si l'un n'est pas un compte actif du tenant."""
    active = {(p, a.id) for p, a in await cm.tenant_accounts(db, tenant)}
    wanted: list[tuple[str, int]] = []
    for a in accounts:
        key = (a.platform, a.account_id)
        if key not in active:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{platforms.get(a.platform).account_label} introuvable.")
        if key not in wanted:
            wanted.append(key)
    return wanted


async def _set_members(db: AsyncSession, group: CmGroup, wanted: list[tuple[str, int]]) -> None:
    current = (await db.execute(select(CmGroupAccount).where(CmGroupAccount.group_id == group.id))).scalars().all()
    gone = set()
    for p, model in ((a.name, a.model) for a in platforms.ALL):
        ids = [m.account_id for m in current if m.platform == p]
        if ids:
            gone |= {(p, i) for i in (await db.execute(select(model.id).where(
                model.id.in_(ids), model.revoked_at.is_not(None)))).scalars()}
    for m in current:
        # Un compte déconnecté reste dans ses groupes (les écrans ne le proposent pas : il n'est jamais retiré
        # par une liste qui ne le contient pas) ; « Supprimer les données » l'en retire.
        if (m.platform, m.account_id) not in wanted and (m.platform, m.account_id) not in gone:
            await db.delete(m)
    have = {(m.platform, m.account_id) for m in current}
    for p, aid in wanted:
        if (p, aid) not in have:
            db.add(CmGroupAccount(group_id=group.id, platform=p, account_id=aid))


def _group_name(name: str) -> str:
    name = " ".join(name.split())
    if not name:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Donnez un nom au groupe.")
    return name


def _group_description(text: Optional[str]) -> Optional[str]:
    text = (text or "").strip()
    return text or None


AVATAR_BY_URL = "Photo du groupe : envoyez une image. Sans image, le groupe montre la photo de son premier compte."


def _refuse_avatar_url(url: Optional[str]) -> None:
    """La photo d'un groupe n'est jamais une adresse : seulement une image envoyée (PUT …/avatar), sinon aucune (les
    interfaces montrent alors la photo ACTUELLE du premier compte). Une adresse recopiée d'une plateforme (photos
    signées Instagram, TikTok) expire, et une adresse quelconque serait chargée par l'app de chaque invité, et par
    quiconque ouvre un lien d'invitation : son serveur apprendrait leur adresse IP et l'heure d'ouverture."""
    if url:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, AVATAR_BY_URL)


def _image_type(data: bytes) -> Optional[str]:
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return cm.image_kind(data)


@router.get("/groups")
async def list_groups(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    return await _groups_out(db, tenant, await _visible_groups(db, tenant))


@router.post("/groups")
async def create_group(body: GroupIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Nouveau groupe dans mon tiroir. Sans nom, créé depuis un seul compte : le nom de ce compte. Pas de photo ici
    (PUT …/avatar ensuite) : sans photo envoyée, les interfaces montrent celle du premier compte."""
    tenant = await _tenant(db, user, body.org_id)
    cm_access.require(tenant, "admin")
    count = (await db.execute(select(func.count()).select_from(CmGroup).where(tenant.where(CmGroup)))).scalar() or 0
    if count >= MAX_GROUPS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{MAX_GROUPS} groupes au plus.")
    wanted = await _validate_members(db, tenant, body.accounts)
    raw = body.name or ""
    if not raw.strip() and len(wanted) == 1:
        p, aid = wanted[0]
        raw = cm.account_name(p, await db.get(platforms.get(p).model, aid)) or ""
    name = _group_name(raw)[:60]
    _refuse_avatar_url(body.avatar_url)
    group = CmGroup(organization_id=tenant.org_id, owner_user_id=tenant.owner_user_id,
                    name=name, color=body.color or GROUP_COLORS[count % len(GROUP_COLORS)],
                    description=_group_description(body.description))
    db.add(group)
    await db.flush()
    await _set_members(db, group, wanted)
    await db.commit()
    return (await _groups_out(db, tenant, [group]))[0]


@router.patch("/groups/{group_id}")
async def update_group(group_id: int, body: GroupPatch, org_id: Optional[int] = Query(None),
                       db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Administrateur de l'espace : tout. Admin d'un groupe partagé : ses comptes seulement (y ajouter les siens,
    en retirer) ; le nom et la couleur restent au créateur du groupe."""
    tenant = await _tenant(db, user, org_id)
    creator = tenant.cm_role == "admin"
    if not creator and not (cm_access.group_allowed(tenant, group_id) and cm_access.role_for_group(tenant, group_id) == "admin"):
        cm_access.require(tenant, "admin")
    group = await get_group(db, tenant, group_id, lock=True)
    sent = body.model_fields_set
    if not creator and (body.name is not None or body.color is not None):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul le créateur du groupe peut le renommer ou changer sa couleur.")
    if not creator and ({"avatar_url", "description"} & sent):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul le créateur du groupe peut changer sa photo ou sa description.")
    name = _group_name(body.name) if body.name is not None else None
    wanted = await _validate_members(db, tenant, body.accounts) if body.accounts is not None else None
    if wanted is not None and not creator:
        current = await cm_access._group_accounts(db, group.id)
        for p, aid in wanted:
            acc = await db.get(platforms.get(p).model, aid)
            if (p, aid) not in current and getattr(acc, "connected_by_user_id", None) != user.id:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "Vous ne pouvez ajouter au groupe que vos propres comptes.")
    if name is not None:
        group.name = name
    if body.color is not None:
        group.color = body.color
    if wanted is not None:
        await _set_members(db, group, wanted)
    if "description" in sent:
        group.description = _group_description(body.description)
    if "avatar_url" in sent and body.avatar_url != group.avatar_url:
        # null : retour à la photo du premier compte (rien de gardé ici) ; l'image envoyée avant est effacée. Renvoyer
        # l'adresse actuelle ne change rien ; toute autre adresse est refusée.
        _refuse_avatar_url(body.avatar_url)
        cm_group_avatars.remove(group.id)
        group.avatar_url = None
    group.updated_at = utcnow()
    await db.commit()
    return (await _groups_out(db, tenant, [group]))[0]


async def _group_for_avatar(db: AsyncSession, user: User, group_id: int) -> tuple[CmGroup, Tenant]:
    """Même contrôle d'accès que le groupe : mon groupe, ou un groupe qu'on m'a partagé ; sinon 404."""
    g = await db.get(CmGroup, group_id)
    tenant = await cm_access._tenant_for_group(db, user, g) if g is not None else None
    if tenant is None or not cm_access.group_allowed(tenant, g.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Groupe introuvable")
    return g, tenant


@router.put("/groups/{group_id}/avatar")
async def upload_group_avatar(group_id: int, request: Request, db: AsyncSession = Depends(get_db),
                              user: User = Depends(get_cm_user)):
    """Photo du groupe envoyée par son créateur (corps = l'image : PNG, JPEG ou WebP, 2 Mo au plus)."""
    g, tenant = await _group_for_avatar(db, user, group_id)
    if not _group_rights(tenant, g)["can_rename"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul le créateur du groupe peut changer sa photo ou sa description.")
    data = await request.body()
    if not data or len(data) > GROUP_AVATAR_MAX_BYTES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Photo du groupe : image PNG, JPEG ou WebP de 2 Mo au plus.")
    kind = _image_type(data)
    if kind is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Photo du groupe : seules les images PNG, JPEG ou WebP sont acceptées.")
    cm_group_avatars.remove(g.id)
    path = cm_group_avatars.directory() / f"{g.id}.{kind}"
    with open(path, "wb") as f:
        f.write(data)
    os.chmod(path, 0o600)
    g.avatar_url = f"/api/cm/groups/{g.id}/avatar?v={uuid.uuid4().hex[:12]}"
    g.updated_at = utcnow()
    await db.commit()
    return (await _groups_out(db, tenant, [g]))[0]


async def _invited_to(db: AsyncSession, user: User, group_id: int, token: Optional[str]) -> Optional[CmGroup]:
    """Groupe que je ne vois pas encore mais auquel on m'invite : invitation en attente à mon adresse, ou lien
    d'invitation valide de ce groupe (`token`). Sinon None."""
    g = await db.get(CmGroup, group_id)
    if g is None:
        return None
    if await link_allows(db, token, g.id):
        return g
    pending = (await db.execute(select(CmGroupShare.id).where(
        CmGroupShare.group_id == g.id, CmGroupShare.status == "pending",
        CmGroupShare.email == (user.email or "").lower()).limit(1))).scalar_one_or_none()
    return g if pending is not None else None


@router.get("/groups/{group_id}/avatar")
async def group_avatar(group_id: int, t: Optional[str] = Query(None, max_length=100), db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_cm_user)):
    """Image envoyée pour la photo du groupe (404 si le groupe n'en a pas). Même contrôle d'accès que le groupe ; une
    personne invitée la voit aussi (invitation en attente à son adresse, ou `t` : jeton d'un lien d'invitation)."""
    try:
        g, _ = await _group_for_avatar(db, user, group_id)
    except HTTPException:
        g = await _invited_to(db, user, group_id, t)
        if g is None:
            raise
    for ext, mime in cm_group_avatars.TYPES.items():
        path = cm_group_avatars.directory() / f"{g.id}.{ext}"
        if (g.avatar_url or "").startswith(f"/api/cm/groups/{g.id}/avatar") and path.exists():
            return FileResponse(str(path), media_type=mime, headers={"Cache-Control": "private, max-age=86400"})
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Pas de photo envoyée pour ce groupe.")


class GroupAddIn(BaseModel):
    """Un groupe existant (`group_id`) OU un nouveau groupe (`group_name`), et les comptes à y ajouter."""
    group_id: Optional[int] = None
    group_name: Optional[str] = Field(default=None, max_length=60)
    accounts: list[GroupAccountIn] = Field(min_length=1, max_length=MAX_GROUP_ACCOUNTS)


@router.post("/groups/add-accounts")
async def add_accounts_to_group(body: GroupAddIn, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                                user: User = Depends(get_cm_user)):
    """« Ajouter à un groupe » en lot (page Comptes, à partir de 50 comptes) : un seul appel, une seule transaction,
    un résultat par compte au lieu d'un refus global (PATCH /groups/{id} remplace toute la liste et refuse tout si un
    seul compte ne va pas). Mêmes droits que PATCH : l'administrateur de l'espace ajoute n'importe lequel de ses
    comptes ; l'admin d'un groupe partagé, seulement ceux qu'il a connectés ; créer un groupe reste à
    l'administrateur de l'espace. Résultats : added ; already (déjà dans le groupe : rien ne change, l'appel peut être
    rejoué) ; not_yours (compte d'un autre, pour un admin de groupe) ; not_found (pas un compte actif visible de cet
    espace : autre propriétaire, déconnecté) ; full (le groupe a déjà MAX_GROUP_ACCOUNTS comptes)."""
    if (body.group_id is None) == (body.group_name is None):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choisissez un groupe, ou donnez un nom au nouveau groupe.")
    tenant = await _tenant(db, user, org_id)
    creator = tenant.cm_role == "admin"
    created = False
    if body.group_id is not None:
        if not creator and not (cm_access.group_allowed(tenant, body.group_id)
                                and cm_access.role_for_group(tenant, body.group_id) == "admin"):
            cm_access.require(tenant, "admin")
        group = await get_group(db, tenant, body.group_id, lock=True)
    else:
        cm_access.require(tenant, "admin")
        name = _group_name(body.group_name or "")
        count = (await db.execute(select(func.count()).select_from(CmGroup).where(tenant.where(CmGroup)))).scalar() or 0
        if count >= MAX_GROUPS:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{MAX_GROUPS} groupes au plus.")
        group = CmGroup(organization_id=tenant.org_id, owner_user_id=tenant.owner_user_id,
                        name=name, color=GROUP_COLORS[count % len(GROUP_COLORS)])
        db.add(group)
        await db.flush()
        created = True
    active = {(p, a.id): a for p, a in await cm.tenant_accounts(db, tenant)}
    current = await cm_access._group_accounts(db, group.id)
    size = len(current & set(active))             # comptes déconnectés : ne comptent pas (comme GET /groups)
    results: list[dict] = []
    seen: set = set()
    for item in body.accounts:
        key = (item.platform, item.account_id)
        if key in seen:
            continue
        seen.add(key)
        acc = active.get(key)
        if acc is None:
            state = "not_found"
        elif key in current:
            state = "already"
        elif not creator and getattr(acc, "connected_by_user_id", None) != user.id:
            state = "not_yours"
        elif size >= MAX_GROUP_ACCOUNTS:
            state = "full"
        else:
            db.add(CmGroupAccount(group_id=group.id, platform=item.platform, account_id=item.account_id))
            current.add(key)
            size += 1
            state = "added"
        results.append({"platform": item.platform, "account_id": item.account_id, "status": state})
    counts = {s: sum(1 for r in results if r["status"] == s) for s in ("added", "already", "not_yours", "not_found", "full")}
    if counts["added"] or created:
        group.updated_at = utcnow()
    await db.commit()
    return {"group": (await _groups_out(db, tenant, [group]))[0], "created": created, "results": results, "counts": counts}


@router.delete("/groups/{group_id}")
async def delete_group(group_id: int, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_cm_user)):
    """Supprime le groupe seulement : les comptes et leurs publications restent."""
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "admin")
    group = await get_group(db, tenant, group_id, lock=True)
    await cm_flags.drop_group(db, group)        # étiquettes qui visaient ce groupe
    await db.delete(group)
    await db.commit()
    cm_group_avatars.remove(group_id)
    return {"ok": True}
