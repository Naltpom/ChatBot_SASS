"""Droits dans cm.chapote.fr : tiroir d'une personne, partage par groupes, comptes uniques, transferts.

Tiroir (docs/CM_FUSION_SPEC.md) : tout ce qui est à une personne (comptes, groupes, publications, Drive…) est dans
SON tiroir, `Tenant(org_id=None, owner_user_id=elle)`, où elle est administratrice de tout. Le tiroir d'une autre
personne O, vu par moi, est restreint aux groupes que O m'a partagés (partages acceptés) : mêmes règles que le
« membre limité à des groupes » d'avant (comptes visibles, rôle par compte et par groupe, rôle plafonné à
« Peut publier »). Dans l'API, `org_id` désigne un tiroir : null = le mien, -N = celui de la personne N ; un
`org_id` > 0 (équipe, anciens clients) est traduit en son propriétaire. Une équipe qui a encore des données cm
(avant la migration) garde l'ancien chemin décrit ci-dessous.

Rôles (dans une équipe ; l'espace perso est toujours « admin ») :
- admin  : connecte / retire les comptes et dossiers, gère groupes et membres. Un admin de
           l'équipe chapote.fr (Membership.role = admin) est toujours admin ici.
- editor : programme, modifie, annule, édite la bibliothèque (rôle par défaut d'un membre).
- viewer : voit planning, statistiques et bibliothèque, sans rien modifier.
Un editor / viewer peut être limité à des groupes de comptes : il ne voit que leurs comptes
(et les dossiers Drive rattachés à ces groupes).

Partage par groupe (cm_group_shares) : le rôle reçu sur un groupe ne vaut QUE pour les comptes de ce groupe.
Une personne limitée à des groupes n'est donc jamais administrateur de tout l'espace (son rôle d'espace
plafonne à « editor ») ; ce qu'un admin de groupe peut faire en plus passe par role_for_group :
- admin du groupe : publier, répondre, inviter sur ce groupe et régler les niveaux, y ajouter SES propres
  comptes (ceux qu'il a connectés), en retirer un compte ;
- administrateur de l'espace (qui seul crée les groupes) : en plus, renommer / supprimer le groupe ;
- propriétaire du compte (la personne à qui est le tiroir ; dans une équipe pas encore migrée, son administrateur ou
  la personne qui l'a connecté) : seul à pouvoir le déconnecter, en changer le propriétaire ou changer ses réglages
  (owns_account).

Un compte TikTok / YouTube / Instagram n'est connecté que dans UN espace Chapote. Pour le
déplacer : transfert par un admin de son espace (immédiat vers un de ses espaces, sinon
accepté par le destinataire), ou reprise par preuve (la personne vient de se connecter au
compte lui-même chez la plateforme : jeton signé, 15 min, usage unique).
"""
import json
import logging
import os
import uuid
from datetime import timedelta
from typing import Optional

from fastapi import HTTPException, status
from jose import JWTError, jwt
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.security import _encode
from src.core.time import utcnow
from src.models.cm import (
    T_FINAL,
    CmGroupAccount,
    CmGroup,
    CmGroupShare,
    CmMemberRole,
    CmPost,
    CmTarget,
    FacebookPage,
    InstagramAccount,
    ThreadsAccount,
)
from src.models.tiktok import TikTokAccount
from src.models.youtube import YouTubeAccount
from src.services.crypto import decrypt_secret, encrypt_secret
from src.services.rate_limit import SingleUseTokens

logger = logging.getLogger(__name__)

LEVEL = {"viewer": 0, "editor": 1, "admin": 2}
NEED_LABEL = {"edit": "modifier le planning", "admin": "gérer ces comptes"}
CLAIM_SCOPE = "cm_claim"
CLAIM_TTL = timedelta(minutes=15)
claim_store = SingleUseTokens("rl:cmclaim:", int(CLAIM_TTL.total_seconds()))

MODELS = {"tiktok": TikTokAccount, "youtube": YouTubeAccount, "instagram": InstagramAccount,
          "threads": ThreadsAccount, "facebook": FacebookPage}
EXT_KEY = {"tiktok": "open_id", "youtube": "channel_id", "instagram": "ig_user_id", "threads": "threads_user_id",
           "facebook": "page_id"}
LABEL = {"tiktok": "Ce compte TikTok", "youtube": "Cette chaîne YouTube", "instagram": "Ce compte Instagram",
         "threads": "Ce profil Threads", "facebook": "Cette Page Facebook"}


# --------------------------------------------------------------------------
# Rôle et périmètre
# --------------------------------------------------------------------------

