from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.security import get_current_user
from src.models.user import User
from src.services import memberships
from src.cm.core import deps as cm_deps
from src.cm.apps.admin.analytics import service as cm_analytics

router = APIRouter(prefix="/api/cm/admin", tags=["cm-admin"])


async def require_lecteur_analytics(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    """Jeton de service (compte de service ou admin de cm), ou session d'un admin de cm."""
    given = cm_deps.bearer(request)
    if given is not None:
        user = await cm_deps.service_user(db, given)
        # Comme les tickets de la routine (routers/cm_routine_stories.py, get_routine_superadmin) : admin de cm, ou le compte de service.
        if not (user.is_superadmin or await memberships.is_admin_db(db, user, "cm")):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux administrateurs")
        return user
    # Session : admin de cm (adhésions par app, services/memberships.py), second facteur compris — comme /api/cm/admin.
    user = await get_current_user(request, db)
    if not await memberships.is_admin_db(db, user, "cm"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux administrateurs")
    await memberships.enforce_admin_2fa(request, db, user)
    return user


@router.get("/analytics")
async def analytics(response: Response, jours: int = Query(1, ge=1, le=cm_analytics.MAX_DAYS),
                    user: User = Depends(require_lecteur_analytics)):
    response.headers["Cache-Control"] = "no-store"
    return await cm_analytics.analytics(jours)
