"""Dépendances FastAPI communes aux routeurs de cm : personne appelante (session, jeton de service, pont du MCP
utilisateur), périmètre demandé (`account`, `scope`, plateformes que le client sait afficher) et comptes d'un tenant
restreints à un groupe."""
import hmac
import logging
from contextvars import ContextVar
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import get_current_user
from src.models.cm import CmGroup, CmGroupAccount
from src.models.cm_mobile import CmUserIdentity
from src.models.user import User
from src.services import cm_clients, cm_user_mcp_bridge, memberships
from src.cm import platforms
from src.cm.core import access as cm_access
from src.cm.core import identity as cm_identity
from src.services import cm_service as cm
from src.cm.core.launch import gate as cm_launch_gate
from src.cm.core.tenant import Tenant

logger = logging.getLogger(__name__)


def bearer(request: Request) -> Optional[str]:
    auth = request.headers.get("authorization") or ""
    return auth[7:].strip() if auth[:7].lower() == "bearer " else None


async def service_user(db: AsyncSession, given: str) -> User:
    token, email = settings.CM_SERVICE_TOKEN, settings.CM_SERVICE_USER_EMAIL
    if not token or not email:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Jeton de service cm non configuré")
    if not given or not hmac.compare_digest(given.encode(), token.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Jeton invalide")
    user = (await db.execute(
        select(User).where(func.lower(User.email) == email.strip().lower())
    )).scalar_one_or_none()
    if user is None or not user.is_active:
        logger.error("cm : utilisateur du jeton de service introuvable ou inactif")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Jeton de service cm mal configuré")
    return user


# Périmètre « un seul compte » (?account=tiktok:12) : lu une fois pour toutes les routes et appliqué
# au même endroit que le filtre de groupe (tenant_index, et _scoped de cm/apps/espace/accounts/router.py).
ACCOUNT_SCOPE: ContextVar[Optional[tuple]] = ContextVar("cm_account_scope", default=None)


async def capture_clients(request: Request) -> None:
    """Plateformes que le client sait afficher (services/cm_clients.py), pour les routeurs qui ne lisent ni `account`
    ni `scope`. Asynchrone : la valeur posée doit rester visible de la route."""
    cm_clients.capture(request.headers, service=bearer(request) is not None)


async def capture_account_scope(request: Request, account: Optional[str] = Query(None, max_length=40),
                                scope_: Optional[str] = Query(None, alias="scope", max_length=2000)):
    """`account` : un seul compte (dans l'espace demandé). `scope` : périmètre combiné multi-espaces en lecture
    (services/cm_access.resolve_scope), utilisé quand org_id est absent. Plateformes que le client sait afficher :
    services/cm_clients.py."""
    await capture_clients(request)
    cm_access.SCOPE.set(scope_.strip() if scope_ and scope_.strip() else None)
    scope = None
    if account:
        platform, _, raw = account.partition(":")
        if platform not in platforms.NAMES or not raw.isdigit():
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Compte invalide.")
        scope = (platform, int(raw))
    ACCOUNT_SCOPE.set(scope)


def only_account(accounts):
    scope = ACCOUNT_SCOPE.get()
    if scope is None:
        return accounts
    kept = [(p, a) for p, a in accounts if (p, a.id) == scope]
    if not kept:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable")
    return kept


async def get_cm_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    bridged = cm_user_mcp_bridge.PRINCIPAL.get()
    if bridged is not None:
        user = await cm_user_mcp_bridge.principal_user(db, bridged)
    else:
        given = bearer(request)
        if given is not None:
            return await service_user(db, given)
        user = await get_current_user(request, db)
    if cm_identity.blocked_until(await db.get(CmUserIdentity, user.id)) is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "age_blocked")
    return user


async def get_cm_actor(request: Request, db: AsyncSession = Depends(get_db)) -> tuple[User, bool]:
    """(personne, jeton de service ?) : comme get_cm_user, et dit si l'appel vient d'une routine (Bearer). Sert aux
    routes qui notent l'origine d'une écriture (étiquettes des commentaires : source « ai » avec un Bearer). La personne
    du pont n'est jamais le jeton de service."""
    service = cm_user_mcp_bridge.PRINCIPAL.get() is None and bearer(request) is not None
    return await get_cm_user(request, db), service


async def get_routine_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    given = bearer(request)
    if given is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Jeton de service requis")
    return await service_user(db, given)


async def get_cm_admin_or_service(request: Request, db: AsyncSession = Depends(get_db)) -> tuple[User, bool]:
    """(personne, jeton de service ?) : session d'admin de cm (2FA comprise) ou jeton de service d'un compte admin ;
    un Bearer présent n'a jamais de repli sur le cookie."""
    given = bearer(request)
    if given is not None:
        user = await service_user(db, given)
        if not (user.is_superadmin or await memberships.is_admin_db(db, user, "cm")):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux administrateurs")
        return user, True
    user = await get_current_user(request, db)
    if not await memberships.is_admin_db(db, user, "cm"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux administrateurs")
    await memberships.enforce_admin_2fa(request, db, user)
    return user, False


async def get_cm_admin_user(who: tuple[User, bool] = Depends(get_cm_admin_or_service)) -> User:
    return who[0]


async def get_group(db: AsyncSession, tenant: Tenant, group_id: int, *, lock: bool = False) -> CmGroup:
    stmt = select(CmGroup).where(CmGroup.id == group_id, tenant.where(CmGroup))
    if lock:
        stmt = stmt.with_for_update()
    group = (await db.execute(stmt)).scalar_one_or_none()
    if group is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Groupe introuvable")
    return group


async def in_group(db: AsyncSession, tenant: Tenant, group_id: int, accounts):
    """Comptes de ce groupe parmi `accounts` ; un groupe du tiroir qui ne m'est pas partagé est introuvable (comme
    GET /groups, qui ne le montre pas)."""
    group = await get_group(db, tenant, group_id)
    subs = tenant.tenants if getattr(tenant, "multi", False) else [tenant]
    if not any(cm_access._same_tenant(group, t) and cm_access.group_allowed(t, group.id) for t in subs):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Groupe introuvable")
    members = set((await db.execute(
        select(CmGroupAccount.platform, CmGroupAccount.account_id).where(CmGroupAccount.group_id == group_id)
    )).all())
    return [(p, a) for p, a in accounts if (p, a.id) in members]


async def tenant_index(db: AsyncSession, tenant: Tenant, group_id: Optional[int] = None):
    """(comptes du périmètre, noms de TOUS les comptes du tenant), plateformes que le client sait afficher."""
    accounts = cm_clients.accounts(await cm.tenant_accounts(db, tenant))
    names = {(p, a.id): cm.account_name(p, a) for p, a in accounts}
    if group_id is not None:
        accounts = await in_group(db, tenant, group_id, accounts)
    return only_account(accounts), names


def cm_router() -> APIRouter:
    """Routeur d'une partie de l'API cm : préfixe /api/cm, accès à cm ouvert et périmètre de compte lu."""
    return APIRouter(prefix="/api/cm", tags=["cm"],
                     dependencies=[Depends(cm_launch_gate), Depends(capture_account_scope)])
