"""cm.chapote.fr — transferts de comptes, partage par groupe (invitations), personnes d'un tiroir, profil.

Il n'y a plus d'équipe dans cm (docs/CM_FUSION.md) : tout est dans le tiroir d'une personne, et partager = ajouter
quelqu'un à un groupe. Les routes /api/cm/team… (équipes de cm) n'existent plus.

Comptes (un compte = un seul tiroir) :
  POST   /api/cm/accounts/{platform}/{id}/transfer  vers une personne (elle l'accepte)
  GET    /api/cm/transfers                          reçus (à accepter) et envoyés (en attente)
  POST   /api/cm/transfers/{id}/accept|decline ; DELETE /api/cm/transfers/{id} (annuler)
  POST   /api/cm/accounts/claim                     reprise par preuve (jeton reçu en connectant le compte
                                                    chez la plateforme alors qu'il était relié ailleurs)
Le compte part avec son planning À VENIR ; l'historique reste chez l'ancien propriétaire.
"""
from datetime import timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StrictBool, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.services.cm_launch import gate as cm_launch_gate
from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm import CmGroup, CmGroupShare, CmProfile, CmTransfer
from src.models.user import User
from src.routers.cm import capture_clients, get_cm_user
from src.routers.tiktok import Tenant, _tenant
from src.services import cm_access, cm_clients, cm_share, platforms
from src.services import cm_service as cm
from src.services.platforms import PlatformName
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/cm", tags=["cm-team"], dependencies=[Depends(cm_launch_gate), Depends(capture_clients)])

invite_limiter = RateLimiter("rl:cminvite:", 40, 3600)
transfer_limiter = RateLimiter("rl:cmtransfer:", 20, 3600)
TRANSFER_TTL = timedelta(days=14)


# --------------------------------------------------------------------------
# Transferts de comptes
# --------------------------------------------------------------------------

class TransferIn(BaseModel):
    org_id: Optional[int] = None              # tiroir actuel du compte
    to_email: Optional[EmailStr] = None       # la personne qui le reprend (elle doit accepter)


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
    if not body.to_email:
        # Plus de transfert direct entre « mes espaces » (anciennes versions : to_perso / to_org_id) : une personne n'a
        # qu'un tiroir, le compte y est déjà.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ce compte est déjà chez vous : indiquez à qui le transférer.")
    email = body.to_email.lower()
    if email == (user.email or "").lower():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choisissez la destination dans la liste.")
    pending = (await db.execute(select(CmTransfer).where(CmTransfer.platform == platform, CmTransfer.account_id == acc.id,
                                                         CmTransfer.status == "pending"))).scalars().all()
    for p in pending:
        p.status, p.resolved_at, p.resolved_by_user_id = "cancelled", utcnow(), user.id
    db.add(CmTransfer(platform=platform, account_id=acc.id, from_user_id=tenant.owner_user_id,
                      created_by_user_id=user.id, to_email=email,
                      status="pending", expires_at=utcnow() + TRANSFER_TTL))
    await db.commit()
    return {"pending": True, "message": f"Transfert proposé à {email} : il sera fait quand cette personne l'acceptera dans cm."}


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
    for item in out["incoming"]:
        item["needs_verification"] = not user.email_verified
    return out


TRANSFER_NEEDS_VERIFICATION = "Confirmez d'abord votre adresse e-mail pour répondre à ce transfert."


class AcceptIn(BaseModel):
    org_id: Optional[int] = None              # tiroir d'arrivée (vide = le mien)


async def _incoming(db: AsyncSession, user: User, transfer_id: int) -> CmTransfer:
    t = (await db.execute(select(CmTransfer).where(CmTransfer.id == transfer_id).with_for_update())).scalar_one_or_none()
    if t is None or t.to_email != (user.email or "").lower():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Transfert introuvable")
    if t.status != "pending" or t.expires_at <= utcnow():
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce transfert n'est plus en attente.")
    # Le transfert vise une adresse : sans l'avoir prouvée, quiconque l'inscrit à la place de la personne visée
    # recevrait le compte, ou pourrait refuser à sa place.
    if not user.email_verified:
        raise HTTPException(status.HTTP_403_FORBIDDEN, TRANSFER_NEEDS_VERIFICATION)
    return t


