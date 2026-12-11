"""Dépendances d'accès de cm : jeton de service (routine) et administrateurs de cm."""
import hmac
import logging
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import get_current_user
from src.models.user import User
from src.services import memberships

logger = logging.getLogger(__name__)


def _bearer(request: Request) -> Optional[str]:
    auth = request.headers.get("authorization") or ""
    return auth[7:].strip() if auth[:7].lower() == "bearer " else None


async def _service_user(db: AsyncSession, given: str) -> User:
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


async def get_cm_admin_or_service(request: Request, db: AsyncSession = Depends(get_db)) -> tuple[User, bool]:
    """(personne, jeton de service ?) : session d'admin de cm (2FA comprise) ou jeton de service d'un compte admin ;
    un Bearer présent n'a jamais de repli sur le cookie."""
    given = _bearer(request)
    if given is not None:
        user = await _service_user(db, given)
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
