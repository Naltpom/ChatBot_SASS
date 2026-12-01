"""cm.chapote.fr — API de la page Partage (web et app) : les personnes, ce qu'on partage avec moi, « Donner accès ».

On partage des GROUPES de comptes ; le niveau reçu (Admin, Peut publier, Lecture seule) ne vaut que pour les comptes
du groupe. Les personnes listées sont celles qui ont accès à ce que je gère : tous les groupes de mon tiroir, et les
groupes partagés avec moi dont je suis admin (seulement ceux-là). Aucune équipe n'est créée (fusion cm). Pendant la
transition, une équipe qui a encore des données cm garde l'ancien affichage : ses accès d'avant le partage par
groupe (membre de l'équipe, comptes donnés un par un) apparaissent dans `other_access`.

  GET    /api/cm/sharing/people                     personnes (nom affiché, statut, groupes, nombre de comptes, rôles)
  PATCH  /api/cm/sharing/people/{email}             changer son niveau {role, group_ids?} (sur mes groupes)
  POST   /api/cm/sharing/people/{email}/resend      renvoyer ses invitations en attente (e-mail + cloche)
  DELETE /api/cm/sharing/people/{email}             lui retirer l'accès partout où je gère
  GET    /api/cm/sharing/shared-with-me             ce qu'on partage avec moi (propriétaire, groupes, niveau)
  POST   /api/cm/sharing/leave                      quitter {org_id, group_id?}
  POST   /api/cm/sharing/give                       « Donner accès » : comptes cochés + e-mail + niveau, en un appel
Invitations reçues : GET /api/cm/invitations, POST /api/cm/invitations/{id}/accept|decline (cm_team) ; liens
d'invitation : cm_invite_links ; nom affiché : GET / PATCH /api/cm/profile (display_name).
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.services.cm_launch import gate as cm_launch_gate
from src.core.config import settings
from src.core.database import get_db
from src.models.cm import CmGroup, CmGroupShare, CmMemberRole
from src.models.user import Membership, Organization, User
from src.routers import cm_team
from src.routers.cm import get_cm_user
from src.routers.tiktok import _tenant_of
from src.services import cm_access, cm_share, platforms
from src.services import cm_service as cm
from src.services.platforms import PlatformName
from src.services.email_service import send_org_member_email

router = APIRouter(prefix="/api/cm/sharing", tags=["cm-sharing"], dependencies=[Depends(cm_launch_gate)])

Role = Literal["admin", "editor", "viewer"]
LEVEL = cm_access.LEVEL


def _label(role: str) -> str:
    return cm_share.ROLE_LABEL.get(role, role)


def _top(roles) -> Optional[str]:
    roles = [r for r in roles if r]
    return max(roles, key=lambda r: LEVEL.get(r, 0)) if roles else None


# --------------------------------------------------------------------------
# Ce que je gère : espaces dont je suis administrateur, groupes partagés dont je suis admin
# --------------------------------------------------------------------------

async def _contexts(db: AsyncSession, user: User) -> list[dict]:
    """[{tenant, org, space, key, full, groups {id: CmGroup}, active {(plateforme, id)}}] des tiroirs (et équipes pas
    encore migrées) où je gère quelque chose. `org` : l'équipe, ou None pour le tiroir d'une personne ; `space` :
    l'identifiant de tiroir émis (null = le mien, -N, ou l'id de l'équipe)."""
    out = []
    for t in await cm_access._all_tenants(db, user):
        full = t.cm_role == "admin"
        if t.org_id:
            stmt = select(CmGroup).where(CmGroup.organization_id == t.org_id)
        else:
            stmt = select(CmGroup).where(CmGroup.owner_user_id == t.owner_user_id, CmGroup.organization_id.is_(None))
        groups = {g.id: g for g in (await db.execute(stmt)).scalars()
                  if full or (cm_access.group_allowed(t, g.id) and cm_access.role_for_group(t, g.id) == "admin")}
        if not full and not groups:
            continue
        if not t.org_id and t.owner_user_id == user.id and not groups:
            continue                                      # mon tiroir sans groupe : rien de partagé
        out.append({"tenant": t, "org": await db.get(Organization, t.org_id) if t.org_id else None,
                    "space": t.space_id, "key": t.key, "full": full, "groups": groups,
                    "active": {(p, a.id) for p, a in await cm.tenant_accounts(db, t)}})
    return out


async def _ctx_people(db: AsyncSession, ctx: dict) -> list[dict]:
    if ctx["org"] is not None:
        return await cm_team.org_people(db, ctx["org"].id)
    return await cm_team.drawer_people(db, ctx["tenant"].owner_user_id)