@router.post("/transfers/{transfer_id}/accept")
async def accept_transfer(transfer_id: int, body: AcceptIn, db: AsyncSession = Depends(get_db),
                          user: User = Depends(get_cm_user)):
    t = await _incoming(db, user, transfer_id)
    acc = await db.get(platforms.get(t.platform).model, t.account_id)
    still = acc is not None and acc.revoked_at is None and t.from_user_id is not None \
        and acc.owner_user_id == t.from_user_id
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
# Personnes d'un tiroir (anciennes routes de l'app d'avant la page Partage)
# --------------------------------------------------------------------------
# Partager un groupe de mon tiroir crée seulement le partage (cm_group_shares), avec un rôle par groupe ; aucune
# équipe ni Membership. Les routes GET /people, /shares, PATCH /people et POST /people/remove ci-dessous sont celles
# de l'app d'avant la page Partage : elles restent pour les versions déjà installées et passent par le partage par
# groupe, sans jamais donner plus (voir chaque route). La page Partage utilise routers/cm_sharing.py.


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
    """Personnes invitées sur les groupes du tiroir d'une personne : [{email, user, shares}]."""
    shares: dict[str, list] = {}
    for s in await drawer_shares(db, owner_id):
        shares.setdefault(s.email, []).append(s)
    users = {(u.email or "").lower(): u for u in (await db.execute(select(User).where(
        func.lower(User.email).in_(list(shares) or [""])))).scalars()}
    return [{"email": e, "user": users.get(e), "shares": ss} for e, ss in shares.items()]


