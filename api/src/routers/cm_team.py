"""cm.chapote.fr — équipe (membres, rôles cm, groupes autorisés) et transferts de comptes.

Équipe (une organisation Chapote) :
  GET    /api/cm/team?org_id=                     membres, invitations, mon rôle
  POST   /api/cm/team                             créer une équipe (on en devient admin)
  POST   /api/cm/team/{org}/members               inviter (compte existant : membre direct ; sinon invitation)
  PATCH  /api/cm/team/{org}/members/{email}       rôle cm (admin | editor | viewer) et groupes autorisés
  DELETE /api/cm/team/{org}/members/{user_id}     retirer de l'équipe
  DELETE /api/cm/team/{org}/invitations/{id}      annuler une invitation
Inviter / retirer : administrateur de l'équipe chapote.fr. Rôles cm : admin cm ou de l'équipe.

Comptes (un compte = un seul espace Chapote) :
  POST   /api/cm/accounts/{platform}/{id}/transfer  vers un de mes espaces (immédiat) ou une personne (à accepter)
  GET    /api/cm/transfers                          reçus (à accepter) et envoyés (en attente)
  POST   /api/cm/transfers/{id}/accept|decline ; DELETE /api/cm/transfers/{id} (annuler)
  POST   /api/cm/accounts/claim                     reprise par preuve (jeton reçu en connectant le compte
                                                    chez la plateforme alors qu'il était relié ailleurs)
Le compte part avec son planning À VENIR ; l'historique reste dans l'ancien espace.
"""
from datetime import timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.services.cm_launch import gate as cm_launch_gate
from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm import CmGroup, CmGroupShare, CmMemberRole, CmProfile, CmTransfer
from src.models.user import Invitation, Membership, Organization, User
from src.routers.cm import get_cm_user
from src.core.security import get_membership
from src.routers.tiktok import Tenant, _team_tenant, _tenant
from src.services import cm_access, cm_share, platforms
from src.services import cm_service as cm
from src.services.platforms import PlatformName
from src.i18n import LANG
from src.services.email_service import email_languages
from src.services.org_service import ensure_not_last_admin
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/cm", tags=["cm-team"], dependencies=[Depends(cm_launch_gate)])

invite_limiter = RateLimiter("rl:cminvite:", 40, 3600)
transfer_limiter = RateLimiter("rl:cmtransfer:", 20, 3600)
TRANSFER_TTL = timedelta(days=14)


# --------------------------------------------------------------------------
# Équipe
# --------------------------------------------------------------------------

async def _invitee_lang(db: AsyncSession, email: str, target: Optional[User]) -> Optional[str]:
    """Langue de l'e-mail d'invitation : sa préférence Chapote CM si la personne a un compte,
    sinon la langue de la personne qui invite (celle de la requête)."""
    if target is not None:
        return (await email_languages(db, [email])).get(email.lower())
    return LANG.get()


async def _org_admin(db: AsyncSession, user: User, org_id: int) -> Membership:
    m = (await db.execute(select(Membership).where(Membership.user_id == user.id,
                                                   Membership.organization_id == org_id))).scalar_one_or_none()
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Équipe introuvable")
    if m.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul un administrateur de l'équipe peut gérer ses membres.")
    return m