async def _ctx_shares(db: AsyncSession, ctx: dict, email: str) -> list[CmGroupShare]:
    if ctx["org"] is not None:
        return await cm_team.org_shares(db, ctx["org"].id, email)
    return await cm_team.drawer_shares(db, ctx["tenant"].owner_user_id, email)


async def _group_keys(db: AsyncSession, group_ids) -> dict[int, set]:
    from src.models.cm import CmGroupAccount
    out: dict[int, set] = {g: set() for g in group_ids}
    if out:
        for gid, p, a in (await db.execute(select(CmGroupAccount.group_id, CmGroupAccount.platform, CmGroupAccount.account_id)
                                           .where(CmGroupAccount.group_id.in_(list(out))))).all():
            out[gid].add((p, a))
    return out


def _legacy_keys(group_ids, account_keys, keys_of: dict) -> set:
    """Comptes des accès d'avant le partage par groupe (groupes et comptes donnés un par un)."""
    out = set()
    for g in group_ids:
        out |= keys_of.get(int(g), set())
    for k in account_keys:
        p, _, a = str(k).partition(":")
        if a.isdigit():
            out.add((p, int(a)))
    return out


async def _people(db: AsyncSession, user: User, only: Optional[str] = None) -> list[dict]:
    me = (user.email or "").lower()
    by_email: dict[str, dict] = {}
    for ctx in await _contexts(db, user):
        org, full, groups, active = ctx["org"], ctx["full"], ctx["groups"], ctx["active"]
        space, key = ctx["space"], ctx["key"]
        if org is not None:
            all_groups = list((await db.execute(select(CmGroup.id).where(CmGroup.organization_id == org.id))).scalars())
        else:
            all_groups = list(groups)
        keys_of = await _group_keys(db, all_groups)
        for p in await _ctx_people(db, ctx):
            email = p["email"]
            if email == me or (only is not None and email != only):
                continue
            shares = [s for s in p["shares"] if s.group_id in groups]
            entry = by_email.setdefault(email, {"email": email, "user": p["user"], "groups": [], "other_access": [],
                                                "keys": set(), "can_manage": False})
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
            row = p["row"]
            legacy_groups = ({int(g) for g in row.group_ids or []} - {s.group_id for s in p["shares"]}) if row else set()
            legacy_accounts = list(row.account_keys or []) if row else []
            joined = p["member"] is not None or p["invite"] is not None
            everything = p["org_admin"] or (joined and cm_team._unrestricted(row))
            if org is not None and full and joined and (everything or legacy_groups or legacy_accounts):
                owner = p["member"] is not None and p["member"].user_id == org.owner_user_id
                keys = active if everything else _legacy_keys(legacy_groups, legacy_accounts, keys_of) & active
                role = "admin" if p["org_admin"] else (row.role if row and row.role in LEVEL else "editor")
                if not everything:
                    role = cm_access._cap(role)
                entry["other_access"].append({"org_id": org.id, "role": role, "role_label": _label(role), "all": everything,
                                              "accounts": len(keys), "pending": p["member"] is None, "owner": owner,
                                              "team_admin": p["org_admin"]})
                entry["keys"] |= {(key, *k) for k in keys}
                entry["can_manage"] = entry["can_manage"] or not owner
    out = []
    for e in by_email.values():
        if not e["groups"] and not e["other_access"]:
            continue
        statuses = {g["status"] for g in e["groups"]} | {"pending" if o["pending"] else "accepted" for o in e["other_access"]}
        status_ = next(s for s in ("accepted", "pending", "declined") if s in statuses)
        role = _top([g["role"] for g in e["groups"] if g["status"] != "declined"] + [o["role"] for o in e["other_access"]]) or "viewer"
        u = e["user"]
        out.append({"email": e["email"], "name": cm_share.display_name(u) if u else None, "has_account": u is not None,
                    "status": status_, "role": role, "role_label": _label(role), "accounts": len(e["keys"]),
                    "groups": e["groups"], "other_access": e["other_access"], "can_manage": e["can_manage"]})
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


ADMIN_ON_GROUP = "Le niveau Admin se donne sur un groupe : partagez-lui un groupe avec ce niveau."


class RoleIn(BaseModel):
    role: Role
    group_ids: Optional[list[int]] = None        # vide : tous ses groupes que je gère
    keywords: Optional[bool] = None              # « Peut modifier les mots-clés » sur ces groupes (avec « Peut publier »)