async def enrich(db: AsyncSession, tenant, user, membership_role: Optional[str]):
    """Ajoute au tenant : user_id, cm_role, group_ids (None = tous), allowed (None = tous).
    Mon tiroir : administrateur de tout. Tiroir d'une autre personne : restreint à ses groupes partagés avec moi
    (`no_access` vrai s'il n'y en a aucun). Équipe (ancien chemin) : rôle et limites de la ligne CmMemberRole."""
    tenant.user_id = user.id
    tenant.cm_role, tenant.group_ids, tenant.allowed = "admin", None, None
    tenant.cm_explicit = False
    if not tenant.org_id:
        if tenant.owner_user_id != user.id:
            await _shared_drawer(db, tenant, user)
        return tenant
    if membership_role == "admin":
        return tenant
    email = (user.email or "").lower()
    row = (await db.execute(select(CmMemberRole).where(
        CmMemberRole.organization_id == tenant.org_id, CmMemberRole.email == email))).scalar_one_or_none()
    tenant.cm_role = row.role if row and row.role in LEVEL else "editor"
    tenant.cm_explicit = row is not None
    # Partages par groupe acceptés : rôle sur chaque groupe, et sur chaque compte (le plus haut des groupes qui le contiennent).
    share_rows = (await db.execute(select(CmGroupShare.group_id, CmGroupShare.role, CmGroupShare.keywords)
                                   .join(CmGroup, CmGroup.id == CmGroupShare.group_id)
                                   .where(CmGroup.organization_id == tenant.org_id, CmGroupShare.status == "accepted",
                                          CmGroupShare.email == email))).all()
    group_roles = {gid: role for gid, role, _ in share_rows}
    # Mots-clés : groupes partagés en Admin, ou en « Peut publier » avec la permission « mots-clés ».
    tenant.keyword_groups = {gid for gid, role, kw in share_rows if role == "admin" or (role == "editor" and kw)}
    if group_roles:
        tenant.group_roles = group_roles
    shared: dict = {}
    for gid, p, a in (await db.execute(select(CmGroupAccount.group_id, CmGroupAccount.platform, CmGroupAccount.account_id)
                                       .where(CmGroupAccount.group_id.in_(list(group_roles) or [-1])))).all():
        shared[(p, a)] = _top(shared.get((p, a)), group_roles[gid])
    restricted = row is not None and (row.group_ids is not None or row.account_keys is not None)
    if restricted:
        # Limité à des groupes / comptes : la limite s'applique toujours, quel que soit le rôle (un « admin » reçu
        # sur un groupe ne donne jamais les autres comptes de l'espace).
        ids = [int(g) for g in (row.group_ids or [])]
        valid = list((await db.execute(select(CmGroup.id).where(
            CmGroup.id.in_(ids or [-1]), CmGroup.organization_id == tenant.org_id))).scalars())
        tenant.group_ids = valid
        legacy_groups = [g for g in valid if g not in group_roles]
        legacy = {(p, a) for p, a in (await db.execute(select(CmGroupAccount.platform, CmGroupAccount.account_id)
                                                       .where(CmGroupAccount.group_id.in_(legacy_groups or [-1])))).all()}
        for key in row.account_keys or []:
            p, _, a = str(key).partition(":")
            if p in MODELS and a.isdigit():
                legacy.add((p, int(a)))
        allowed = legacy | {(p, a) for p, a in (await db.execute(select(CmGroupAccount.platform, CmGroupAccount.account_id)
                                                                 .where(CmGroupAccount.group_id.in_(valid or [-1])))).all()}
        tenant.allowed = allowed
        # Accès d'avant le partage par groupe (groupes ou comptes donnés un par un) : rôle de la ligne, plafonné.
        legacy_role = _cap(tenant.cm_role)
        roles = {k: legacy_role for k in legacy}
        for k in allowed & set(shared):
            roles[k] = _top(roles.get(k), shared[k])
        tenant.account_roles = roles
        tenant.keyword_accounts = {(p, a) for p, a in (await db.execute(select(CmGroupAccount.platform, CmGroupAccount.account_id)
                                   .where(CmGroupAccount.group_id.in_(list(tenant.keyword_groups & set(valid)) or [-1])))).all()}
        levels = [group_roles[g] for g in valid if g in group_roles] + ([legacy_role] if legacy or legacy_groups else [])
        tenant.cm_role = _cap(max(levels, key=lambda r: LEVEL.get(r, 0)) if levels else "viewer")
        tenant.legacy_role = legacy_role
    elif shared and tenant.cm_role != "admin":
        # Voit déjà tous les comptes avec son rôle d'équipe : un groupe partagé ne peut que l'élever sur ses comptes.
        tenant.account_roles = {k: _top(tenant.cm_role, r) for k, r in shared.items()}
    return tenant


def _my_shares(user):
    """Condition « partage accepté qui me vise » : par mon identifiant, ou par mon adresse tant que le partage n'est
    rattaché à personne (jamais un partage accepté par quelqu'un d'autre)."""
    from sqlalchemy import and_, or_
    email = (user.email or "").lower()
    return and_(CmGroupShare.status == "accepted",
                or_(CmGroupShare.user_id == user.id, and_(CmGroupShare.user_id.is_(None), CmGroupShare.email == email)))


