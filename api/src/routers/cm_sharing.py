"""cm.chapote.fr — API de la page Partage (web et app) : les personnes, ce qu'on partage avec moi, « Donner accès ».

On partage des GROUPES de comptes ; le niveau reçu (Admin, Peut publier, Lecture seule) ne vaut que pour les comptes
du groupe. Les personnes listées sont celles qui ont accès à ce que je gère : tous les groupes de mon tiroir, et les
groupes partagés avec moi dont je suis admin (seulement ceux-là). Aucune équipe : tout est dans le tiroir d'une
personne (docs/CM_FUSION.md).

  GET    /api/cm/sharing/people                     personnes (nom affiché, statut, groupes, nombre de comptes, rôles)
  PATCH  /api/cm/sharing/people/{email}             changer son niveau {role, group_ids?} (sur mes groupes)
  POST   /api/cm/sharing/people/{email}/resend      renvoyer ses invitations en attente (e-mail + cloche)
  DELETE /api/cm/sharing/people/{email}             lui retirer l'accès partout où je gère
  GET    /api/cm/sharing/shared-with-me             ce qu'on partage avec moi (propriétaire, groupes, niveau)
  POST   /api/cm/sharing/leave                      quitter {org_id, group_id?}
  POST   /api/cm/sharing/give                       « Donner accès » : comptes cochés + e-mail + niveau, en un appel
Invitations reçues : GET /api/cm/invitations, POST /api/cm/invitations/{id}/accept|decline (cm_team) ; liens
d'invitation : cm_invite_links ; nom affiché : GET / PATCH /api/cm/profile (display_name). Comptes comptés et listés :
ceux des plateformes que le client sait afficher (services/cm_clients.py).
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.services.cm_launch import gate as cm_launch_gate
from src.core.database import get_db
from src.models.cm import CmGroup, CmGroupShare
from src.models.user import User
from src.routers import cm_team
from src.services import cm_access, cm_clients, cm_share, platforms
from src.services import cm_service as cm
from src.services.platforms import PlatformName
from src.services.cm_deps import capture_clients, get_cm_user
from src.services.cm_tenant import tenant_of as _tenant_of

router = APIRouter(prefix="/api/cm/sharing", tags=["cm-sharing"],
                   dependencies=[Depends(cm_launch_gate), Depends(capture_clients)])

Role = Literal["admin", "editor", "viewer"]
LEVEL = cm_access.LEVEL


def _label(role: str) -> str:
    return cm_share.ROLE_LABEL.get(role, role)


def _top(roles) -> Optional[str]:
    roles = [r for r in roles if r]
    return max(roles, key=lambda r: LEVEL.get(r, 0)) if roles else None


# --------------------------------------------------------------------------
# Ce que je gère : mon tiroir, groupes partagés avec moi dont je suis admin
# --------------------------------------------------------------------------

async def _contexts(db: AsyncSession, user: User) -> list[dict]:
    """[{tenant, space, key, groups {id: CmGroup}, active {(plateforme, id)}}] des tiroirs où je gère quelque
    chose : le mien (s'il a des groupes), et ceux où l'on m'a partagé un groupe en Admin. `space` : l'identifiant de
    tiroir émis (null = le mien, -N)."""
    out = []
    for t in await cm_access._all_tenants(db, user):
        full = t.cm_role == "admin"
        stmt = select(CmGroup).where(CmGroup.owner_user_id == t.owner_user_id, CmGroup.organization_id.is_(None))
        groups = {g.id: g for g in (await db.execute(stmt)).scalars()
                  if full or (cm_access.group_allowed(t, g.id) and cm_access.role_for_group(t, g.id) == "admin")}
        if not groups:
            continue                                      # rien de partagé ici que je gère
        out.append({"tenant": t, "space": t.space_id, "key": t.key, "groups": groups,
                    "active": {(p, a.id) for p, a in cm_clients.accounts(await cm.tenant_accounts(db, t))}})
    return out


async def _group_keys(db: AsyncSession, group_ids) -> dict[int, set]:
    from src.models.cm import CmGroupAccount
    out: dict[int, set] = {g: set() for g in group_ids}
    if out:
        for gid, p, a in (await db.execute(select(CmGroupAccount.group_id, CmGroupAccount.platform, CmGroupAccount.account_id)
                                           .where(CmGroupAccount.group_id.in_(list(out))))).all():
            out[gid].add((p, a))
    return out


async def _people(db: AsyncSession, user: User, only: Optional[str] = None) -> list[dict]:
    me = (user.email or "").lower()
    by_email: dict[str, dict] = {}
    for ctx in await _contexts(db, user):
        groups, active, space, key = ctx["groups"], ctx["active"], ctx["space"], ctx["key"]
        keys_of = await _group_keys(db, list(groups))
        for p in await cm_team.drawer_people(db, ctx["tenant"].owner_user_id):
            email = p["email"]
            if email == me or (only is not None and email != only):
                continue
            shares = [s for s in p["shares"] if s.group_id in groups]
            entry = by_email.setdefault(email, {"email": email, "user": p["user"], "groups": [], "keys": set(),
                                                "can_manage": False})
            entry["user"] = entry["user"] or p["user"]
            for s in shares:
                g = groups[s.group_id]
                gkeys = keys_of.get(g.id, set()) & active
                entry["groups"].append({"share_id": s.id, "group_id": g.id, "group_name": g.name, "group_color": g.color,
                                        "group_avatar_url": g.avatar_url, "group_description": g.description,
                                        "org_id": space, "role": s.role, "role_label": _label(s.role), "status": s.status,
                                        "keywords": bool(s.keywords) or s.role == "admin",
                                        "accounts": len(gkeys)})
                if s.status != "declined":
                    entry["keys"] |= {(key, *k) for k in gkeys}
                entry["can_manage"] = True
    out = []
    for e in by_email.values():
        if not e["groups"]:
            continue
        statuses = {g["status"] for g in e["groups"]}
        status_ = next(s for s in ("accepted", "pending", "declined") if s in statuses)
        role = _top([g["role"] for g in e["groups"] if g["status"] != "declined"]) or "viewer"
        u = e["user"]
        out.append({"email": e["email"], "name": cm_share.display_name(u) if u else None, "has_account": u is not None,
                    "status": status_, "role": role, "role_label": _label(role), "accounts": len(e["keys"]),
                    "groups": e["groups"], "can_manage": e["can_manage"]})
    out.sort(key=lambda p: (p["name"] or p["email"]).lower())
    return out


async def _one(db: AsyncSession, user: User, email: str) -> dict:
    found = await _people(db, user, email.lower())
    if not found:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Personne introuvable")
    return found[0]


@router.get("/people")
async def list_people(q: Optional[str] = None, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Les personnes qui ont accès à mes groupes et comptes (ou sont invitées), triées par nom."""
    out = await _people(db, user)
    needle = (q or "").strip().lower()
    if needle:
        out = [p for p in out if needle in f"{p['name'] or ''} {p['email']}".lower()]
    return out


class RoleIn(BaseModel):
    role: Role
    group_ids: Optional[list[int]] = None        # vide : tous ses groupes que je gère
    keywords: Optional[bool] = None              # « Peut modifier les mots-clés » sur ces groupes (avec « Peut publier »)


@router.patch("/people/{email}")
async def set_person_role(email: str, body: RoleIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Nouveau niveau de la personne sur mes groupes (ou ceux listés) : le niveau, Admin compris, ne vaut que pour les
    comptes de chaque groupe."""
    email = email.lower()
    changed = 0
    for ctx in await _contexts(db, user):
        for s in await cm_team.drawer_shares(db, ctx["tenant"].owner_user_id, email):
            if s.group_id in ctx["groups"] and (body.group_ids is None or s.group_id in body.group_ids):
                s.role = body.role
                if body.keywords is not None:
                    s.keywords = bool(body.keywords)
                if s.role != "editor":
                    s.keywords = False
                changed += 1
    if not changed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Personne introuvable")
    await db.commit()
    return await _one(db, user, email)


@router.post("/people/{email}/resend")
async def resend(email: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Renvoie ses invitations en attente : UN seul e-mail (qui mentionne les autres) et une cloche par partage.
    Limites vérifiées avant tout envoi (par partage, par personne qui invite et adresse, par adresse) : un refus ne
    laisse jamais une partie des e-mails déjà partis."""
    email = email.lower()
    shares: list[tuple] = []
    for ctx in await _contexts(db, user):
        for s in await cm_team.drawer_shares(db, ctx["tenant"].owner_user_id, email):
            if s.group_id in ctx["groups"] and s.status == "pending":
                shares.append((s, ctx["groups"][s.group_id]))
    if not shares:
        raise HTTPException(status.HTTP_409_CONFLICT, "Aucune invitation en attente pour cette personne.")
    await cm_team.check_resend_person(user, email)
    # Partage déjà renvoyé 3 fois dans l'heure : sauté (les autres partent quand même).
    shares = [(s, g) for s, g in shares if await cm_team.resend_limiter.check(str(s.id))]
    if not shares:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Invitation déjà renvoyée plusieurs fois : réessayez dans une heure.")
    for i, (s, g) in enumerate(shares):
        await cm_share.notify_invitation(db, s, g, user, email=i == 0, others=len(shares) - 1 if i == 0 else 0)
    await db.commit()
    return {"ok": True, "resent": len(shares)}


@router.delete("/people/{email}")
async def remove_everywhere(email: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Retire l'accès de la personne partout où je gère (mes groupes partagés avec elle). Les comptes, le planning et
    la bibliothèque restent."""
    email = email.lower()
    removed = 0
    for ctx in await _contexts(db, user):
        for s in await cm_team.drawer_shares(db, ctx["tenant"].owner_user_id, email):
            if s.group_id in ctx["groups"]:
                await db.delete(s)
                removed += 1
    if not removed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Personne introuvable")
    await db.commit()
    return {"ok": True}


# --------------------------------------------------------------------------
# Partagé avec moi
# --------------------------------------------------------------------------

@router.get("/shared-with-me")
async def shared_with_me(db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Ce que d'autres partagent avec moi, une entrée par personne : `org_id` = son tiroir (-N), propriétaire (nom
    affiché), groupes et niveau sur chacun, nombre de comptes."""
    out = []
    for t in await cm_access._all_tenants(db, user):
        if t.owner_user_id == user.id:
            continue
        rows = (await db.execute(select(CmGroupShare, CmGroup).join(CmGroup, CmGroup.id == CmGroupShare.group_id).where(
            CmGroup.owner_user_id == t.owner_user_id, CmGroup.organization_id.is_(None), cm_access._my_shares(user))
            .order_by(CmGroup.name))).all()
        owner = await cm_share.owner_name(db, t.owner_user_id)
        keys_of = await _group_keys(db, [g.id for _, g in rows])
        active = {(p, a.id) for p, a in cm_clients.accounts(await cm.tenant_accounts(db, t))}
        groups = [{"share_id": s.id, "group_id": g.id, "group_name": g.name, "group_color": g.color,
                   "group_avatar_url": g.avatar_url, "group_description": g.description, "role": s.role,
                   "role_label": _label(s.role), "accounts": len(keys_of[g.id] & active)} for s, g in rows]
        if not groups and not active:
            continue                                      # plus rien de partagé ici
        role = _top([g["role"] for g in groups]) or t.cm_role
        out.append({"org_id": t.space_id, "org_name": f"Comptes de {owner}", "owner": owner,
                    "role": role, "role_label": _label(role), "accounts": len(active), "groups": groups})
    return out


class LeaveIn(BaseModel):
    org_id: int
    group_id: Optional[int] = None             # un seul groupe ; vide : tout ce que cette personne partage avec moi


@router.post("/leave")
async def leave(body: LeaveIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Quitter ce qu'une personne partage avec moi (`org_id` = son tiroir, -N ; un id d'équipe est traduit en son
    propriétaire), ou un seul de ses groupes."""
    me = (user.email or "").lower()
    owner_id = -body.org_id if body.org_id < 0 else await cm_access.org_drawer_owner(db, body.org_id)
    if owner_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Partage introuvable")
    if owner_id == user.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ces comptes sont à vous : il n'y a rien à quitter.")
    rows = (await db.execute(select(CmGroupShare).join(CmGroup, CmGroup.id == CmGroupShare.group_id).where(
        CmGroup.owner_user_id == owner_id, CmGroup.organization_id.is_(None),
        (CmGroupShare.user_id == user.id) | (CmGroupShare.email == me)))).scalars().all()
    if body.group_id is not None:
        rows = [s for s in rows if s.group_id == body.group_id]
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Partage introuvable")
    for s in rows:
        await db.delete(s)
    await db.commit()
    return {"ok": True}


# --------------------------------------------------------------------------
# « Donner accès » : comptes cochés + e-mail + niveau, en un appel
# --------------------------------------------------------------------------

class AccountRef(BaseModel):
    platform: PlatformName
    account_id: int


class GiveIn(BaseModel):
    email: EmailStr
    role: Role = "editor"
    accounts: list[AccountRef] = Field(default_factory=list, max_length=200)
    group_id: Optional[int] = None                         # groupe existant à partager (comptes cochés ajoutés)
    group_name: Optional[str] = Field(None, max_length=60)  # sinon : nouveau groupe (nom du compte s'il est seul, sinon « Accès de <e-mail> »)
    keywords: bool = False                                  # « Peut modifier les mots-clés » (avec « Peut publier »)


@router.post("/give")
async def give_access(body: GiveIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Partage des comptes cochés avec une personne : dans le groupe choisi, ou dans un nouveau groupe (nommé ; sinon
    le nom du compte s'il est seul, ou « Accès de <e-mail> », réutilisé pour cette personne). La personne est prévenue et accepte dans Partage.
    Comptes ajoutés : tous ceux du tiroir pour son administrateur ; les siens seulement pour l'admin d'un groupe."""
    email = body.email.lower()
    if email == (user.email or "").lower():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "C'est votre propre adresse.")
    if not await cm_team.invite_limiter.check(f"{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de partages : réessayez dans une heure.")
    picked = list(dict.fromkeys((a.platform, a.account_id) for a in body.accounts))
    if body.group_id is not None:
        g, tenant = await cm_team._group_admin(db, user, body.group_id)
    else:
        if not picked:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cochez au moins un compte.")
        first_adapter = platforms.get(picked[0][0])
        first = await db.get(first_adapter.model, picked[0][1])
        tenant = await _tenant_of(db, user, first) if first is not None and first.revoked_at is None else None
        # Un compte d'une équipe de l'Espace client chapote.fr (TikTok / YouTube) n'est pas dans un tiroir : il ne se
        # partage pas dans cm (le groupe n'aurait aucun propriétaire).
        if tenant is None or tenant.org_id or tenant.owner_user_id is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{first_adapter.account_label} introuvable.")
        cm_access.require(tenant, "admin")
        g = None
    accs = [(p, await cm.get_account(db, tenant, p, a)) for p, a in picked]
    if g is not None:
        have = await cm_access._group_accounts(db, g.id)
        if tenant.cm_role != "admin" and any((p, a.id) not in have and a.connected_by_user_id != user.id for p, a in accs):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Vous ne pouvez ajouter au groupe que vos propres comptes.")
    if g is None:                            # un groupe de mon tiroir, partagé
        # Sans nom, un seul compte coché : le groupe prend le nom de ce compte (comme POST /groups).
        single = cm.account_name(*accs[0]) if len(accs) == 1 else None
        g = await cm_share.implicit_group(db, tenant, email, body.group_name, default_name=single)
    await cm_share.add_accounts(db, g, [(p, a.id) for p, a in accs])
    s, notify = await cm_share.upsert_share(db, g, email, body.role, user, body.keywords)
    if notify:
        await cm_share.notify_invitation(db, s, g, user)
    await db.commit()
    keys = await cm_access._group_accounts(db, g.id)
    return {"org_id": cm_access.space_of(g, user.id), "invited": await cm_share.user_by_email(db, email) is None,
            "group": {"id": g.id, "name": g.name, "color": g.color, "avatar_url": g.avatar_url,
                      "accounts": [{"platform": p, "id": a} for p, a in sorted(keys) if cm_clients.shows(p)]},
            "share": cm_share.share_out(s)}