@router.patch("/people/{email}")
async def set_person_role(email: str, body: RoleIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Nouveau niveau de la personne sur mes groupes (ou ceux listés). Ses accès d'avant suivent, sans jamais faire
    d'elle un administrateur de tous les comptes (le niveau Admin ne vaut que pour un groupe)."""
    email = email.lower()
    changed, admin_on_all = 0, False
    for ctx in await _contexts(db, user):
        for s in await _ctx_shares(db, ctx, email):
            if s.group_id in ctx["groups"] and (body.group_ids is None or s.group_id in body.group_ids):
                s.role = body.role
                if body.keywords is not None:
                    s.keywords = bool(body.keywords)
                if s.role != "editor":
                    s.keywords = False
                changed += 1
        if ctx["org"] is None or not ctx["full"] or body.group_ids is not None:
            continue                                     # tiroir d'une personne : seulement des groupes
        member, invite, row = await cm_team._member_rows(db, ctx["org"].id, email)
        org_admin = (member is not None and member.role == "admin") or (invite is not None and invite.role == "admin")
        if org_admin or (member is None and invite is None):
            continue
        if body.role == "admin" and cm_team._unrestricted(row):
            admin_on_all = True                      # Admin de tous les comptes : jamais par ce biais
        elif row is None:
            if body.role != "editor":
                db.add(CmMemberRole(organization_id=ctx["org"].id, email=email, role=body.role))
            changed += 1
        else:
            row.role = body.role
            changed += 1
    if not changed:
        if admin_on_all:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, ADMIN_ON_GROUP)
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Personne introuvable")
    await db.commit()
    return await _one(db, user, email)