async def _shared_drawer(db: AsyncSession, tenant, user) -> None:
    """Tiroir de la personne `tenant.owner_user_id` vu par `user` : seulement les comptes des groupes qu'elle lui a
    partagés (acceptés), avec le rôle de chaque groupe ; jamais administrateur de tout le tiroir (rôle plafonné à
    « Peut publier », comme un membre limité à des groupes). Aucun partage : `no_access`."""
    rows = (await db.execute(select(CmGroupShare.group_id, CmGroupShare.role, CmGroupShare.keywords)
                             .join(CmGroup, CmGroup.id == CmGroupShare.group_id)
                             .where(CmGroup.owner_user_id == tenant.owner_user_id, CmGroup.organization_id.is_(None),
                                    _my_shares(user)))).all()
    group_roles: dict = {}
    for gid, role, _ in rows:
        group_roles[gid] = _top(group_roles.get(gid), role if role in LEVEL else "viewer")
    tenant.cm_explicit = True
    tenant.group_roles = group_roles
    tenant.keyword_groups = {gid for gid, role, kw in rows if role == "admin" or (role == "editor" and kw)}
    tenant.group_ids = sorted(group_roles)
    tenant.legacy_role = "viewer"
    roles: dict = {}
    keyword_accounts: set = set()
    for gid, p, a in (await db.execute(select(CmGroupAccount.group_id, CmGroupAccount.platform, CmGroupAccount.account_id)
                                       .where(CmGroupAccount.group_id.in_(list(group_roles) or [-1])))).all():
        roles[(p, a)] = _top(roles.get((p, a)), group_roles[gid])
        if gid in tenant.keyword_groups:
            keyword_accounts.add((p, a))
    tenant.allowed = set(roles)
    tenant.account_roles = roles
    tenant.keyword_accounts = keyword_accounts
    tenant.no_access = not group_roles
    top = max(group_roles.values(), key=lambda r: LEVEL.get(r, 0)) if group_roles else "viewer"
    tenant.cm_role = _cap(top)


def _top(a: Optional[str], b: str) -> str:
    """Le plus haut des deux rôles."""
    return b if LEVEL.get(b, 0) > LEVEL.get(a, -1) else a


def _cap(role: str) -> str:
    """Rôle d'espace d'une personne limitée à des groupes : jamais administrateur de tout l'espace."""
    return "editor" if role == "admin" else role


def require(tenant, need: str, *, explicit_only: bool = False) -> None:
    """need : « edit » (editor ou admin) ou « admin ». `explicit_only` (modules TikTok / YouTube de
    l'Espace client) : seulement pour un membre à qui un rôle cm a été donné explicitement."""
    if explicit_only and not getattr(tenant, "cm_explicit", False):
        return
    role = getattr(tenant, "cm_role", "admin")
    if LEVEL.get(role, 0) < (2 if need == "admin" else 1):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            f"Votre niveau ({ROLE_LABEL.get(role, role)}) ne permet pas de {NEED_LABEL[need]}. "
                            "Demandez au propriétaire des comptes.")


# Mêmes niveaux que Partage (services/cm_share.ROLE_LABEL) : jamais « équipe », « éditeur » dans l'interface.
ROLE_LABEL = {"admin": "Admin", "editor": "Peut publier", "viewer": "Lecture seule"}


def role_for(tenant, platform: str, account_id: int) -> str:
    """Rôle effectif sur un compte : celui du partage de groupe s'il y en a un, sinon le rôle dans l'équipe."""
    roles = getattr(tenant, "account_roles", None)
    if roles and (platform, account_id) in roles:
        return roles[(platform, account_id)]
    return getattr(tenant, "cm_role", "admin")


def require_account(tenant, platform: str, account_id: int, need: str = "edit") -> None:
    """Comme require(), pour un compte précis (rôle par groupe : « Lecture seule » ici, « Peut publier » là)."""
    role = role_for(tenant, platform, account_id)
    if LEVEL.get(role, 0) < (2 if need == "admin" else 1):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            f"Votre niveau sur ce compte ({ROLE_LABEL.get(role, role)}) ne permet pas de {NEED_LABEL[need]}.")


def require_publish(tenant, platform: str, account_id: int) -> None:
    """Modules TikTok / YouTube de l'Espace client : publier sur ce compte (ou toucher à une de ses publications). Il
    faut « Peut publier » ou Admin sur le compte lui-même (rôle par groupe partagé : « Lecture seule » sur ce groupe,
    « Peut publier » sur un autre ne suffit pas). Un membre d'équipe à qui aucun rôle cm n'a été donné garde l'ancien
    droit de l'Espace client (`explicit_only`)."""
    require(tenant, "edit", explicit_only=True)
    if getattr(tenant, "cm_explicit", False):
        require_account(tenant, platform, account_id, "edit")


def can_edit_account(tenant, platform: str, account_id: int) -> bool:
    """Visible et modifiable (rôle « Peut publier » ou admin sur ce compte)."""
    return account_allowed(tenant, platform, account_id) and LEVEL.get(role_for(tenant, platform, account_id), 0) >= 1


def owns_account(tenant, platform: str, acc, user) -> bool:
    """Propriétaire du compte : seul lui le déconnecte, en change le propriétaire ou change ses réglages.
    Dans un tiroir, c'est la personne à qui est le tiroir, et elle seule : un compte connecté dans le groupe d'une
    autre personne est à cette personne (docs/CM_FUSION_SPEC.md, « Connexion d'un compte »), même pour l'admin du
    groupe qui l'y a connecté. Dans une équipe pas encore migrée : son administrateur, ou la personne qui a connecté
    le compte (tant qu'elle peut le modifier)."""
    if getattr(tenant, "multi", False):
        # Vue combinée (?scope=) : on juge dans l'espace du compte.
        sub = next((t for t in tenant.tenants if _same_tenant(acc, t)), None)
        return sub is not None and owns_account(sub, platform, acc, user)
    if not getattr(tenant, "org_id", None) and getattr(tenant, "owner_user_id", None) is not None:
        return tenant.owner_user_id == user.id
    if getattr(tenant, "cm_role", "admin") == "admin" or getattr(tenant, "role", None) == "admin":
        return True
    return getattr(acc, "connected_by_user_id", None) == user.id and can_edit_account(tenant, platform, acc.id)


