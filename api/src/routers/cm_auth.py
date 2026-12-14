"""Dépendances d'accès de cm : jeton de service (routine) et administrateurs de cm."""
import logging

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.security import get_current_user
from src.models.user import User
from src.services import memberships
from src.services.cm_deps import bearer, service_user

logger = logging.getLogger(__name__)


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