@router.post("/people/{email}/resend")
async def resend(email: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Renvoie ses invitations en attente : UN seul e-mail (qui mentionne les autres) et une cloche par partage ;
    invitation à l'équipe d'avant : son e-mail. Limites vérifiées avant tout envoi (par partage, par personne qui
    invite et adresse, par adresse) : un refus ne laisse jamais une partie des e-mails déjà partis."""
    email = email.lower()
    shares: list[tuple] = []
    invites: list[tuple] = []
    for ctx in await _contexts(db, user):
        for s in await _ctx_shares(db, ctx, email):
            if s.group_id in ctx["groups"] and s.status == "pending":
                shares.append((s, ctx["groups"][s.group_id]))
        if ctx["org"] is None:
            continue
        _, invite, _ = await cm_team._member_rows(db, ctx["org"].id, email)
        if ctx["full"] and invite is not None:
            invites.append((ctx["org"], invite))
    if not shares and not invites:
        raise HTTPException(status.HTTP_409_CONFLICT, "Aucune invitation en attente pour cette personne.")
    await cm_team.check_resend_person(user, email)
    # Partage déjà renvoyé 3 fois dans l'heure : sauté (les autres partent quand même).
    shares = [(s, g) for s, g in shares if await cm_team.resend_limiter.check(str(s.id))]
    invites = [(o, i) for o, i in invites if await cm_team.resend_limiter.check(f"inv:{i.id}")]
    if not shares and not invites:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Invitation déjà renvoyée plusieurs fois : réessayez dans une heure.")
    for i, (s, g) in enumerate(shares):
        await cm_share.notify_invitation(db, s, g, user, email=i == 0, others=len(shares) - 1 if i == 0 else 0)
    for org, invite in invites:
        send_org_member_email(email, org.name, invite.role, existing=False,
                              app_url=settings.CM_URL or settings.APP_URL, lang=await cm_team._invitee_lang(db, email, None))
    await db.commit()
    return {"ok": True, "resent": len(shares) + len(invites)}


@router.delete("/people/{email}")
async def remove_everywhere(email: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Retire l'accès de la personne partout où je gère : mes groupes partagés, et tout accès aux équipes dont je suis
    administrateur (sauf à leur propriétaire). Les comptes, le planning et la bibliothèque restent."""
    email = email.lower()
    removed = 0
    for ctx in await _contexts(db, user):
        org = ctx["org"]
        if org is not None:
            member, _, _ = await cm_team._member_rows(db, org.id, email)
            if ctx["full"] and not (member is not None and member.user_id == org.owner_user_id):
                removed += int(await cm_team.remove_access(db, org, email))
                continue
        gone = []
        for s in await _ctx_shares(db, ctx, email):
            if s.group_id in ctx["groups"]:
                gone.append(s.group_id)
                await db.delete(s)
        if gone:
            await db.flush()
            await cm_access.recompute_member(db, org.id if org is not None else None, email, removed=tuple(gone))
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
    affiché), groupes et niveau sur chacun, nombre de comptes. Pendant la transition, une équipe pas encore migrée
    garde son entrée (`full_access` : accès à tous ses comptes, membre de l'équipe)."""
    out = []
    for t in await cm_access._all_tenants(db, user):
        if not t.org_id:
            if t.owner_user_id == user.id:
                continue
            rows = (await db.execute(select(CmGroupShare, CmGroup).join(CmGroup, CmGroup.id == CmGroupShare.group_id).where(
                CmGroup.owner_user_id == t.owner_user_id, CmGroup.organization_id.is_(None), cm_access._my_shares(user))
                .order_by(CmGroup.name))).all()
            owner = await cm_share.owner_name(db, None, t.owner_user_id)
            name = f"Comptes de {owner}"
            full = None
        else:
            org = await db.get(Organization, t.org_id)
            if org is None or org.owner_user_id == user.id:
                continue
            rows = (await db.execute(select(CmGroupShare, CmGroup).join(CmGroup, CmGroup.id == CmGroupShare.group_id).where(
                CmGroup.organization_id == org.id, CmGroupShare.email == (user.email or "").lower(),
                CmGroupShare.status == "accepted").order_by(CmGroup.name))).all()
            owner, name = await cm_share.owner_name(db, org.id, None), org.name
            full = {"role": t.cm_role, "role_label": _label(t.cm_role)} if t.allowed is None else None
        keys_of = await _group_keys(db, [g.id for _, g in rows])
        active = {(p, a.id) for p, a in await cm.tenant_accounts(db, t)}
        groups = [{"share_id": s.id, "group_id": g.id, "group_name": g.name, "group_color": g.color,
                   "group_avatar_url": g.avatar_url, "group_description": g.description, "role": s.role,
                   "role_label": _label(s.role), "accounts": len(keys_of[g.id] & active)} for s, g in rows]
        if not groups and full is None and not active:
            continue                                      # plus rien de partagé ici
        role = _top([g["role"] for g in groups] + ([full["role"]] if full else [])) or t.cm_role
        out.append({"org_id": t.space_id, "org_name": name, "owner": owner,
                    "role": role, "role_label": _label(role), "accounts": len(active), "groups": groups,
                    "full_access": full})
    return out


class LeaveIn(BaseModel):
    org_id: int
    group_id: Optional[int] = None             # un seul groupe ; vide : tout ce que cette personne partage avec moi


@router.post("/leave")
async def leave(body: LeaveIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Quitter ce qu'une personne partage avec moi (`org_id` = son tiroir, -N ; un id d'équipe est traduit en son
    propriétaire), ou un seul de ses groupes."""
    me = (user.email or "").lower()
    if body.org_id > 0 and await cm_access.team_has_cm_data(db, body.org_id):
        return await _leave_team(body, db, user)
    owner_id = -body.org_id if body.org_id < 0 else await cm_access.team_owner(db, body.org_id)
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


async def _leave_team(body: LeaveIn, db: AsyncSession, user: User) -> dict:
    """Équipe pas encore migrée : ancien chemin (Membership et ligne de rôle)."""
    me = (user.email or "").lower()
    org = await db.get(Organization, body.org_id)
    member = (await db.execute(select(Membership).where(Membership.organization_id == body.org_id,
                                                        Membership.user_id == user.id))).scalar_one_or_none()
    if org is None or member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Partage introuvable")
    if org.owner_user_id == user.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ces comptes sont à vous : il n'y a rien à quitter.")
    if body.group_id is None:
        await cm_team.remove_access(db, org, me)
        await db.commit()
        return {"ok": True}
    s = next((s for s in await cm_team.org_shares(db, org.id, me) if s.group_id == body.group_id), None)
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Partage introuvable")
    await db.delete(s)
    await db.flush()
    await cm_access.recompute_member(db, org.id, me, removed=(body.group_id,))
    # Plus rien de partagé avec moi ici (et pas membre à part entière) : je quitte tout à fait.
    row = (await db.execute(select(CmMemberRole).where(CmMemberRole.organization_id == org.id,
                                                       CmMemberRole.email == me))).scalar_one_or_none()
    # (Ligne sans limite, group_ids None : membre de l'équipe qui voit tout, il reste.)
    if member.role != "admin" and row is not None and row.group_ids is not None and not row.group_ids \
            and not row.account_keys \
            and not await cm_team.org_shares(db, org.id, me):
        await db.delete(row)
        await db.delete(member)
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
    Comptes ajoutés : tous ceux de l'espace pour son administrateur ; les siens seulement pour l'admin d'un groupe."""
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
        if tenant is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{first_adapter.account_label} introuvable.")
        cm_access.require(tenant, "admin")
        g = None
    accs = [(p, await cm.get_account(db, tenant, p, a)) for p, a in picked]
    if g is not None:
        have = await cm_access._group_accounts(db, g.id)
        if tenant.cm_role != "admin" and any((p, a.id) not in have and a.connected_by_user_id != user.id for p, a in accs):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Vous ne pouvez ajouter au groupe que vos propres comptes.")
    if g is None:                            # aucune équipe : un groupe de mon tiroir, partagé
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
                      "accounts": [{"platform": p, "id": a} for p, a in sorted(keys)]},
            "share": cm_share.share_out(s)}