async def _valid_groups(db: AsyncSession, org_id: int, ids: Optional[list[int]]) -> Optional[list[int]]:
    if not ids:
        return None
    rows = list((await db.execute(select(CmGroup.id).where(CmGroup.id.in_(ids), CmGroup.organization_id == org_id))).scalars())
    if len(rows) != len(set(ids)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Groupe introuvable")
    return sorted(rows)


async def _set_role(db: AsyncSession, org_id: int, email: str, role: str, group_ids: Optional[list[int]]) -> None:
    row = (await db.execute(select(CmMemberRole).where(CmMemberRole.organization_id == org_id,
                                                       CmMemberRole.email == email))).scalar_one_or_none()
    if row is None:
        row = CmMemberRole(organization_id=org_id, email=email)
        db.add(row)
    row.role = role
    row.group_ids = None if role == "admin" else group_ids


@router.get("/team")
async def get_team(org_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Une équipe dont je suis membre : ses membres et invitations (gestion de l'équipe, comme chapote.fr). Un
    tiroir (-N, ou une équipe dont je ne suis pas membre, traduite en son propriétaire) : son propriétaire et moi."""
    member = org_id > 0 and await get_membership(org_id, user, db) is not None
    tenant = await (_team_tenant(db, user, org_id) if member else _tenant(db, user, org_id))
    if not tenant.org_id:
        # Tiroir d'une personne (plus d'équipe dans cm) : son propriétaire, et moi ; le partage passe par les groupes.
        owner = await db.get(User, tenant.owner_user_id)
        members = [{"user_id": owner.id, "name": owner.name, "email": owner.email, "org_role": "admin", "cm_role": "admin",
                    "group_ids": None, "is_owner": True, "you": owner.id == user.id}] if owner else []
        if tenant.owner_user_id != user.id:
            members.append({"user_id": user.id, "name": user.name, "email": user.email, "org_role": "member",
                            "cm_role": tenant.cm_role, "group_ids": tenant.group_ids, "is_owner": False, "you": True})
        return {"org_id": tenant.space_id, "name": await _drawer_name(db, tenant, user), "my_role": tenant.cm_role,
                "my_group_ids": tenant.group_ids, "can_manage_members": False,
                "can_manage_roles": tenant.cm_role == "admin", "members": members, "invitations": []}
    org = await db.get(Organization, org_id)
    roles = {r.email: r for r in (await db.execute(select(CmMemberRole).where(CmMemberRole.organization_id == org_id))).scalars()}
    rows = (await db.execute(select(User, Membership).join(Membership, Membership.user_id == User.id)
                             .where(Membership.organization_id == org_id).order_by(Membership.created_at))).all()
    members = []
    for u, m in rows:
        r = roles.get((u.email or "").lower())
        cm_role = "admin" if m.role == "admin" else (r.role if r else "editor")
        members.append({"user_id": u.id, "name": u.name, "email": u.email, "org_role": m.role, "cm_role": cm_role,
                        "group_ids": None if cm_role == "admin" else (r.group_ids if r else None),
                        "is_owner": org.owner_user_id == u.id, "you": u.id == user.id})
    invites = []
    for i in (await db.execute(select(Invitation).where(Invitation.organization_id == org_id))).scalars():
        r = roles.get(i.email.lower())
        invites.append({"id": i.id, "email": i.email, "org_role": i.role,
                        "cm_role": "admin" if i.role == "admin" else (r.role if r else "editor"),
                        "group_ids": r.group_ids if r else None})
    if tenant.group_ids is not None:     # limité à des groupes : ni la liste de l'équipe, ni ses invitations
        members, invites = [m for m in members if m["you"] or m["is_owner"]], []
    return {"org_id": org_id, "name": org.name, "my_role": tenant.cm_role, "my_group_ids": tenant.group_ids,
            "can_manage_members": tenant.role == "admin", "can_manage_roles": tenant.cm_role == "admin",
            "members": members, "invitations": invites}


# cm ne crée plus d'équipe ni n'invite à une équipe (docs/CM_FUSION_SPEC.md) : partager = ajouter quelqu'un à un
# groupe (Partage). Ces deux routes ne servent plus aux interfaces ; une ancienne app reçoit 410 avec la marche à suivre.
TEAM_GONE = "Cette version de l'app ne peut plus créer de groupe de personnes ainsi : partagez un groupe depuis Partage."


@router.post("/team")
async def create_team(user: User = Depends(get_cm_user)):
    raise HTTPException(status.HTTP_410_GONE, TEAM_GONE)


@router.post("/team/{org_id}/members")
async def invite(org_id: int, user: User = Depends(get_cm_user)):
    raise HTTPException(status.HTTP_410_GONE, TEAM_GONE)


class RoleIn(BaseModel):
    role: Literal["admin", "editor", "viewer"]
    group_ids: Optional[list[int]] = None


@router.patch("/team/{org_id}/members/{email}")
async def set_role(org_id: int, email: str, body: RoleIn, db: AsyncSession = Depends(get_db),
                   user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "admin")
    email = email.lower()
    member = (await db.execute(select(Membership).join(User, User.id == Membership.user_id).where(
        Membership.organization_id == org_id, func.lower(User.email) == email))).scalar_one_or_none()
    pending = (await db.execute(select(Invitation).where(Invitation.organization_id == org_id,
                                                         Invitation.email == email))).scalar_one_or_none()
    if member is None and pending is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Membre introuvable")
    if (member and member.role == "admin") or (pending and pending.role == "admin"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Un administrateur de l'équipe est toujours administrateur dans cm : changez son rôle d'équipe d'abord.")
    if member and member.user_id == user.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Vous ne pouvez pas changer votre propre rôle.")
    await _set_role(db, org_id, email, body.role, await _valid_groups(db, org_id, body.group_ids))
    await db.commit()
    return {"ok": True}


@router.delete("/team/{org_id}/members/{user_id}")
async def remove_member(org_id: int, user_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    await _org_admin(db, user, org_id)
    m = (await db.execute(select(Membership).where(Membership.user_id == user_id,
                                                   Membership.organization_id == org_id))).scalar_one_or_none()
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Membre introuvable")
    if m.role == "admin":
        await ensure_not_last_admin(db, org_id, "Impossible de retirer le dernier administrateur de l'équipe.")
    target = await db.get(User, user_id)
    await db.delete(m)
    if target:
        row = (await db.execute(select(CmMemberRole).where(CmMemberRole.organization_id == org_id,
                                                           CmMemberRole.email == (target.email or "").lower()))).scalar_one_or_none()
        if row:
            await db.delete(row)
    await db.commit()
    return {"ok": True}


@router.delete("/team/{org_id}/invitations/{invitation_id}")
async def cancel_invitation(org_id: int, invitation_id: int, db: AsyncSession = Depends(get_db),
                            user: User = Depends(get_cm_user)):
    await _org_admin(db, user, org_id)
    inv = await db.get(Invitation, invitation_id)
    if inv is None or inv.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation introuvable")
    row = (await db.execute(select(CmMemberRole).where(CmMemberRole.organization_id == org_id,
                                                       CmMemberRole.email == inv.email.lower()))).scalar_one_or_none()
    await db.delete(inv)
    if row:
        await db.delete(row)
    await db.commit()
    return {"ok": True}


# --------------------------------------------------------------------------
# Transferts de comptes
# --------------------------------------------------------------------------

class TransferIn(BaseModel):
    org_id: Optional[int] = None              # espace actuel du compte
    to_org_id: Optional[int] = None           # vers une de mes équipes…
    to_perso: bool = False                    # … ou mon espace perso
    to_email: Optional[EmailStr] = None       # … ou une autre personne (elle doit accepter)


async def _dest(db: AsyncSession, user: User, org_id: Optional[int]) -> Tenant:
    dest = await _tenant(db, user, org_id)
    cm_access.require(dest, "admin")
    return dest


def _transfer_out(t: CmTransfer, acc, names: dict) -> dict:
    return {"id": t.id, "platform": t.platform, "account_id": t.account_id,
            "account_name": cm.account_name(t.platform, acc) if acc else None,
            "to_email": t.to_email, "from": names.get(t.id), "status": t.status,
            "expires_at": t.expires_at.isoformat() + "Z", "created_at": t.created_at.isoformat() + "Z"}


@router.post("/accounts/{platform}/{account_id}/transfer")
async def transfer(platform: PlatformName, account_id: int, body: TransferIn,
                   db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, body.org_id)
    acc = await cm.get_account(db, tenant, platform, account_id)
    cm_access.require_owner(tenant, platform, acc, user)        # changer de propriétaire : le propriétaire du compte
    if not await transfer_limiter.check(f"{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de transferts : réessayez dans une heure.")
    if body.to_email:
        email = body.to_email.lower()
        if email == (user.email or "").lower():
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choisissez la destination dans la liste.")
        pending = (await db.execute(select(CmTransfer).where(CmTransfer.platform == platform, CmTransfer.account_id == acc.id,
                                                             CmTransfer.status == "pending"))).scalars().all()
        for p in pending:
            p.status, p.resolved_at, p.resolved_by_user_id = "cancelled", utcnow(), user.id
        db.add(CmTransfer(platform=platform, account_id=acc.id, from_organization_id=tenant.org_id,
                          from_user_id=tenant.owner_user_id, created_by_user_id=user.id, to_email=email,
                          status="pending", expires_at=utcnow() + TRANSFER_TTL))
        await db.commit()
        return {"pending": True, "message": f"Transfert proposé à {email} : il sera fait quand cette personne l'acceptera dans cm."}
    if not body.to_perso and body.to_org_id is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choisissez la destination du compte.")
    dest = await _dest(db, user, None if body.to_perso else body.to_org_id)
    if dest.key == tenant.key:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ce compte est déjà chez vous.")
    result = await cm_access.move_account(db, platform, acc, dest, user.id)
    return {"moved": True, **result}


@router.get("/transfers")
async def list_transfers(db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    now = utcnow()
    incoming = (await db.execute(select(CmTransfer).where(CmTransfer.to_email == (user.email or "").lower(),
                                                          CmTransfer.status == "pending", CmTransfer.expires_at > now))).scalars().all()
    outgoing = (await db.execute(select(CmTransfer).where(CmTransfer.created_by_user_id == user.id,
                                                          CmTransfer.status == "pending", CmTransfer.expires_at > now))).scalars().all()
    names: dict[int, str] = {}
    for t in incoming:
        sender = await db.get(User, t.created_by_user_id) if t.created_by_user_id else None
        names[t.id] = (sender.name or sender.email) if sender else None
    out = {"incoming": [], "outgoing": []}
    for key, rows in (("incoming", incoming), ("outgoing", outgoing)):
        for t in rows:
            acc = await db.get(platforms.get(t.platform).model, t.account_id)
            out[key].append(_transfer_out(t, acc, names))
    return out


class AcceptIn(BaseModel):
    org_id: Optional[int] = None              # espace d'arrivée (vide = perso)


async def _incoming(db: AsyncSession, user: User, transfer_id: int) -> CmTransfer:
    t = (await db.execute(select(CmTransfer).where(CmTransfer.id == transfer_id).with_for_update())).scalar_one_or_none()
    if t is None or t.to_email != (user.email or "").lower():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Transfert introuvable")
    if t.status != "pending" or t.expires_at <= utcnow():
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce transfert n'est plus en attente.")
    return t


@router.post("/transfers/{transfer_id}/accept")
async def accept_transfer(transfer_id: int, body: AcceptIn, db: AsyncSession = Depends(get_db),
                          user: User = Depends(get_cm_user)):
    t = await _incoming(db, user, transfer_id)
    acc = await db.get(platforms.get(t.platform).model, t.account_id)
    still = acc is not None and acc.revoked_at is None and (
        (t.from_organization_id and acc.organization_id == t.from_organization_id)
        or (t.from_user_id and acc.owner_user_id == t.from_user_id))
    if not still:
        t.status, t.resolved_at = "cancelled", utcnow()
        await db.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce compte n'est plus chez la personne qui l'a proposé : transfert annulé.")
    dest = await _dest(db, user, body.org_id)
    t.status, t.resolved_at, t.resolved_by_user_id = "accepted", utcnow(), user.id
    result = await cm_access.move_account(db, t.platform, acc, dest, user.id)
    return {"moved": True, **result}


@router.post("/transfers/{transfer_id}/decline")
async def decline_transfer(transfer_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    t = await _incoming(db, user, transfer_id)
    t.status, t.resolved_at, t.resolved_by_user_id = "declined", utcnow(), user.id
    await db.commit()
    return {"ok": True}


@router.delete("/transfers/{transfer_id}")
async def cancel_transfer(transfer_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    t = await db.get(CmTransfer, transfer_id)
    if t is None or t.created_by_user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Transfert introuvable")
    if t.status == "pending":
        t.status, t.resolved_at, t.resolved_by_user_id = "cancelled", utcnow(), user.id
        await db.commit()
    return {"ok": True}


CLAIM_REMOVED = ("La reprise d'un compte passe désormais par une demande à son propriétaire. "
                 "Mettez à jour l'application puis reconnectez le compte.")


@router.post("/accounts/claim")
async def claim():
    """Retiré : la reprise immédiate d'un compte par preuve OAuth prenait le compte sans prévenir son propriétaire.
    Une seule règle désormais, la demande (POST /api/cm/account-requests, même jeton de reprise). Aucun client
    publié ne l'appelle plus ; 410 pour les clients d'API et les anciennes versions du site restées ouvertes."""
    raise HTTPException(status.HTTP_410_GONE, {"code": "claim_removed", "message": CLAIM_REMOVED})



# --------------------------------------------------------------------------
# Personnes et partage par compte / par groupe
# --------------------------------------------------------------------------
# Un seul tiroir par personne (fusion cm) : partager un groupe de mon tiroir crée seulement le partage
# (cm_group_shares), avec un rôle par groupe ; aucune équipe ni Membership n'est créée, ni à l'envoi ni à
# l'acceptation. Une équipe qui a encore des données cm (avant la migration) garde l'ancien chemin.
# Les routes /shares, PATCH /people et POST /people/remove ci-dessous sont celles de l'app d'avant la page
# Partage : elles restent pour les versions déjà installées et passent par le partage par groupe, sans
# jamais donner plus (voir chaque route). La page Partage utilise routers/cm_sharing.py.


def _space_models():
    """Tout ce qui appartient aux comptes d'une personne et déménage avec eux. Le Drive en fait partie : il était
    oublié ici, et l'équipe créée au premier partage se retrouvait sans Drive (publications refusées)."""
    from src.models.cm import (CmComment as _C, CmDriveLink as _D, CmGroup as _G, CmKeywordRule as _K, CmPost as _P,
                               CmProposal as _R, CmSource as _S)
    # Comptes (et publications propres) de chaque plateforme, ordre du registre : TikTok, YouTube, Instagram.
    # Threads et Facebook n'en déclarent pas (space_models vide) : comportement actuel conservé, à signaler.
    accounts = tuple(m for a in platforms.ALL for m in a.space_models)
    return accounts + (_P, _G, _S, _D, _K, _R, _C)


async def ensure_shareable(db: AsyncSession, user: User, tenant: Tenant) -> Tenant:
    """Ne crée plus rien (fusion cm) : un groupe de mon tiroir se partage tel quel, sans équipe ni Membership.
    Gardée pour les appels restants jusqu'au ménage de l'étape 6."""
    return tenant


async def _drawer_name(db: AsyncSession, tenant, user: User) -> Optional[str]:
    """Nom d'un tiroir : celui que j'ai choisi pour le mien (null : « Mes comptes » côté clients) ; « Comptes de
    <nom> » pour celui d'une autre personne."""
    if tenant.owner_user_id == user.id:
        prof = await db.get(CmProfile, user.id)
        return (prof.perso_name if prof else None) or None
    return f"Comptes de {cm_share.display_name(await db.get(User, tenant.owner_user_id))}"


async def drawer_shares(db: AsyncSession, owner_id: int, email: Optional[str] = None) -> list[CmGroupShare]:
    """Partages des groupes du tiroir de cette personne (d'une adresse si `email`)."""
    stmt = select(CmGroupShare).join(CmGroup, CmGroup.id == CmGroupShare.group_id).where(
        CmGroup.owner_user_id == owner_id, CmGroup.organization_id.is_(None))
    if email is not None:
        stmt = stmt.where(CmGroupShare.email == email.lower())
    return list((await db.execute(stmt.order_by(CmGroupShare.created_at, CmGroupShare.id))).scalars())


async def drawer_people(db: AsyncSession, owner_id: int) -> list[dict]:
    """Personnes invitées sur les groupes du tiroir d'une personne, même forme que org_people (sans équipe : ni
    membre, ni invitation à l'équipe, ni ligne de rôle)."""
    shares: dict[str, list] = {}
    for s in await drawer_shares(db, owner_id):
        shares.setdefault(s.email, []).append(s)
    users = {(u.email or "").lower(): u for u in (await db.execute(select(User).where(
        func.lower(User.email).in_(list(shares) or [""])))).scalars()}
    return [{"email": e, "user": users.get(e), "member": None, "invite": None, "row": None, "shares": ss, "org_admin": False}
            for e, ss in shares.items()]


async def _drawer_groups(db: AsyncSession, owner_id: int, ids: list[int]) -> set[int]:
    """Groupes demandés, tous du tiroir de cette personne (400 sinon)."""
    if not ids:
        return set()
    rows = set((await db.execute(select(CmGroup.id).where(CmGroup.id.in_(ids), CmGroup.owner_user_id == owner_id,
                                                          CmGroup.organization_id.is_(None)))).scalars())
    if len(rows) != len(set(ids)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Groupe introuvable")
    return rows


async def org_shares(db: AsyncSession, org_id: int, email: Optional[str] = None) -> list[CmGroupShare]:
    """Partages des groupes de cette équipe (d'une personne si `email`)."""
    stmt = select(CmGroupShare).join(CmGroup, CmGroup.id == CmGroupShare.group_id).where(CmGroup.organization_id == org_id)
    if email is not None:
        stmt = stmt.where(CmGroupShare.email == email.lower())
    return list((await db.execute(stmt.order_by(CmGroupShare.created_at, CmGroupShare.id))).scalars())


def _unrestricted(row: Optional[CmMemberRole]) -> bool:
    return row is None or (row.group_ids is None and row.account_keys is None)


def _scope_out(row: Optional[CmMemberRole], org_admin: bool, joined: bool = True, shares: list = ()) -> dict:
    """Comptes auxquels la personne a accès : tous (admin de l'équipe, ou membre sans limite), sinon ses groupes
    (partagés, acceptés ou en attente, et ceux d'avant) et comptes donnés un par un."""
    if org_admin or (joined and _unrestricted(row)):
        return {"all": True, "groups": [], "accounts": []}
    groups = {int(g) for g in (row.group_ids or [])} if row is not None else set()
    groups |= {s.group_id for s in shares if s.status != "declined"}
    return {"all": False, "groups": sorted(groups), "accounts": list(row.account_keys or []) if row is not None else []}


def _person_role(org_admin: bool, row: Optional[CmMemberRole], shares: list, joined: bool) -> str:
    """Rôle résumé d'une personne : admin de l'équipe, sinon le plus haut de ses groupes et de ses accès d'avant
    (plafonné à « Peut publier » quand ces accès sont limités à des comptes)."""
    if org_admin:
        return "admin"
    roles = [s.role for s in shares if s.status != "declined"]
    if row is None:
        if joined:
            roles.append("editor")                     # membre sans rôle cm : éditeur de tous les comptes
    elif _unrestricted(row):
        roles.append(row.role if row.role in cm_access.LEVEL else "editor")
    elif row.account_keys or set(row.group_ids or []) - {s.group_id for s in shares}:
        roles.append(cm_access._cap(row.role))
    return max(roles, key=lambda r: cm_access.LEVEL.get(r, 0)) if roles else "viewer"


async def org_people(db: AsyncSession, org_id: int) -> list[dict]:
    """Toutes les personnes qui ont (ou auront) accès à cette équipe : membres, invitations à l'équipe et personnes
    invitées sur un groupe. {email, user, member, invite, row, shares, org_admin}."""
    roles = {r.email: r for r in (await db.execute(select(CmMemberRole).where(CmMemberRole.organization_id == org_id))).scalars()}
    shares: dict[str, list] = {}
    for s in await org_shares(db, org_id):
        shares.setdefault(s.email, []).append(s)
    out: dict[str, dict] = {}
    for u, m in (await db.execute(select(User, Membership).join(Membership, Membership.user_id == User.id)
                                  .where(Membership.organization_id == org_id).order_by(Membership.created_at))).all():
        email = (u.email or "").lower()
        out[email] = {"email": email, "user": u, "member": m, "invite": None}
    for i in (await db.execute(select(Invitation).where(Invitation.organization_id == org_id).order_by(Invitation.id))).scalars():
        out.setdefault(i.email.lower(), {"email": i.email.lower(), "user": None, "member": None})["invite"] = i
    pending = [e for e in shares if e not in out]
    users = {(u.email or "").lower(): u for u in (await db.execute(select(User).where(
        func.lower(User.email).in_(pending or [""])))).scalars()}
    for e in pending:
        out[e] = {"email": e, "user": users.get(e), "member": None, "invite": None}
    for e, p in out.items():
        p.setdefault("invite", None)
        p["row"], p["shares"] = roles.get(e), shares.get(e, [])
        p["org_admin"] = (p["member"] is not None and p["member"].role == "admin") or (p["invite"] is not None and p["invite"].role == "admin")
    return list(out.values())


@router.get("/people")
async def people(org_id: Optional[int] = None, q: Optional[str] = None,
                 sort: Literal["added", "name", "role"] = "added", order: Literal["asc", "desc"] = "asc",
                 db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Qui a accès à cet espace, avec quel rôle et à quels comptes (invités sur un groupe compris)."""
    tenant = await _tenant(db, user, org_id)
    if not tenant.org_id:
        return await _drawer_people_out(db, user, tenant, q, sort, order)
    org = await db.get(Organization, org_id)
    out = []
    for p in await org_people(db, org_id):
        if p["member"] is None and p["invite"] is None and all(s.status == "declined" for s in p["shares"]):
            continue
        joined = p["member"] is not None or p["invite"] is not None
        pending = p["member"] is None and not any(s.status == "accepted" for s in p["shares"])
        u = p["user"]
        item = {"user_id": u.id if u and p["member"] else None, "name": cm_share.display_name(u) if u else None,
                "email": u.email if u and p["member"] else p["email"], "role": _person_role(p["org_admin"], p["row"], p["shares"], joined),
                "owner": bool(p["member"]) and org.owner_user_id == p["member"].user_id, "you": bool(u) and u.id == user.id,
                "pending": pending, "scope": _scope_out(p["row"], p["org_admin"], joined, p["shares"])}
        if p["invite"] is not None:
            item["invitation_id"] = p["invite"].id
        # Personne limitée à des groupes : elle ne voit que le propriétaire et les personnes de ses groupes.
        if tenant.group_ids is not None and not (item["owner"] or item["you"] or set(tenant.group_ids) & {
                s.group_id for s in p["shares"] if s.status != "declined"}):
            continue
        out.append(item)
    out = _filter_sort(out, q, sort, order)
    return {"org_id": org_id, "name": org.name, "my_role": tenant.cm_role, "can_manage": tenant.cm_role == "admin", "people": out}


def _filter_sort(out: list, q, sort: str, order: str) -> list:
    needle = (q or "").strip().lower() if isinstance(q, str) else ""
    if needle:
        out = [p for p in out if needle in f"{p['name'] or ''} {p['email']}".lower()]
    if sort != "added":
        rank = {"admin": 0, "editor": 1, "viewer": 2}
        out.sort(key=(lambda p: (p["name"] or p["email"]).lower()) if sort == "name" else (lambda p: rank[p["role"]]),
                 reverse=order == "desc")
    elif order == "desc":
        out.reverse()
    return out


async def _drawer_people_out(db: AsyncSession, user: User, tenant, q, sort: str, order: str) -> dict:
    """Qui a accès à un tiroir : son propriétaire (tout), puis les personnes invitées sur ses groupes (une personne
    limitée à des groupes ne voit que le propriétaire et les personnes de ses groupes)."""
    owner = await db.get(User, tenant.owner_user_id)
    out = [{"user_id": owner.id, "name": cm_share.display_name(owner), "email": owner.email, "role": "admin", "owner": True,
            "you": owner.id == user.id, "pending": False, "scope": {"all": True, "groups": [], "accounts": []}}] if owner else []
    me = (user.email or "").lower()
    for p in await drawer_people(db, tenant.owner_user_id):
        live = [s for s in p["shares"] if s.status != "declined"]
        if not live:
            continue
        u = p["user"]
        accepted = any(s.status == "accepted" for s in live)
        item = {"user_id": u.id if u and accepted else None, "name": cm_share.display_name(u) if u else None,
                "email": p["email"], "role": _person_role(False, None, p["shares"], False), "owner": False,
                "you": p["email"] == me, "pending": not accepted, "scope": _scope_out(None, False, False, p["shares"])}
        if tenant.group_ids is not None and not (item["you"] or set(tenant.group_ids) & {s.group_id for s in live}):
            continue
        out.append(item)
    return {"org_id": tenant.space_id, "name": await _drawer_name(db, tenant, user), "my_role": tenant.cm_role,
            "can_manage": tenant.cm_role == "admin", "people": _filter_sort(out, q, sort, order)}


class ShareIn(BaseModel):
    org_id: Optional[int] = None
    email: EmailStr
    role: Literal["admin", "editor", "viewer"] = "editor"
    platform: Optional[PlatformName] = None   # partager un compte…
    account_id: Optional[int] = None
    group_id: Optional[int] = None                                         # … ou un groupe
    all: bool = False                                                      # … ou tous les comptes


async def _member_rows(db: AsyncSession, org_id: int, email: str):
    member = (await db.execute(select(Membership).join(User, User.id == Membership.user_id).where(
        Membership.organization_id == org_id, func.lower(User.email) == email))).scalar_one_or_none()
    invite = (await db.execute(select(Invitation).where(Invitation.organization_id == org_id,
                                                        Invitation.email == email))).scalar_one_or_none()
    row = (await db.execute(select(CmMemberRole).where(CmMemberRole.organization_id == org_id,
                                                       CmMemberRole.email == email))).scalar_one_or_none()
    return member, invite, row


def _shared_message(s: CmGroupShare) -> str:
    if s.status == "accepted":
        return f"Accès de {s.email} mis à jour."
    return f"Invitation envoyée à {s.email} : l'accès s'ouvrira quand cette personne l'acceptera dans Partage."


@router.post("/shares")
async def share(body: ShareIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Ancienne route (app d'avant la page Partage) : partager un groupe, un compte ou tous les comptes. Elle passe par
    le partage par groupe et ne donne jamais plus : un groupe → invitation sur ce groupe ; un compte (ou « tout ») →
    invitation sur le groupe « Accès de <e-mail> », avec ce compte (ou tous les comptes d'aujourd'hui). Le niveau,
    Admin compris, ne vaut que pour les comptes du groupe ; la personne est prévenue et accepte dans Partage."""
    email = body.email.lower()
    if body.group_id is not None and not body.all:
        s = await share_group(body.group_id, GroupShareIn(email=email, role=body.role), db, user)
        g = await db.get(CmGroup, body.group_id)
        target = await cm_share.user_by_email(db, email)
        return {"org_id": cm_access.space_of(g, user.id), "ok": True, "invited": target is None, "group_id": g.id,
                "share": s, "message": _shared_message(await db.get(CmGroupShare, s["id"]))}
    tenant = await _tenant(db, user, body.org_id)
    cm_access.require(tenant, "admin")
    if not await invite_limiter.check(f"{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de partages : réessayez dans une heure.")
    if email == (user.email or "").lower():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "C'est votre propre adresse.")
    if body.all:
        keys = [(p, a.id) for p, a in await cm.tenant_accounts(db, tenant)]
    elif body.platform and body.account_id is not None:
        keys = [(body.platform, (await cm.get_account(db, tenant, body.platform, body.account_id)).id)]
    else:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choisissez ce que vous partagez.")
    if tenant.org_id:                        # équipe pas encore migrée : un administrateur de l'équipe voit déjà tout
        member, invite, _ = await _member_rows(db, tenant.org_id, email)
        if (member is not None and member.role == "admin") or (invite is not None and invite.role == "admin"):
            return {"org_id": tenant.org_id, "ok": True, "message": f"{email} a déjà accès à tout (administrateur)."}
    # Un compte (ou « tout ») : rangé dans un groupe visible « Accès de <e-mail> » (créé ou réutilisé), partagé ;
    # aucune équipe n'est créée.
    g = await cm_share.implicit_group(db, tenant, email)
    await cm_share.add_accounts(db, g, keys)
    s, notify = await cm_share.upsert_share(db, g, email, body.role, user)
    if notify:
        await cm_share.notify_invitation(db, s, g, user)
    await db.commit()
    target = await cm_share.user_by_email(db, email)
    return {"org_id": tenant.space_id, "ok": True, "invited": target is None, "group_id": g.id,
            "share": cm_share.share_out(s), "message": _shared_message(s)}


class PersonPatch(BaseModel):
    org_id: Optional[int] = None              # null : mon tiroir
    email: EmailStr
    role: Literal["admin", "editor", "viewer"]
    all: bool = True
    groups: list[int] = Field(default_factory=list)
    accounts: list[str] = Field(default_factory=list)


LEGACY_NO_EXTEND = ("Cette version de l'app ne peut plus étendre l'accès d'une personne : mettez l'app à jour, "
                    "ou utilisez « Donner accès » dans Partage sur cm.chapote.fr.")
LEGACY_NO_ADMIN = ("Le niveau Admin ne vaut plus que pour les comptes d'un groupe : mettez l'app à jour pour le "
                   "donner depuis Partage.")


@router.patch("/people")
async def update_person(body: PersonPatch, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Ancienne route (app d'avant la page Partage) : niveau et comptes d'une personne. Elle ne fait plus que réduire
    ou changer de niveau : le niveau s'applique à ses groupes partagés et à ses accès d'avant ; des groupes / comptes
    retirés de la liste perdent leur accès. Étendre l'accès, ou faire d'un membre un administrateur de tous les
    comptes, est refusé avec un message traduit (cela passe par une invitation, que la personne accepte)."""
    tenant = await _tenant(db, user, body.org_id)
    cm_access.require(tenant, "admin")
    email = body.email.lower()
    if not tenant.org_id:
        return await _update_drawer_person(db, user, tenant, body, email)
    org = await db.get(Organization, body.org_id)
    member, invite, row = await _member_rows(db, body.org_id, email)
    shares = [s for s in await org_shares(db, body.org_id, email) if s.status != "declined"]
    if member is None and invite is None and not shares:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Personne introuvable")
    if member is not None and (member.user_id == user.id or member.user_id == org.owner_user_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Le rôle du propriétaire et le vôtre ne se changent pas ici.")
    org_admin = (member is not None and member.role == "admin") or (invite is not None and invite.role == "admin")
    current = _scope_out(row, org_admin, member is not None or invite is not None, shares)
    groups = set(await _valid_groups(db, body.org_id, body.groups) or [])
    keys = set()
    for k in body.accounts:
        p, _, a = k.partition(":")
        if p not in platforms.NAMES or not a.isdigit():
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Compte invalide.")
        await cm.get_account(db, tenant, p, int(a))
        keys.add(f"{p}:{int(a)}")
    want_all = body.all
    if not current["all"] and (want_all or groups - set(current["groups"]) or keys - set(current["accounts"])):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, LEGACY_NO_EXTEND)
    if body.role == "admin" and current["all"] and not org_admin:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, LEGACY_NO_ADMIN)
    if org_admin and body.role != "admin":                 # admin de l'équipe rétrogradé : une réduction
        if member is not None:
            await ensure_not_last_admin(db, body.org_id, "Il faut au moins un administrateur.")
            member.role = "member"
        if invite is not None:
            invite.role = "member"
    if row is None and (member is not None or invite is not None) and (body.role != "editor" or not want_all):
        row = CmMemberRole(organization_id=body.org_id, email=email, role=body.role)
        db.add(row)
    if row is not None:
        row.role = body.role
        if not want_all:
            row.group_ids = sorted({int(g) for g in (row.group_ids or [])} & groups if not current["all"] else groups)
            row.account_keys = sorted(set(row.account_keys or []) & keys if not current["all"] else keys)
    removed = []
    for s in shares:
        if not want_all and s.group_id not in groups:
            removed.append(s.group_id)
            await db.delete(s)
        else:
            s.role = body.role
    await db.flush()
    if removed:
        await cm_access.recompute_member(db, body.org_id, email, removed=tuple(removed))
    await db.commit()
    return {"ok": True}


async def _update_drawer_person(db: AsyncSession, user: User, tenant, body: "PersonPatch", email: str) -> dict:
    """PATCH /people sur mon tiroir : mêmes règles que pour une équipe (réduire ou changer de niveau, jamais étendre),
    appliquées aux seuls partages de mes groupes."""
    shares = [s for s in await drawer_shares(db, tenant.owner_user_id, email) if s.status != "declined"]
    if email == (user.email or "").lower():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Le rôle du propriétaire et le vôtre ne se changent pas ici.")
    if not shares:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Personne introuvable")
    groups = await _drawer_groups(db, tenant.owner_user_id, body.groups)
    for k in body.accounts:
        p, _, a = k.partition(":")
        if p not in platforms.NAMES or not a.isdigit():
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Compte invalide.")
        await cm.get_account(db, tenant, p, int(a))
    # Sur un tiroir, une personne n'a jamais « tous les comptes » ni de comptes donnés un par un : seulement des groupes.
    if body.all or groups - {s.group_id for s in shares} or body.accounts:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, LEGACY_NO_EXTEND)
    for s in shares:
        if s.group_id not in groups:
            await db.delete(s)
        else:
            s.role = body.role
            if s.role != "editor":
                s.keywords = False
    await db.commit()
    return {"ok": True}


class PersonRef(BaseModel):
    org_id: Optional[int] = None              # null : mon tiroir
    email: EmailStr


async def remove_access(db: AsyncSession, org: Organization, email: str) -> bool:
    """Retire tout accès de `email` à cette équipe : membre, invitation, rôle, groupes partagés (les comptes, le
    planning et la bibliothèque restent). False si rien à retirer. Le propriétaire n'est jamais retiré."""
    member, invite, row = await _member_rows(db, org.id, email)
    shares = await org_shares(db, org.id, email)
    if member is None and invite is None and not shares:
        return False
    if member is not None:
        if member.user_id == org.owner_user_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "La personne qui a créé ces comptes ne peut pas être retirée.")
        if member.role == "admin":
            await ensure_not_last_admin(db, org.id, "Il faut au moins un administrateur.")
        await db.delete(member)
    for x in [invite, row, *shares]:
        if x is not None:
            await db.delete(x)
    return True


@router.post("/people/remove")
async def remove_person(body: PersonRef, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Retire tout accès à l'espace, groupes partagés compris (les comptes, le planning et la bibliothèque restent)."""
    tenant = await _tenant(db, user, body.org_id)
    cm_access.require(tenant, "admin")
    email = body.email.lower()
    if not tenant.org_id:
        if email == (user.email or "").lower():
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "La personne qui a créé ces comptes ne peut pas être retirée.")
        shares = await drawer_shares(db, tenant.owner_user_id, email)
        if not shares:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Personne introuvable")
        for x in shares:
            await db.delete(x)
    elif not await remove_access(db, await db.get(Organization, body.org_id), email):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Personne introuvable")
    await db.commit()
    return {"ok": True}


@router.get("/shares/{platform}/{account_id}")
async def account_access(platform: PlatformName, account_id: int, org_id: Optional[int] = None,
                         db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Qui a accès à ce compte (tout l'espace, ou par partage du compte ou d'un de ses groupes)."""
    tenant = await _tenant(db, user, org_id)
    await cm.get_account(db, tenant, platform, account_id)
    data = await people(org_id, None, "added", "asc", db, user)
    from src.models.cm import CmGroupAccount
    groups = set((await db.execute(select(CmGroupAccount.group_id).where(
        CmGroupAccount.platform == platform, CmGroupAccount.account_id == account_id))).scalars())
    key = f"{platform}:{account_id}"
    return [p for p in data["people"] if p["scope"]["all"] or key in p["scope"]["accounts"]
            or groups & set(p["scope"]["groups"])]


# --------------------------------------------------------------------------
# Partage par groupe (rôle par groupe) et invitations reçues ; droits par compte ; nom affiché, apparence
# --------------------------------------------------------------------------

resend_limiter = RateLimiter("rl:cmresend:", 3, 3600)
# Renvois par personne qui invite ET adresse invitée (tous groupes confondus), et par adresse invitée toutes
# personnes confondues : un compte ne peut pas faire partir des dizaines d'e-mails vers une même adresse en
# multipliant les groupes partagés avec elle.
resend_person_limiter = RateLimiter("rl:cmresendp:", 3, 3600)
resend_to_limiter = RateLimiter("rl:cmresendto:", 10, 3600)
RESEND_PERSON_LIMIT = "Invitations déjà renvoyées plusieurs fois à cette personne : réessayez dans une heure."


async def check_resend_person(user: User, email: str) -> None:
    """429 avant tout envoi si la personne qui invite (ou l'ensemble des personnes) a trop renvoyé à cette adresse."""
    email = (email or "").lower()
    if not await resend_person_limiter.check(f"{user.id}:{email}") or not await resend_to_limiter.check(f"to:{email}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, RESEND_PERSON_LIMIT)


async def _group_admin(db: AsyncSession, user: User, group_id: int) -> tuple[CmGroup, Tenant]:
    g = await db.get(CmGroup, group_id)
    tenant = await cm_access._tenant_for_group(db, user, g) if g is not None else None
    if tenant is None or not cm_access.group_allowed(tenant, g.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Groupe introuvable")
    if cm_access.LEVEL.get(tenant.cm_role, 0) < 2 and cm_access.role_for_group(tenant, g.id) != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul un administrateur du groupe peut le partager.")
    return g, tenant


@router.get("/groups/{group_id}/shares")
async def group_shares(group_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    g, _ = await _group_admin(db, user, group_id)
    rows = list((await db.execute(select(CmGroupShare).where(CmGroupShare.group_id == g.id)
                                  .order_by(CmGroupShare.created_at))).scalars())
    # Nom de la personne quand elle a un compte (comme la vue Personnes) ; sinon null : l'adresse suffit.
    users = {(u.email or "").lower(): u for u in (await db.execute(select(User).where(
        func.lower(User.email).in_([s.email for s in rows] or [""])))).scalars()}
    return [{**cm_share.share_out(s), "name": ((u.name or "").strip() or None) if (u := users.get(s.email)) else None}
            for s in rows]


class GroupShareIn(BaseModel):
    email: EmailStr
    role: Literal["admin", "editor", "viewer"] = "editor"
    keywords: Optional[bool] = None           # « Peut modifier les mots-clés » (avec « Peut publier »)


@router.post("/groups/{group_id}/shares")
async def share_group(group_id: int, body: GroupShareIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Partage un groupe avec une personne (rôle sur ce groupe) : elle est prévenue (e-mail, cloche) et l'accepte
    dans Partage. Déjà acceptée : le rôle est mis à jour tout de suite."""
    g, tenant = await _group_admin(db, user, group_id)
    if not await invite_limiter.check(f"{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de partages : réessayez dans une heure.")
    email = body.email.lower()
    if email == (user.email or "").lower():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "C'est votre propre adresse.")
    # Groupe de mon tiroir : le partage suffit (aucune équipe, aucune Membership).
    s, notify = await cm_share.upsert_share(db, g, email, body.role, user, body.keywords)
    if notify:
        await cm_share.notify_invitation(db, s, g, user)
    await db.commit()
    return cm_share.share_out(s)


@router.post("/groups/{group_id}/shares/{share_id}/resend")
async def resend_group_share(group_id: int, share_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Renvoie l'invitation (e-mail et cloche) à une personne qui n'a pas encore répondu."""
    g, _ = await _group_admin(db, user, group_id)
    s = await db.get(CmGroupShare, share_id)
    if s is None or s.group_id != g.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Partage introuvable")
    await resend_share(db, s, g, user)
    await db.commit()
    return cm_share.share_out(s)


async def resend_share(db: AsyncSession, s: CmGroupShare, g: CmGroup, user: User) -> None:
    if s.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette personne a déjà répondu à l'invitation.")
    if not await resend_limiter.check(str(s.id)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Invitation déjà renvoyée plusieurs fois : réessayez dans une heure.")
    await check_resend_person(user, s.email)
    await cm_share.notify_invitation(db, s, g, user)


@router.delete("/groups/{group_id}/shares/{share_id}")
async def unshare_group(group_id: int, share_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    g, _ = await _group_admin(db, user, group_id)
    s = await db.get(CmGroupShare, share_id)
    if s is None or s.group_id != g.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Partage introuvable")
    email = s.email
    await db.delete(s)
    await db.flush()
    await cm_access.recompute_member(db, g.organization_id, email, removed=(g.id,))
    await db.commit()
    return {"ok": True}


@router.get("/invitations")
async def my_invitations(db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Groupes partagés avec moi, en attente de réponse : qui invite (nom affiché), propriétaire, niveau, comptes."""
    rows = (await db.execute(select(CmGroupShare, CmGroup).join(CmGroup, CmGroup.id == CmGroupShare.group_id).where(
        CmGroupShare.email == (user.email or "").lower(), CmGroupShare.status == "pending")
        .order_by(CmGroupShare.created_at))).all()
    out = []
    for s, g in rows:
        by = await db.get(User, s.invited_by_user_id) if s.invited_by_user_id else None
        n = len(await cm_access._group_accounts(db, g.id))
        out.append({**cm_share.share_out(s), "group_name": g.name, "group_color": g.color, "accounts": n,
                    "org_id": cm_access.space_of(g, user.id),
                    "owner": await cm_share.owner_name(db, g.organization_id, g.owner_user_id),
                    "group_avatar_url": g.avatar_url, "group_description": g.description,
                    "invited_by": cm_share.display_name(by),
                    # Adresse pas encore confirmée : accepter est refusé, Partage propose de renvoyer la confirmation.
                    "needs_verification": not user.email_verified})
    return out


async def _my_share(db: AsyncSession, user: User, share_id: int) -> CmGroupShare:
    s = await db.get(CmGroupShare, share_id)
    if s is None or s.email != (user.email or "").lower():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation introuvable")
    return s


NEEDS_VERIFICATION = "Confirmez d'abord votre adresse e-mail pour accepter cette invitation."


@router.post("/invitations/{share_id}/accept")
async def accept_invitation(share_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    s = await _my_share(db, user, share_id)
    # L'invitation vise une adresse : il faut l'avoir prouvée (lien de confirmation, ou compte Google), sinon
    # quiconque inscrit cette adresse avant la personne invitée prendrait sa place. Refuser reste possible.
    if not user.email_verified:
        raise HTTPException(status.HTTP_403_FORBIDDEN, NEEDS_VERIFICATION)
    g = await db.get(CmGroup, s.group_id)
    s.status, s.user_id, s.responded_at = "accepted", user.id, utcnow()
    await db.flush()
    await cm_access.recompute_member(db, g.organization_id, s.email)
    await db.commit()
    return {**cm_share.share_out(s), "group_name": g.name, "org_id": cm_access.space_of(g, user.id)}


@router.post("/invitations/{share_id}/decline")
async def decline_invitation(share_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    s = await _my_share(db, user, share_id)
    g = await db.get(CmGroup, s.group_id)
    s.status, s.responded_at = "declined", utcnow()
    await db.flush()
    await cm_access.recompute_member(db, g.organization_id, s.email)
    await db.commit()
    return cm_share.share_out(s)


@router.get("/me/capabilities")
async def capabilities(db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Rôle effectif sur chaque compte visible, tous espaces confondus : où afficher « + », quoi proposer à la
    publication. key = « plateforme:id » ; role = admin | editor | viewer ; owner = nom du propriétaire."""
    accounts = []
    for t in await cm_access._all_tenants(db, user):
        owner = await cm_share.owner_name(db, t.org_id, t.owner_user_id)
        mine = t.owner_user_id == user.id if not t.org_id else (await db.get(Organization, t.org_id)).owner_user_id == user.id
        for p, a in await cm.tenant_accounts(db, t):
            accounts.append({"key": f"{p}:{a.id}", "platform": p, "id": a.id, "org_id": t.space_id,
                             "role": cm_access.role_for(t, p, a.id), "owner": owner, "mine": mine})
    return {"can_publish_any": any(a["role"] in ("admin", "editor") for a in accounts), "accounts": accounts}


class ProfileIn(BaseModel):
    perso_name: Optional[str] = Field(None, max_length=80)
    display_name: Optional[str] = Field(None, max_length=120)
    palette: Optional[Literal["warm", "ocean", "forest"]] = None
    theme: Optional[Literal["system", "light", "dark"]] = None
    language: Optional[Literal["system", "fr", "en"]] = None


def _profile_out(p: Optional[CmProfile], user: User) -> dict:
    return {"perso_name": (p.perso_name if p else None) or "Espace perso", "display_name": cm_share.display_name(user),
            "palette": (p.palette if p else None) or "warm", "theme": (p.theme if p else None) or "system",
            "language": (p.language if p else None) or "system",
            "prefs_rev": p.prefs_rev if p else 0}


@router.get("/profile")
async def get_profile(db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Nom affiché (celui que voient les personnes avec qui je partage), nom de l'espace perso et apparence
    (couleur, clair / sombre), communs au site et à l'app.
    `prefs_rev` : numéro de l'apparence ; un appareil ne réapplique que si ce numéro a changé."""
    return _profile_out(await db.get(CmProfile, user.id), user)


@router.patch("/profile")
async def set_profile(body: ProfileIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Champs envoyés seulement : nom affiché (= nom du compte, vu dans les invitations et les partages), nom de
    l'espace perso (vide = « Espace perso »), couleur, clair / sombre."""
    p = await db.get(CmProfile, user.id)
    if p is None:
        p = CmProfile(user_id=user.id, prefs_rev=0)
        db.add(p)
    sent = body.model_fields_set
    if "display_name" in sent:
        name = " ".join((body.display_name or "").split())
        if not name:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Donnez le nom que les autres verront.")
        user.name = name
    if "perso_name" in sent:
        p.perso_name = (body.perso_name or "").strip() or None
    changed = False
    for k in ("palette", "theme", "language"):
        if k in sent and getattr(body, k) is not None and getattr(body, k) != getattr(p, k):
            setattr(p, k, getattr(body, k))
            changed = True
    if changed:
        p.prefs_rev = (p.prefs_rev or 0) + 1
    await db.commit()
    return _profile_out(p, user)
