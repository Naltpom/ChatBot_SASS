"""Droits dans cm.chapote.fr : tiroir d'une personne, partage par groupes, comptes uniques, transferts.

Tiroir (docs/CM_FUSION_SPEC.md) : tout ce qui est à une personne (comptes, groupes, publications, Drive…) est dans
SON tiroir, `Tenant(org_id=None, owner_user_id=elle)`, où elle est administratrice de tout. Le tiroir d'une autre
personne O, vu par moi, est restreint aux groupes que O m'a partagés (partages acceptés) : mêmes règles que le
« membre limité à des groupes » d'avant (comptes visibles, rôle par compte et par groupe, rôle plafonné à
« Peut publier »). Dans l'API, `org_id` désigne un tiroir : null = le mien, -N = celui de la personne N ; un
`org_id` > 0 (équipe : anciens clients, cm.json des routines) est traduit pour toujours en son propriétaire
(org_drawer_owner). Les équipes ne servent plus qu'à l'Espace client chapote.fr (modules TikTok / YouTube,
`teams=True` dans services/cm_tenant.tenant) : un administrateur de l'équipe y est admin, un autre membre « Peut publier ».

Rôles (mon tiroir : toujours « admin ») :
- admin  : connecte / retire les comptes et dossiers, gère groupes et partages.
- editor : programme, modifie, annule, édite la bibliothèque.
- viewer : voit planning, statistiques et bibliothèque, sans rien modifier.

Partage par groupe (cm_group_shares) : le rôle reçu sur un groupe ne vaut QUE pour les comptes de ce groupe.
Une personne limitée à des groupes n'est donc jamais administrateur de tout l'espace (son rôle d'espace
plafonne à « editor ») ; ce qu'un admin de groupe peut faire en plus passe par role_for_group :
- admin du groupe : publier, répondre, inviter sur ce groupe et régler les niveaux, y ajouter SES propres
  comptes (ceux qu'il a connectés), en retirer un compte ;
- administrateur de l'espace (qui seul crée les groupes) : en plus, renommer / supprimer le groupe ;
- propriétaire du compte (la personne à qui est le tiroir) : seul à pouvoir le déconnecter, en changer le
  propriétaire ou changer ses réglages (owns_account).

Un compte TikTok / YouTube / Instagram n'est connecté que dans UN tiroir Chapote. Pour le
déplacer : transfert par son propriétaire vers une autre personne, qui l'accepte (plus de
transfert direct entre « mes espaces » depuis le ménage du 01/12/2026), ou reprise par preuve
(la personne vient de se connecter au compte lui-même chez la plateforme : jeton signé, 15 min,
usage unique).
"""
import json
import logging
import os
import uuid
from datetime import timedelta
from typing import Optional

from fastapi import HTTPException, status
from jose import JWTError, jwt
from sqlalchemy import Text, cast, delete, func, null, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.security import _encode
from src.core.time import utcnow
from src.models.cm import (
    T_FINAL,
    CmComment,
    CmGroupAccount,
    CmGroup,
    CmGroupShare,
    CmPost,
    CmTarget,
)
from src.models.cm_media import CmMediaObject
from src.models.user import User
from src.services import cm_media_store as store
from src.services import platforms
from src.services.crypto import decrypt_secret, encrypt_secret
from src.services.rate_limit import SingleUseTokens

logger = logging.getLogger(__name__)

LEVEL = {"viewer": 0, "editor": 1, "admin": 2}
NEED_LABEL = {"edit": "modifier le planning", "admin": "gérer ces comptes"}
CLAIM_SCOPE = "cm_claim"
CLAIM_TTL = timedelta(minutes=15)
claim_store = SingleUseTokens("rl:cmclaim:", int(CLAIM_TTL.total_seconds()))

# Façades de compatibilité (mêmes clés, même ordre, mêmes valeurs qu'avant) : la source est le registre.
MODELS = platforms.mapping("model")
EXT_KEY = platforms.mapping("ext_key")
LABEL = platforms.mapping("access_label")


# --------------------------------------------------------------------------
# Rôle et périmètre
# --------------------------------------------------------------------------