async def _drawer_groups(db: AsyncSession, owner_id: int, ids: list[int]) -> set[int]:
    """Groupes demandés, tous du tiroir de cette personne (400 sinon)."""
    if not ids:
        return set()
    rows = set((await db.execute(select(CmGroup.id).where(CmGroup.id.in_(ids), CmGroup.owner_user_id == owner_id,
                                                          CmGroup.organization_id.is_(None)))).scalars())
    if len(rows) != len(set(ids)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Groupe introuvable")
    return rows


def _scope_out(shares: list) -> dict:
    """Comptes auxquels une personne invitée a accès : ses groupes partagés (acceptés ou en attente)."""
    return {"all": False, "groups": sorted({s.group_id for s in shares if s.status != "declined"}), "accounts": []}


def _person_role(shares: list) -> str:
    """Rôle résumé d'une personne invitée : le plus haut de ses groupes."""
    roles = [s.role for s in shares if s.status != "declined"]
    return max(roles, key=lambda r: cm_access.LEVEL.get(r, 0)) if roles else "viewer"


@router.get("/people")
async def people(org_id: Optional[int] = None, q: Optional[str] = None,
                 sort: Literal["added", "name", "role"] = "added", order: Literal["asc", "desc"] = "asc",
                 db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Qui a accès à ce tiroir, avec quel rôle et à quels comptes : son propriétaire (tout), puis les personnes
    invitées sur ses groupes (une personne limitée à des groupes ne voit que le propriétaire et les personnes de ses
    groupes)."""
    tenant = await _tenant(db, user, org_id)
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
                "email": p["email"], "role": _person_role(p["shares"]), "owner": False,
                "you": p["email"] == me, "pending": not accepted, "scope": _scope_out(p["shares"])}
        if tenant.group_ids is not None and not (item["you"] or set(tenant.group_ids) & {s.group_id for s in live}):
            continue
        out.append(item)
    return {"org_id": tenant.space_id, "name": await _drawer_name(db, tenant, user), "my_role": tenant.cm_role,
            "can_manage": tenant.cm_role == "admin", "people": _filter_sort(out, q, sort, order)}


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


class ShareIn(BaseModel):
    org_id: Optional[int] = None
    email: EmailStr
    role: Literal["admin", "editor", "viewer"] = "editor"
    platform: Optional[PlatformName] = None   # partager un compte…
    account_id: Optional[int] = None
    group_id: Optional[int] = None                                         # … ou un groupe
    all: bool = False                                                      # … ou tous les comptes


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
    # Un compte (ou « tout ») : rangé dans un groupe visible « Accès de <e-mail> » (créé ou réutilisé), partagé.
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


@router.patch("/people")
async def update_person(body: PersonPatch, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Ancienne route (app d'avant la page Partage) : niveau et groupes d'une personne sur mon tiroir. Elle ne fait
    que réduire ou changer de niveau : le niveau s'applique à ses groupes partagés ; des groupes retirés de la liste
    perdent leur accès. Étendre l'accès (tous les comptes, un autre groupe, des comptes un par un) est refusé avec un
    message traduit (cela passe par une invitation, que la personne accepte)."""
    tenant = await _tenant(db, user, body.org_id)
    cm_access.require(tenant, "admin")
    email = body.email.lower()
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


@router.post("/people/remove")
async def remove_person(body: PersonRef, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Retire tout accès à mon tiroir : ses groupes partagés (les comptes, le planning et la bibliothèque restent)."""
    tenant = await _tenant(db, user, body.org_id)
    cm_access.require(tenant, "admin")
    email = body.email.lower()
    if email == (user.email or "").lower():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La personne qui a créé ces comptes ne peut pas être retirée.")
    shares = await drawer_shares(db, tenant.owner_user_id, email)
    if not shares:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Personne introuvable")
    for x in shares:
        await db.delete(x)
    await db.commit()
    return {"ok": True}


@router.get("/shares/{platform}/{account_id}")
async def account_access(platform: PlatformName, account_id: int, org_id: Optional[int] = None,
                         db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Qui a accès à ce compte (le propriétaire du tiroir, ou par partage d'un de ses groupes)."""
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
    await db.delete(s)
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
        n = len(cm_clients.accounts(await cm_access._group_accounts(db, g.id)))
        out.append({**cm_share.share_out(s), "group_name": g.name, "group_color": g.color, "accounts": n,
                    "org_id": cm_access.space_of(g, user.id),
                    "owner": await cm_share.owner_name(db, g.owner_user_id),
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
    await db.commit()
    return {**cm_share.share_out(s), "group_name": g.name, "org_id": cm_access.space_of(g, user.id)}


@router.post("/invitations/{share_id}/decline")
async def decline_invitation(share_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    s = await _my_share(db, user, share_id)
    s.status, s.responded_at = "declined", utcnow()
    await db.commit()
    return cm_share.share_out(s)


@router.get("/me/capabilities")
async def capabilities(db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Rôle effectif sur chaque compte visible, tous tiroirs confondus : où afficher « + », quoi proposer à la
    publication (plateformes que le client sait afficher). key = « plateforme:id » ; role = admin | editor | viewer ;
    owner = nom du propriétaire."""
    accounts = []
    for t in await cm_access._all_tenants(db, user):
        owner = await cm_share.owner_name(db, t.owner_user_id)
        mine = t.owner_user_id == user.id
        for p, a in cm_clients.accounts(await cm.tenant_accounts(db, t)):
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
    mon tiroir (vide = « Mes comptes »), couleur, clair / sombre."""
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


AppId = Literal["content", "community", "clip", "chain"]
APPS_PREFS_DEFAULT = {"open": "last", "last": None, "seen": [], "portal_new": True, "hide_unavailable_kinds": False}


class AppsPrefsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    open: Optional[Literal["last", "portal"] | AppId] = None
    last: Optional[AppId] = None
    seen: Optional[list[AppId]] = None
    portal_new: Optional[bool] = None
    hide_unavailable_kinds: Optional[StrictBool] = None

    @model_validator(mode="after")
    def _only_last_is_nullable(self):
        # PATCH partiel : un champ absent garde sa valeur ; seul `last` peut être remis à null.
        for k in ("open", "seen", "portal_new", "hide_unavailable_kinds"):
            if k in self.model_fields_set and getattr(self, k) is None:
                raise ValueError(f"{k} ne peut pas être null")
        return self


def _apps_prefs_out(p: Optional[CmProfile]) -> dict:
    stored = (p.apps_prefs if p else None) or {}
    out = {k: stored.get(k, v) for k, v in APPS_PREFS_DEFAULT.items()}
    out["seen"] = list(out["seen"])
    return out


@router.get("/profile/apps")
async def get_apps_prefs(db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Préférences d'interface communes au site et à l'app : `open` = "last" | "portal" | id d'app (app ouverte au
    lancement), `last` = dernière app choisie (ou null), `seen` = apps déjà présentées par le portail, `portal_new` =
    portail quand une app arrive, `hide_unavailable_kinds` = types de publication indisponibles masqués dans la grille
    de Nouvelle publication."""
    return _apps_prefs_out(await db.get(CmProfile, user.id))


@router.patch("/profile/apps")
async def set_apps_prefs(body: AppsPrefsIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Champs envoyés seulement, fusionnés avec l'existant. Ne change pas `prefs_rev` (numéro de l'apparence)."""
    p = await db.get(CmProfile, user.id)
    if p is None:
        p = CmProfile(user_id=user.id, prefs_rev=0)
        db.add(p)
    prefs = _apps_prefs_out(p)
    for k in body.model_fields_set:
        value = getattr(body, k)
        prefs[k] = list(dict.fromkeys(value)) if k == "seen" else value
    p.apps_prefs = prefs
    await db.commit()
    return _apps_prefs_out(p)