def set_connector(tenant, platform: str, acc, user, *, is_new: bool) -> None:
    """Après une connexion OAuth réussie : `connected_by_user_id` (= propriétaire, voir owns_account) ne passe à
    la personne qui vient de connecter que pour un compte NOUVEAU, sans propriétaire, ou si elle en est déjà
    propriétaire (ou administratrice). Reconnecter un compte existant (jeton expiré, permission ajoutée) ne donne
    donc jamais la propriété : sinon un membre d'un groupe partagé pourrait reconnecter le compte puis le déplacer
    hors de l'équipe de son propriétaire. À appeler AVANT toute autre écriture sur `acc`."""
    if is_new or getattr(acc, "connected_by_user_id", None) is None or owns_account(tenant, platform, acc, user):
        acc.connected_by_user_id = user.id


OWNER_ONLY = "Seul le propriétaire de ce compte (la personne qui l'a connecté) peut faire cela."


def require_owner(tenant, platform: str, acc, user) -> None:
    if not owns_account(tenant, platform, acc, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, OWNER_ONLY)


def can_keywords(tenant, platform: str, account_id: int) -> bool:
    """Modifier les réponses automatiques par mot-clé de ce compte. Accès à tout l'espace : son rôle (« Peut publier »
    ou admin). Accès limité à des groupes : le compte est dans un groupe partagé en Admin, ou en « Peut publier »
    avec la permission « mots-clés » (CmGroupShare.keywords)."""
    if getattr(tenant, "allowed", None) is None:
        return LEVEL.get(role_for(tenant, platform, account_id), 0) >= 1
    return (platform, account_id) in getattr(tenant, "keyword_accounts", set())


def can_keywords_group(tenant, group_id: int) -> bool:
    """Viser ce groupe dans un mot-clé (il suit ses comptes, y compris ceux ajoutés plus tard)."""
    if getattr(tenant, "group_ids", None) is None:
        return LEVEL.get(getattr(tenant, "cm_role", "admin"), 0) >= 1
    return group_id in getattr(tenant, "keyword_groups", set())


def account_allowed(tenant, platform: str, account_id: int) -> bool:
    allowed = getattr(tenant, "allowed", None)
    return allowed is None or (platform, account_id) in allowed


def group_allowed(tenant, group_id: Optional[int]) -> bool:
    ids = getattr(tenant, "group_ids", None)
    return ids is None or (group_id is not None and group_id in ids)


# --------------------------------------------------------------------------
# Un compte = un seul espace
# --------------------------------------------------------------------------

def _same_tenant(row, tenant) -> bool:
    if tenant.org_id:
        return row.organization_id == tenant.org_id
    return row.owner_user_id == tenant.owner_user_id


def space_of(row, user_id: Optional[int]) -> Optional[int]:
    """Identifiant de tiroir d'une ligne (compte, groupe, publication…) pour la personne `user_id` : null si elle est
    à elle, -N si elle est à la personne N ; une ligne d'équipe pas encore migrée garde l'identifiant de l'équipe."""
    org = getattr(row, "organization_id", None)
    if org:
        return org
    owner = getattr(row, "owner_user_id", None)
    return None if owner is None or owner == user_id else -owner


def _cm_team_models():
    """Tables PROPRES à cm (les mêmes que la migration, services/cm_fusion.CM_ONLY_MODELS) : une équipe qui a encore
    une ligne dans l'une d'elles garde l'ancien chemin (Membership) jusqu'à la migration. Les comptes et publications
    TikTok / YouTube n'en font pas partie : une équipe qui n'a qu'eux peut être une équipe de l'Espace client
    chapote.fr, hors de cm (son `org_id` désigne le tiroir de son propriétaire, et /spaces ne la montre pas)."""
    from src.services.cm_fusion import CM_ONLY_MODELS
    return CM_ONLY_MODELS


def team_has_cm_data_clause(org_col):
    """Condition SQL « l'équipe `org_col` garde l'ancien chemin » (voir team_has_cm_data), pour une requête."""
    from sqlalchemy import and_, exists, or_
    from src.models.cm import CmMigratedTeam
    conds = [exists().where(m.organization_id == org_col) for m in _cm_team_models()]
    return and_(or_(*conds), ~exists().where(CmMigratedTeam.organization_id == org_col))


async def team_has_cm_data(db: AsyncSession, org_id: int) -> bool:
    """Vrai si l'équipe garde l'ancien chemin (Membership) : elle a encore des données propres à cm (comptes
    Instagram, Threads ou Facebook, déconnectés compris, groupes, publications cm, Drive, rôles cm…) et n'a pas été
    migrée. Une équipe migrée (CmMigratedTeam) désigne toujours le tiroir de son propriétaire, même si une ligne y
    réapparaît (connexion depuis chapote.fr, écriture concurrente) : sinon cette seule ligne ferait repasser toute
    l'équipe sur l'ancien chemin."""
    from sqlalchemy import literal
    return bool((await db.execute(select(team_has_cm_data_clause(literal(org_id))))).scalar())