async def enrich(db: AsyncSession, tenant, user, membership_role: Optional[str]):
    """Ajoute au tenant : user_id, cm_role, group_ids (None = tous), allowed (None = tous).
    Mon tiroir : administrateur de tout. Tiroir d'une autre personne : restreint à ses groupes partagés avec moi
    (`no_access` vrai s'il n'y en a aucun). Équipe de l'Espace client chapote.fr (modules TikTok / YouTube) : son
    administrateur est admin, un autre membre « Peut publier » ; aucun rôle cm explicite (`cm_explicit` faux : le
    droit de l'Espace client s'applique, voir require(explicit_only))."""
    tenant.user_id = user.id
    tenant.cm_role, tenant.group_ids, tenant.allowed = "admin", None, None
    tenant.cm_explicit = False
    if not tenant.org_id:
        if tenant.owner_user_id != user.id:
            await _shared_drawer(db, tenant, user)
        return tenant
    if membership_role != "admin":
        tenant.cm_role = "editor"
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
    « Peut publier », comme un membre limité à des groupes). Aucun partage, ou compte de la personne désactivé (fermé
    et en attente de purge : services/account_deletion.py) : `no_access`, comme un tiroir qui n'existe pas."""
    owner_active = (await db.execute(select(User.is_active).where(User.id == tenant.owner_user_id))).scalar()
    rows = [] if not owner_active else (await db.execute(
        select(CmGroupShare.group_id, CmGroupShare.role, CmGroupShare.keywords)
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
    """need : « edit » (editor ou admin) ou « admin ». `explicit_only` (modules TikTok / YouTube, aussi appelés par
    l'Espace client) : seulement dans un tiroir ; une équipe de l'Espace client garde son droit."""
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
    """Rôle effectif sur un compte : celui de ses groupes partagés (le plus haut), sinon le rôle sur le tiroir."""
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
    """Modules TikTok / YouTube : publier sur ce compte (ou toucher à une de ses publications). Il faut « Peut
    publier » ou Admin sur le compte lui-même (rôle par groupe partagé : « Lecture seule » sur ce groupe, « Peut
    publier » sur un autre ne suffit pas). Un membre d'une équipe de l'Espace client chapote.fr garde le droit de
    l'Espace client (`explicit_only`)."""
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
    groupe qui l'y a connecté. Dans une équipe de l'Espace client chapote.fr : son administrateur, ou la personne qui
    a connecté le compte (tant qu'elle peut le modifier)."""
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
    hors du tiroir de son propriétaire. À appeler AVANT toute autre écriture sur `acc`."""
    if is_new or getattr(acc, "connected_by_user_id", None) is None or owns_account(tenant, platform, acc, user):
        acc.connected_by_user_id = user.id


OWNER_ONLY = "Seul le propriétaire de ce compte (la personne qui l'a connecté) peut faire cela."


def require_owner(tenant, platform: str, acc, user) -> None:
    if not owns_account(tenant, platform, acc, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, OWNER_ONLY)


def can_keywords(tenant, platform: str, account_id: int) -> bool:
    """Modifier les réponses automatiques par mot-clé de ce compte. Accès à tout le tiroir : son rôle (« Peut publier »
    ou admin). Tiroir partagé (limité à des groupes) : le compte est dans un groupe partagé en Admin, ou en « Peut
    publier » avec la permission « mots-clés » (CmGroupShare.keywords)."""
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
    à elle, -N si elle est à la personne N ; une ligne d'une équipe de l'Espace client chapote.fr garde l'identifiant
    de l'équipe."""
    org = getattr(row, "organization_id", None)
    if org:
        return org
    owner = getattr(row, "owner_user_id", None)
    return None if owner is None or owner == user_id else -owner


async def migrated_owner(db: AsyncSession, org_id: int) -> Optional[int]:
    """Personne qui a reçu les données d'une équipe migrée (cm_migrated_teams), sinon None. C'est celle notée au
    moment de la migration : un changement de propriétaire fait ensuite sur chapote.fr (transfer-owner) ne déplace
    pas les comptes, donc ne change pas le tiroir que désigne l'`org_id` de l'équipe."""
    from src.models.cm import CmMigratedTeam
    from src.models.user import Organization
    return (await db.execute(select(func.coalesce(CmMigratedTeam.owner_user_id, Organization.owner_user_id))
                             .select_from(CmMigratedTeam)
                             .join(Organization, Organization.id == CmMigratedTeam.organization_id, isouter=True)
                             .where(CmMigratedTeam.organization_id == org_id))).scalar()


async def org_drawer_owner(db: AsyncSession, org_id: int) -> Optional[int]:
    """Personne dont un `org_id` > 0 désigne le tiroir, pour toujours (anciens clients, cm.json des routines) : celle
    qui a reçu les données d'une équipe migrée, sinon le propriétaire de l'équipe ; None si l'équipe n'existe pas."""
    from src.models.user import Organization
    owner = await migrated_owner(db, org_id)
    if owner is not None:
        return owner
    org = await db.get(Organization, org_id)
    return org.owner_user_id if org is not None else None


async def home_org(db: AsyncSession, user, group_id: Optional[int] = None) -> Optional[int]:
    """Où ranger un compte connecté depuis cm (identifiant de tiroir à passer à `_tenant`) : toujours dans mon
    tiroir ; si la connexion vise un groupe, dans le tiroir du propriétaire de ce groupe (le compte entre dans son
    groupe : c'est lui qui en est propriétaire, et son Drive qui reçoit les vidéos)."""
    if group_id is None:
        return None
    g = await db.get(CmGroup, group_id)
    if g is None:
        return None                            # connect_group répondra « Groupe introuvable »
    return space_of(g, user.id)


async def taken_elsewhere(db: AsyncSession, platform: str, ext_id: Optional[str], tenant, *, username: Optional[str] = None):
    """Compte actif identique dans UN AUTRE espace (ou None)."""
    adapter = platforms.get(platform)   # KeyError (UnknownPlatform) si inconnue, comme MODELS[platform]
    model = adapter.model
    if adapter.match_by_username and username and not ext_id:
        cond = func.lower(model.username) == username.lower()
    elif ext_id:
        cond = getattr(model, adapter.ext_key) == ext_id
    else:
        return None
    rows = (await db.execute(select(model).where(cond, model.revoked_at.is_(None)))).scalars().all()
    return next((r for r in rows if not _same_tenant(r, tenant)), None)


async def _space_label(db: AsyncSession, row, user) -> Optional[str]:
    """Où est déjà le compte, SEULEMENT si l'utilisateur le voit (ses comptes, ceux d'une personne qui lui a partagé un
    groupe qui le contient, ou ceux d'une équipe de l'Espace client chapote.fr dont il est membre) ; sans le mot
    « espace »."""
    from src.models.user import Membership, Organization, User
    if row.owner_user_id is not None:
        if row.owner_user_id == user.id:
            return "vos comptes"
        platform = next((a.name for a in platforms.ALL if isinstance(row, a.model)), None)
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
    label = platforms.get(platform).access_label
    msg = (f"{label} est déjà connecté dans {where} : retrouvez-le sur la page Comptes."
           if where else
           f"{label} est déjà connecté à Chapote par une autre personne. Rapprochez-vous de la personne en "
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


ACCOUNT_MOVED = "account_moved"     # action_error d'une réponse en file annulée par le déplacement du compte


async def move_account(db: AsyncSession, platform: str, acc, dest, by_user_id: int) -> dict:
    """Déplace le compte vers le tiroir `dest` avec son planning À VENIR. L'historique (publications terminées)
    reste chez l'ancien propriétaire ; chiffres et vidéos suivent le compte. Un compte TikTok / YouTube d'une équipe
    de l'Espace client chapote.fr (reprise acceptée par un de ses administrateurs) en sort de même. Ses commentaires
    suivent le compte (boîte de réception, étiquettes : cm_flags.on_account_moved)."""
    from src.services import cm_flags          # cm_flags importe ce module
    old_org, old_owner = acc.organization_id, acc.owner_user_id
    old_drawer = (old_owner, None) if old_owner is not None else (None, old_org)
    acc.organization_id = None
    acc.owner_user_id = dest.owner_user_id
    if hasattr(acc, "connected_by_user_id"):
        acc.connected_by_user_id = by_user_id
    # Groupes de l'ancien espace : le compte en sort.
    await db.execute(delete(CmGroupAccount).where(CmGroupAccount.platform == platform, CmGroupAccount.account_id == acc.id))
    # Réponses / masquages en file (routine) : demandés par l'ancien tiroir, jamais livrés par le nouveau (GET
    # /routine/actions) ; erreur visible sur le commentaire. Un POST .../done tardif de l'ancienne routine reçoit 404.
    of_acc = (CmComment.platform == platform, CmComment.account_id == acc.id)
    if old_drawer != cm_flags.row_drawer(acc):
        # Une par une (peu nombreuses) : « Traité MCP » de l'agent retiré, envoi d'une règle de mot-clé noté en échec
        # (services/cm_inbox.cancel_queued).
        from src.services import cm_inbox
        queued = (await db.execute(select(CmComment).where(
            *of_acc, func.coalesce(cast(CmComment.pending_action, Text), "null") != "null"))).scalars().all()
        for qc in queued:
            await cm_inbox.cancel_queued(db, qc, ACCOUNT_MOVED)
            qc.pending_action = null()
        await db.flush()
    # Commentaires reçus : dans le tiroir du compte, comme le compte ; étiquettes de l'ancien tiroir retirées.
    await db.execute(update(CmComment).where(*of_acc)
                     .values(owner_user_id=acc.owner_user_id, organization_id=acc.organization_id)
                     .execution_options(synchronize_session="fetch"))
    await cm_flags.on_account_moved(db, platform, acc.id, old_drawer, cm_flags.row_drawer(acc))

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
            post.organization_id = None
            post.owner_user_id = dest.owner_user_id
            # Ses objets du magasin comptent dans le tiroir d'arrivée.
            await db.execute(update(CmMediaObject).where(CmMediaObject.post_id == post.id,
                                                         CmMediaObject.deleted_at.is_(None))
                             .values(organization_id=None, owner_user_id=dest.owner_user_id))
        else:
            stored = store.is_stored(post.media_path)
            clone = CmPost(owner_user_id=dest.owner_user_id, user_id=by_user_id, title=post.title, caption=post.caption, file_name=post.file_name,
                           mime_type=post.mime_type, video_size=post.video_size, received_bytes=post.received_bytes,
                           duration_sec=post.duration_sec, media_path=None if stored else _link_or_copy(post.media_path),
                           asset_id=post.asset_id, status=post.status)
            db.add(clone)
            await db.flush()
            if stored:
                async with store.local_file(post.media_path) as local:
                    obj = await store.store_file(db, local, org_id=None, owner_id=dest.owner_user_id, post_id=clone.id,
                                                 role="main", mime=post.mime_type, source="move", user_id=by_user_id)
                clone.media_path = store.stored_path(obj.key)
            for t in targets:
                t.post_id = clone.id
        moved += len(targets)
    await db.commit()
    logger.info("cm : compte %s %s déplacé (équipe %s / personne %s -> personne %s), %s publications à venir",
                platform, acc.id, old_org, old_owner, dest.owner_user_id, moved)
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

    def __init__(self, user_id: int, tenants: list, allowed: set, allowed_disconnected: Optional[set] = None):
        self.tenants = tenants
        self.org_id = None
        self.owner_user_id = user_id
        self.user_id = user_id
        self.role = None
        self.cm_role = "viewer"
        self.cm_explicit = True
        self.group_ids = None
        self.allowed = allowed
        # Comptes déconnectés encore gardés du même périmètre : `allowed` ne liste que les comptes connectés.
        self.allowed_disconnected = allowed_disconnected or set()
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
    """Tous les tiroirs que je vois : le mien, puis celui de chaque personne qui m'a partagé un groupe (accepté)."""
    from src.services.cm_tenant import Tenant
    out = [await enrich(db, Tenant(None, user.id, None), user, None)]
    owners = (await db.execute(select(CmGroup.owner_user_id).join(CmGroupShare, CmGroupShare.group_id == CmGroup.id)
                               .where(CmGroup.organization_id.is_(None), CmGroup.owner_user_id != user.id, _my_shares(user))
                               .distinct().order_by(CmGroup.owner_user_id))).scalars().all()
    for owner in owners:
        t = await enrich(db, Tenant(None, owner, None), user, None)
        if not getattr(t, "no_access", False):
            out.append(t)
    return out


async def _visible(db: AsyncSession, tenant) -> set:
    return (await _visible_split(db, tenant))[0]


async def _visible_split(db: AsyncSession, tenant) -> tuple[set, set]:
    """Comptes visibles du tenant : (connectés, déconnectés encore gardés)."""
    rows, gone = set(), set()
    for a in platforms.ALL:
        platform, model = a.name, a.model
        for rid, revoked in (await db.execute(select(model.id, model.revoked_at).where(tenant.where(model)))).all():
            if account_allowed(tenant, platform, rid):
                (rows if revoked is None else gone).add((platform, rid))
    return rows, gone


async def resolve_scope(db: AsyncSession, user, scope: str) -> MultiTenant:
    """`scope` : « all » (ou vide) | liste de jetons séparés par des virgules, chacun vérifié (404 s'il n'est pas
    visible) : « perso » (mon tiroir), « user:N » ou « -N » (tiroir de la personne N), « org:N » (équipe : traduite en
    son propriétaire, comme un `org_id`), suivis ou non de « /group:G » ; « group:G » (tiroir du groupe) ;
    « acc:tiktok:7 » (le compte, où qu'il soit visible)."""
    tenants = await _all_tenants(db, user)
    by_key = {t.space_id: t for t in tenants}
    split = {t.key: await _visible_split(db, t) for t in tenants}
    visible = {k: v[0] for k, v in split.items()}
    picked, allowed, gone = {}, set(), set()
    tokens = [x.strip() for x in (scope or "").split(",") if x.strip()]
    if not tokens or tokens == ["all"]:
        for t in tenants:
            picked[t.key] = t
            allowed |= visible[t.key]
            gone |= split[t.key][1]
        return MultiTenant(user.id, list(picked.values()), allowed, gone)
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
                    if p not in platforms.NAMES:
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
        items, items_gone = visible[t.key], split[t.key][1]
        if group_id is not None:
            g = await db.get(CmGroup, group_id)
            if g is None or not _same_tenant(g, t):
                raise HTTPException(status.HTTP_404_NOT_FOUND, f"Groupe introuvable : « {tok} ».")
            members = await _group_accounts(db, group_id)
            items, items_gone = items & members, items_gone & members
            if not items and not group_allowed(t, group_id):
                raise HTTPException(status.HTTP_404_NOT_FOUND, f"Groupe introuvable : « {tok} ».")
        if acc is not None:
            if acc not in items:
                raise HTTPException(status.HTTP_404_NOT_FOUND, f"Compte introuvable : « {tok} ».")
            items, items_gone = {acc}, set()
        picked[t.key] = t
        allowed |= items
        gone |= items_gone
    return MultiTenant(user.id, list(picked.values()), allowed, gone)


async def _space_of_org(db: AsyncSession, user, org_id: int):
    """Jeton « org:N » : le tiroir que désigne l'équipe (org_drawer_owner), comme un `org_id` > 0."""
    if org_id <= 0:
        return None if -org_id == user.id else org_id
    owner = await org_drawer_owner(db, org_id)
    if owner is None:
        return org_id                       # inconnue : introuvable plus loin
    return None if owner == user.id else -owner


async def _group_accounts(db: AsyncSession, group_id: int) -> set:
    return {(p, a) for p, a in (await db.execute(select(CmGroupAccount.platform, CmGroupAccount.account_id)
                                                 .where(CmGroupAccount.group_id == group_id))).all()}


async def connect_group(db: AsyncSession, tenant, group_id: Optional[int], *, explicit_only: bool = False) -> Optional[int]:
    """Qui peut connecter un compte dans ce tiroir : son administrateur ; ou l'admin d'un groupe partagé, si le compte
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
    """Connexion visant un groupe, compte déjà présent dans le tiroir : un admin de groupe ne reprend pas un compte
    qu'il ne voit pas (il n'est pas dans ses groupes). À appeler avant de toucher au compte."""
    if group_id is not None and acc is not None and getattr(tenant, "cm_role", "admin") != "admin" \
            and not account_allowed(tenant, platform, acc.id):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"{platforms.get(platform).access_label} est déjà connecté par le propriétaire : demandez-lui de l'ajouter au groupe.")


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
    from src.services.cm_tenant import tenant_of
    return await tenant_of(db, user, g)


def role_for_group(tenant, group_id: int) -> str:
    """Rôle sur un groupe : dans un tiroir partagé, celui du partage de ce groupe (aucun : Lecture seule) ; sans limite
    (mon tiroir), le rôle sur le tiroir."""
    shared = getattr(tenant, "group_roles", {}).get(group_id)
    base = getattr(tenant, "cm_role", "viewer")
    if getattr(tenant, "allowed", None) is None:
        return _top(base, shared) if shared else base
    return shared or "viewer"
