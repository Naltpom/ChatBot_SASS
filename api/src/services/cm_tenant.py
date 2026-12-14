"""Tiroir (tenant) d'une requête cm et de l'Espace client chapote.fr : résolution de `org_id`, accès à une ligne."""
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import get_membership
from src.models.user import User


class Tenant:
    def __init__(self, org_id: Optional[int], owner_user_id: Optional[int], role: Optional[str]):
        self.org_id = org_id
        self.owner_user_id = owner_user_id
        self.role = role   # rôle dans l'org (None = tiroir d'une personne)
        # Droits cm (services/cm_access.enrich) : admin | editor | viewer, périmètre de comptes.
        self.user_id: Optional[int] = owner_user_id
        self.cm_role = "admin"
        self.group_ids: Optional[list[int]] = None
        self.allowed: Optional[set] = None

    @property
    def key(self) -> str:
        return f"org:{self.org_id}" if self.org_id else f"user:{self.owner_user_id}"

    @property
    def space_id(self) -> Optional[int]:
        """Identifiant de tiroir tel que l'API l'émet pour la personne qui lit (`org_id` des réponses) : null pour
        son propre tiroir, -N pour le tiroir de la personne N (partagé avec elle). Une équipe de l'Espace client
        chapote.fr (`teams=True`) garde son identifiant."""
        if self.org_id:
            return self.org_id
        if self.owner_user_id is None or self.owner_user_id == self.user_id:
            return None
        return -self.owner_user_id

    def where(self, model):
        if self.org_id:
            return model.organization_id == self.org_id
        return model.owner_user_id == self.owner_user_id


NOT_FOUND_SPACE = "Comptes introuvables"


async def drawer(db: AsyncSession, user: User, owner_id: int) -> Tenant:
    """Tiroir de la personne `owner_id` vu par `user` : le sien (administrateur de tout), ou celui d'une autre
    personne, restreint aux groupes qu'elle lui a partagés (services/cm_access.enrich). Aucun partage : 404."""
    from src.services import cm_access
    if owner_id == user.id:
        return await cm_access.enrich(db, Tenant(None, user.id, None), user, None)
    t = await cm_access.enrich(db, Tenant(None, owner_id, None), user, None)
    if getattr(t, "no_access", False):
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND_SPACE)
    return t


async def team_drawer(db: AsyncSession, user: User, org_id: int, owner_id: int) -> Tenant:
    """Espace client chapote.fr (`teams=True`), équipe migrée : le tiroir de son propriétaire. Un membre de l'équipe
    y voit les comptes des groupes qu'on lui a partagés ; sans aucun groupe, une liste vide (il reste membre de
    l'équipe pour ses chatbots), sans droit d'y connecter ni d'y publier. Qui n'est pas membre : 404."""
    from src.services import cm_access
    if owner_id == user.id:
        return await cm_access.enrich(db, Tenant(None, user.id, None), user, None)
    t = await cm_access.enrich(db, Tenant(None, owner_id, None), user, None)
    if getattr(t, "no_access", False) and await get_membership(org_id, user, db) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation introuvable")
    return t


async def team_tenant(db: AsyncSession, user: User, org_id: int) -> Tenant:
    """Équipe de l'Espace client chapote.fr (`teams=True`) : il faut en être membre (Membership), sinon 404."""
    from src.services import cm_access
    membership = await get_membership(org_id, user, db)
    if membership is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation introuvable")
    return await cm_access.enrich(db, Tenant(org_id, None, membership.role), user, membership.role)


async def tenant(db: AsyncSession, user: User, org_id: Optional[int], *, teams: bool = False) -> Tenant:
    """Tiroir demandé par `org_id` (null = le mien ; -N = celui de la personne N, partagé avec moi).

    Un `org_id` > 0 (anciens clients, cm.json des routines) désigne une équipe : il est toujours traduit en le tiroir
    de son propriétaire (cm_access.org_drawer_owner : pour une équipe migrée, la personne qui a reçu ses données) ;
    moi : mon tiroir ; une autre personne : son tiroir, si elle m'a partagé des groupes ; sinon 404. `teams=True` :
    modules TikTok et YouTube de l'Espace client chapote.fr, qui gardent leurs équipes (Membership), sauf une équipe
    migrée : ses comptes sont dans le tiroir de son propriétaire, lu à sa place (team_drawer)."""
    from src.services import cm_access
    if org_id is None:
        scope = cm_access.SCOPE.get()
        if scope is not None:                 # lecture sur un périmètre combiné (?scope=, routes cm)
            cm_access.SCOPE.set(None)         # résolu une fois ; les appels internes gardent leur espace
            try:
                return await cm_access.resolve_scope(db, user, scope)
            finally:
                cm_access.SCOPE.set(scope)
        return await cm_access.enrich(db, Tenant(None, user.id, None), user, None)
    if org_id < 0:                            # jamais envoyé par chapote.fr : même sens partout
        return await drawer(db, user, -org_id)
    if teams:
        migrated = await cm_access.migrated_owner(db, org_id)
        if migrated is not None:
            return await team_drawer(db, user, org_id, migrated)
        return await team_tenant(db, user, org_id)
    owner_id = await cm_access.org_drawer_owner(db, org_id)
    if owner_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation introuvable")
    return await drawer(db, user, owner_id)


async def tenant_of(db: AsyncSession, user: User, row) -> Optional[Tenant]:
    """Tenant d'une ligne (compte, publication, groupe…) si l'utilisateur y a accès, sinon None : mon tiroir pour mes
    lignes ; le tiroir d'une autre personne (restreint aux groupes qu'elle m'a partagés) pour les siennes ; l'équipe
    (Membership) pour une ligne d'une équipe de l'Espace client chapote.fr (comptes et publications TikTok / YouTube :
    aucune donnée cm n'est plus rangée dans une équipe)."""
    from src.services import cm_access
    if row.owner_user_id is not None:
        if row.owner_user_id == user.id:
            return await cm_access.enrich(db, Tenant(None, user.id, None), user, None)
        t = await cm_access.enrich(db, Tenant(None, row.owner_user_id, None), user, None)
        return None if getattr(t, "no_access", False) else t
    membership = await get_membership(row.organization_id, user, db)
    if not membership:
        return None
    return await cm_access.enrich(db, Tenant(row.organization_id, None, membership.role), user, membership.role)


def _same(row, tenant: Tenant) -> bool:
    if tenant.org_id:
        return row.organization_id == tenant.org_id
    return row.owner_user_id == tenant.owner_user_id


async def _tenant_for_row(db: AsyncSession, user: User, row) -> Optional[Tenant]:
    return await tenant_of(db, user, row)