async def migrated_owner(db: AsyncSession, org_id: int) -> Optional[int]:
    """Personne qui a reçu les données d'une équipe migrée (services/cm_fusion), sinon None. C'est celle notée au
    moment de la migration : un changement de propriétaire fait ensuite sur chapote.fr (transfer-owner) ne déplace
    pas les comptes, donc ne change pas le tiroir que désigne l'`org_id` de l'équipe."""
    from src.models.cm import CmMigratedTeam
    from src.models.user import Organization
    return (await db.execute(select(func.coalesce(CmMigratedTeam.owner_user_id, Organization.owner_user_id))
                             .select_from(CmMigratedTeam)
                             .join(Organization, Organization.id == CmMigratedTeam.organization_id, isouter=True)
                             .where(CmMigratedTeam.organization_id == org_id))).scalar()


async def team_owner(db: AsyncSession, org_id: int) -> Optional[int]:
    """Propriétaire d'une équipe (None si elle n'existe pas) : un `org_id` > 0 sans données cm désigne son tiroir."""
    from src.models.user import Organization
    org = await db.get(Organization, org_id)
    return org.owner_user_id if org is not None else None


async def home_org(db: AsyncSession, user, org_id: Optional[int], group_id: Optional[int] = None) -> Optional[int]:
    """Où ranger un compte connecté depuis cm (identifiant de tiroir à passer à `_tenant`) : toujours dans mon
    tiroir ; si la connexion vise un groupe, dans le tiroir du propriétaire de ce groupe (le compte entre dans son
    groupe : c'est lui qui en est propriétaire, et son Drive qui reçoit les vidéos). Pendant la transition, une
    équipe qui a encore des données cm, désignée par son `org_id` ou par le groupe visé, garde l'ancien chemin."""
    if group_id is not None:
        g = await db.get(CmGroup, group_id)
        if g is None:
            return None                        # connect_group répondra « Groupe introuvable »
        return space_of(g, user.id)
    if org_id is not None and org_id > 0 and await team_has_cm_data(db, org_id):
        return org_id
    return None


async def taken_elsewhere(db: AsyncSession, platform: str, ext_id: Optional[str], tenant, *, username: Optional[str] = None):
    """Compte actif identique dans UN AUTRE espace (ou None)."""
    model = MODELS[platform]
    if platform == "instagram" and username and not ext_id:
        cond = func.lower(model.username) == username.lower()
    elif ext_id:
        cond = getattr(model, EXT_KEY[platform]) == ext_id
    else:
        return None
    rows = (await db.execute(select(model).where(cond, model.revoked_at.is_(None)))).scalars().all()
    return next((r for r in rows if not _same_tenant(r, tenant)), None)


async def _space_label(db: AsyncSession, row, user) -> Optional[str]:
    """Où est déjà le compte, SEULEMENT si l'utilisateur le voit (ses comptes, ceux d'une personne qui lui a partagé un
    groupe qui le contient, ou ceux d'une équipe dont il est membre) ; sans le mot « espace »."""
    from src.models.user import Membership, Organization, User
    if row.owner_user_id is not None:
        if row.owner_user_id == user.id:
            return "vos comptes"
        platform = next((p for p, m in MODELS.items() if isinstance(row, m)), None)
        seen = platform is not None and (await db.execute(
            select(CmGroupShare.id).join(CmGroup, CmGroup.id == CmGroupShare.group_id)
            .join(CmGroupAccount, CmGroupAccount.group_id == CmGroup.id)
            .where(CmGroup.owner_user_id == row.owner_user_id, CmGroupAccount.platform == platform,
                   CmGroupAccount.account_id == row.id, _my_shares(user)).limit(1))).first() is not None
        if not seen:
            return None
        owner = await db.get(User, row.owner_user_id)
        name = ((owner.name or "").strip() or owner.email) if owner else None
        return f"les comptes de {name}" if name else None
    m = (await db.execute(select(Organization.name).join(Membership, Membership.organization_id == Organization.id)
                          .where(Membership.user_id == user.id, Organization.id == row.organization_id))).scalar_one_or_none()
    return f"les comptes de « {m} »" if m else None


def make_claim_token(user_id: int, platform: str, account_id: int, tokens: dict) -> str:
    return _encode({"sub": str(user_id), "scope": CLAIM_SCOPE, "p": platform, "a": account_id,
                    "t": encrypt_secret(json.dumps(tokens)), "jti": uuid.uuid4().hex}, CLAIM_TTL)


