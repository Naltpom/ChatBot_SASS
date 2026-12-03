"""Suivi d'audience de cm.chapote.fr pour la routine du matin (services/cm_analytics.py, docs/ANALYTICS.md).

`GET /api/cm/admin/analytics?jours=1` (1 à 28, défaut 1) : PostHog, Clarity, vitesse (CrUX + PageSpeed) et
Search Console réunis en un JSON ; chaque source est indépendante (`{"indisponible": "<raison>"}` si elle manque
ou échoue). Résultat gardé 10 min.

Accès : un superadmin connecté (même règle que les autres routes /api/cm/admin : `require_superadmin`, second
facteur en production), ou la routine Claude avec `Authorization: Bearer <CM_SERVICE_TOKEN>` quand le compte du
jeton (CM_SERVICE_USER_EMAIL) est superadmin, comme les tickets /api/cm/routine/user-stories (routers/cm.py).
Un Bearer présent est toujours lu comme le jeton de service (jamais de repli sur le cookie).
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.security import get_current_user, require_superadmin
from src.models.user import User
from src.routers import cm as cm_router
from src.services import cm_analytics

router = APIRouter(prefix="/api/cm/admin", tags=["cm-admin"])


async def require_lecteur_analytics(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    """Jeton de service d'un compte superadmin, ou session d'un superadmin."""
    given = cm_router._bearer(request)
    if given is not None:
        user = await cm_router._service_user(db, given)
        if not user.is_superadmin:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux administrateurs")
        return user
    user = await get_current_user(request, db)
    return await require_superadmin(request, user, db)


@router.get("/analytics")
async def analytics(response: Response, jours: int = Query(1, ge=1, le=cm_analytics.JOURS_MAX),
                    user: User = Depends(require_lecteur_analytics)):
    response.headers["Cache-Control"] = "no-store"
    return await cm_analytics.analytics(jours)