async def read_claim_token(token: str, user_id: int) -> tuple[str, int, dict]:
    try:
        c = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        c = {}
    if c.get("scope") != CLAIM_SCOPE or c.get("sub") != str(user_id) or not c.get("jti"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Lien de reprise invalide ou expiré : reconnectez le compte.")
    if not await claim_store.claim(c["jti"]):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Lien de reprise déjà utilisé : reconnectez le compte.")
    try:
        tokens = json.loads(decrypt_secret(c["t"]) or "{}")
    except ValueError:
        tokens = {}
    return c["p"], int(c["a"]), tokens


async def refuse_taken(db: AsyncSession, platform: str, row, user, claim_tokens: Optional[dict] = None):
    """409 « déjà connecté ». Avec `claim_tokens` (l'utilisateur vient de prouver qu'il contrôle
    le compte chez la plateforme) : jeton de reprise joint."""
    where = await _space_label(db, row, user)
    msg = (f"{LABEL[platform]} est déjà connecté dans {where} : retrouvez-le sur la page Comptes."
           if where else
           f"{LABEL[platform]} est déjà connecté à Chapote par une autre personne. Rapprochez-vous de la personne en "
           "charge (ou de l'administrateur de votre équipe) pour qu'elle vous le transfère.")
    detail = {"code": "account_taken", "message": msg, "own_space": bool(where)}
    if claim_tokens is not None and not where:
        detail["claim_token"] = make_claim_token(user.id, platform, row.id, claim_tokens)
    raise HTTPException(status.HTTP_409_CONFLICT, detail)


# --------------------------------------------------------------------------
# Déplacer un compte (transfert, reprise)
# --------------------------------------------------------------------------

def _link_or_copy(src: str) -> Optional[str]:
    if not src or not os.path.exists(src):
        return None
    dest = os.path.join(os.path.dirname(src), f"{uuid.uuid4().hex}{os.path.splitext(src)[1] or '.mp4'}")
    try:
        os.link(src, dest)            # même fichier, suppressions indépendantes
    except OSError:
        import shutil
        shutil.copyfile(src, dest)
    return dest


async def move_account(db: AsyncSession, platform: str, acc, dest, by_user_id: int) -> dict:
    """Déplace le compte vers `dest` avec son planning À VENIR. L'historique (publications
    terminées) reste dans l'ancien espace ; chiffres et vidéos suivent le compte."""
    old_org, old_owner = acc.organization_id, acc.owner_user_id
    acc.organization_id = dest.org_id
    acc.owner_user_id = None if dest.org_id else dest.owner_user_id
    if hasattr(acc, "connected_by_user_id"):
        acc.connected_by_user_id = by_user_id
    # Groupes de l'ancien espace : le compte en sort.
    await db.execute(delete(CmGroupAccount).where(CmGroupAccount.platform == platform, CmGroupAccount.account_id == acc.id))

    moved = 0
    pending = (await db.execute(select(CmTarget).where(
        CmTarget.platform == platform, CmTarget.account_id == acc.id, CmTarget.status.not_in(T_FINAL)))).scalars().all()
    by_post: dict[int, list[CmTarget]] = {}
    for t in pending:
        by_post.setdefault(t.post_id, []).append(t)
    for post_id, targets in by_post.items():
        post = await db.get(CmPost, post_id)
        if post is None:
            continue
        others = (await db.execute(select(func.count()).select_from(CmTarget).where(
            CmTarget.post_id == post.id, CmTarget.id.not_in([t.id for t in targets])))).scalar() or 0
        if not others:
            post.organization_id = dest.org_id
            post.owner_user_id = None if dest.org_id else dest.owner_user_id
        else:
            clone = CmPost(organization_id=dest.org_id, owner_user_id=None if dest.org_id else dest.owner_user_id,
                           user_id=by_user_id, title=post.title, caption=post.caption, file_name=post.file_name,
                           mime_type=post.mime_type, video_size=post.video_size, received_bytes=post.received_bytes,
                           duration_sec=post.duration_sec, media_path=_link_or_copy(post.media_path),
                           asset_id=post.asset_id, status=post.status)
            db.add(clone)
            await db.flush()
            for t in targets:
                t.post_id = clone.id
        moved += len(targets)
    await db.commit()
    logger.info("cm : compte %s %s déplacé (org %s / perso %s -> org %s / perso %s), %s publications à venir",
                platform, acc.id, old_org, old_owner, dest.org_id, dest.owner_user_id, moved)
    return {"moved_targets": moved}



# --------------------------------------------------------------------------
# Périmètre combiné (paramètre `scope`) : plusieurs espaces, groupes et comptes à la fois, en lecture
# --------------------------------------------------------------------------

from contextvars import ContextVar  # noqa: E402

# Périmètre demandé par la requête en cours (`?scope=` des routes cm, posé par routers/cm._capture_account_scope).
SCOPE: ContextVar = ContextVar("cm_scope", default=None)


class MultiTenant:
    """Se comporte comme un Tenant pour les lectures : `where()` couvre tous les espaces du périmètre, `allowed`
    liste exactement les comptes visibles. Jamais d'écriture : `cm_role` = viewer (les écritures passent par
    l'espace du compte, avec son org_id)."""

    def __init__(self, user_id: int, tenants: list, allowed: set):
        self.tenants = tenants
        self.org_id = None
        self.owner_user_id = user_id
        self.user_id = user_id
        self.role = None
        self.cm_role = "viewer"
        self.cm_explicit = True
        self.group_ids = None
        self.allowed = allowed
        self.multi = True

    @property
    def space_id(self) -> Optional[int]:
        return None

    @property
    def key(self) -> str:
        return "multi:" + ",".join(sorted(t.key for t in self.tenants))

    def where(self, model):
        from sqlalchemy import false, or_
        conds = [t.where(model) for t in self.tenants]
        return or_(*conds) if conds else false()


async def _all_tenants(db: AsyncSession, user) -> list:
    """Tous les tiroirs que je vois : le mien, puis celui de chaque personne qui m'a partagé un groupe (accepté), puis
    (transition) chaque équipe dont je suis membre et qui a encore des données cm."""
    from src.models.user import Membership
    from src.routers.tiktok import Tenant, _team_tenant
    out = [await enrich(db, Tenant(None, user.id, None), user, None)]
    owners = (await db.execute(select(CmGroup.owner_user_id).join(CmGroupShare, CmGroupShare.group_id == CmGroup.id)
                               .where(CmGroup.organization_id.is_(None), CmGroup.owner_user_id != user.id, _my_shares(user))
                               .distinct().order_by(CmGroup.owner_user_id))).scalars().all()
    for owner in owners:
        t = await enrich(db, Tenant(None, owner, None), user, None)
        if not getattr(t, "no_access", False):
            out.append(t)
    for oid in (await db.execute(select(Membership.organization_id).where(Membership.user_id == user.id)
                                 .order_by(Membership.organization_id))).scalars():
        if await team_has_cm_data(db, oid):
            out.append(await _team_tenant(db, user, oid))
    return out


async def _visible(db: AsyncSession, tenant) -> set:
    rows = set()
    for platform, model in MODELS.items():
        for rid in (await db.execute(select(model.id).where(tenant.where(model), model.revoked_at.is_(None)))).scalars():
            if account_allowed(tenant, platform, rid):
                rows.add((platform, rid))
    return rows


async def resolve_scope(db: AsyncSession, user, scope: str) -> MultiTenant:
    """`scope` : « all » (ou vide) | liste de jetons séparés par des virgules, chacun vérifié (404 s'il n'est pas
    visible) : « perso » (mon tiroir), « user:N » ou « -N » (tiroir de la personne N), « org:N » (équipe : traduite en
    son propriétaire si elle n'a plus de données cm), suivis ou non de « /group:G » ; « group:G » (tiroir du groupe) ;
    « acc:tiktok:7 » (le compte, où qu'il soit visible)."""
    tenants = await _all_tenants(db, user)
    by_key = {t.space_id: t for t in tenants}
    visible = {t.key: await _visible(db, t) for t in tenants}
    picked, allowed = {}, set()
    tokens = [x.strip() for x in (scope or "").split(",") if x.strip()]
    if not tokens or tokens == ["all"]:
        for t in tenants:
            picked[t.key] = t
            allowed |= visible[t.key]
        return MultiTenant(user.id, list(picked.values()), allowed)
    unset = object()
    for tok in tokens:
        space, group_id, acc = unset, None, None
        try:
            for part in tok.split("/"):
                kind, _, val = part.partition(":")
                if kind == "perso" and not val:
                    space = None
                elif kind == "org":
                    space = await _space_of_org(db, user, int(val))
                elif kind == "user":
                    n = int(val)
                    space = None if n == user.id else -n
                elif kind.startswith("-") and not val:
                    n = -int(kind)
                    if n <= 0:
                        raise ValueError
                    space = None if n == user.id else -n
                elif kind == "group":
                    group_id = int(val)
                elif kind == "acc":
                    p, _, a = val.partition(":")
                    if p not in MODELS:
                        raise ValueError
                    acc = (p, int(a))
                else:
                    raise ValueError
        except ValueError:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Périmètre invalide : « {tok} ».")
        if group_id is not None and space is unset:
            g = await db.get(CmGroup, group_id)
            space = space_of(g, user.id) if g is not None else unset
        if space is not unset:
            t = by_key.get(space)
        elif acc is not None and group_id is None:
            t = next((t for t in tenants if acc in visible[t.key]), None)
        else:
            t = None                                # groupe inconnu
        if t is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Périmètre introuvable : « {tok} ».")
        items = visible[t.key]
        if group_id is not None:
            g = await db.get(CmGroup, group_id)
            if g is None or not _same_tenant(g, t):
                raise HTTPException(status.HTTP_404_NOT_FOUND, f"Groupe introuvable : « {tok} ».")
            items = items & await _group_accounts(db, group_id)
            if not items and not group_allowed(t, group_id):
                raise HTTPException(status.HTTP_404_NOT_FOUND, f"Groupe introuvable : « {tok} ».")
        if acc is not None:
            if acc not in items:
                raise HTTPException(status.HTTP_404_NOT_FOUND, f"Compte introuvable : « {tok} ».")
            items = {acc}
        picked[t.key] = t
        allowed |= items
    return MultiTenant(user.id, list(picked.values()), allowed)


async def _space_of_org(db: AsyncSession, user, org_id: int):
    """Jeton « org:N » (ou équipe gardée sur une ligne) : l'équipe elle-même tant qu'elle a des données cm, sinon le
    tiroir de son propriétaire (pour une équipe migrée, celui qui a reçu ses données)."""
    if org_id <= 0:
        return None if -org_id == user.id else org_id
    if await team_has_cm_data(db, org_id):
        return org_id
    owner = await migrated_owner(db, org_id) or await team_owner(db, org_id)
    if owner is None:
        return org_id                       # inconnue : introuvable plus loin
    return None if owner == user.id else -owner


async def _group_accounts(db: AsyncSession, group_id: int) -> set:
    return {(p, a) for p, a in (await db.execute(select(CmGroupAccount.platform, CmGroupAccount.account_id)
                                                 .where(CmGroupAccount.group_id == group_id))).all()}


async def recompute_member(db: AsyncSession, org_id: Optional[int], email: str, removed: tuple = ()) -> None:
    """Groupe d'une équipe qui a encore des données cm (ancien chemin, jusqu'à la migration) : après l'acceptation (ou
    le retrait) d'un partage, membre de l'équipe (en arrière-plan), limité aux groupes partagés acceptés. Groupe du
    tiroir d'une personne : rien (le partage accepté suffit, enrich le lit). Le rôle de chaque groupe s'applique à ses seuls comptes (enrich) : la ligne
    CmMemberRole ne garde que la liste des groupes, son rôle ne sert qu'aux accès donnés avant le partage par groupe."""
    from src.models.user import Membership, User
    if not org_id:
        return                                   # groupe du tiroir d'une personne : ni équipe ni Membership
    email = email.lower()
    groups = (await db.execute(select(CmGroupShare.group_id).join(CmGroup, CmGroup.id == CmGroupShare.group_id)
                               .where(CmGroup.organization_id == org_id, CmGroupShare.email == email,
                                      CmGroupShare.status == "accepted"))).scalars().all()
    member = (await db.execute(select(Membership).join(User, User.id == Membership.user_id).where(
        Membership.organization_id == org_id, func.lower(User.email) == email))).scalar_one_or_none()
    if member is not None and member.role == "admin":
        return                                   # administrateur de l'équipe : il voit déjà tout
    row = (await db.execute(select(CmMemberRole).where(CmMemberRole.organization_id == org_id,
                                                       CmMemberRole.email == email))).scalar_one_or_none()
    managed = set((await db.execute(select(CmGroupShare.group_id).where(CmGroupShare.email == email))).scalars()) | set(removed)
    if not groups:
        if row is not None and row.group_ids is not None:
            row.group_ids = sorted({int(x) for x in row.group_ids} - managed)
        return
    if member is not None and (row is None or (row.group_ids is None and row.account_keys is None)):
        return                                   # voit déjà tous les comptes : le rôle du groupe s'ajoute compte par compte
    user = (await db.execute(select(User).where(func.lower(User.email) == email))).scalar_one_or_none()
    if member is None and user is not None:
        db.add(Membership(user_id=user.id, organization_id=org_id, role="member", permissions={}))
    if row is None:
        row = CmMemberRole(organization_id=org_id, email=email, role="viewer")
        db.add(row)
    # Groupes d'avant (partage par l'ancienne route) gardés ; ceux gérés par partage de groupe : seulement acceptés.
    legacy = {int(x) for x in (row.group_ids or [])} - managed
    row.group_ids = sorted(legacy | set(groups))
    row.account_keys = list(row.account_keys or [])


async def connect_group(db: AsyncSession, tenant, group_id: Optional[int], *, explicit_only: bool = False) -> Optional[int]:
    """Qui peut connecter un compte dans cet espace : son administrateur ; ou l'admin d'un groupe partagé, si le compte
    va tout droit dans ce groupe (« ajouter ses propres comptes au groupe »). Rend le groupe visé (ou None)."""
    if group_id is None or getattr(tenant, "cm_role", "admin") == "admin":
        require(tenant, "admin", explicit_only=explicit_only)
        if group_id is None:
            return None
    g = await db.get(CmGroup, group_id)
    if g is None or not _same_tenant(g, tenant) or not group_allowed(tenant, g.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Groupe introuvable")
    if role_for_group(tenant, g.id) != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul un admin du groupe peut y ajouter un compte.")
    return g.id


def check_group_connect(tenant, group_id: Optional[int], platform: str, acc) -> None:
    """Connexion visant un groupe, compte déjà présent dans l'espace : un admin de groupe ne reprend pas un compte qu'il
    ne voit pas (il est à quelqu'un d'autre). À appeler avant de toucher au compte."""
    if group_id is not None and acc is not None and getattr(tenant, "cm_role", "admin") != "admin" \
            and not account_allowed(tenant, platform, acc.id):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"{LABEL[platform]} est déjà connecté par le propriétaire : demandez-lui de l'ajouter au groupe.")


async def attach_to_group(db: AsyncSession, group_id: Optional[int], platform: str, acc) -> None:
    """Compte qui vient d'être connecté pour un groupe : il y entre (une fois). La photo du groupe n'est jamais une
    copie de celle du compte (les interfaces montrent la photo actuelle du premier compte, voir groupPhotos)."""
    if group_id is None:
        return
    if acc.id is None:
        await db.flush()
    exists = (await db.execute(select(CmGroupAccount.id).where(
        CmGroupAccount.group_id == group_id, CmGroupAccount.platform == platform,
        CmGroupAccount.account_id == acc.id))).scalar_one_or_none()
    if exists is None:
        db.add(CmGroupAccount(group_id=group_id, platform=platform, account_id=acc.id))


async def _tenant_for_group(db: AsyncSession, user, g):
    from src.routers.tiktok import _tenant_of
    return await _tenant_of(db, user, g)


def role_for_group(tenant, group_id: int) -> str:
    """Rôle sur un groupe : celui du partage de ce groupe ; sans limite (voit tous les comptes), le plus haut de ce
    partage et du rôle d'équipe ; limité, un groupe d'avant le partage par groupe garde le rôle de la ligne."""
    shared = getattr(tenant, "group_roles", {}).get(group_id)
    base = getattr(tenant, "cm_role", "viewer")
    if getattr(tenant, "allowed", None) is None:
        return _top(base, shared) if shared else base
    return shared or getattr(tenant, "legacy_role", base)
