"""Suivi d'audience de cm.chapote.fr pour la routine du matin (services/cm_analytics.py, docs/ANALYTICS.md).

`GET /api/cm/admin/analytics?jours=1` (1 à 28, défaut 1) : PostHog, Clarity, vitesse (CrUX + PageSpeed) et
Search Console réunis en un JSON ; chaque source est indépendante (`{"indisponible": "<raison>"}` si elle manque
ou échoue). Résultat gardé 10 min.

Accès : un admin de cm connecté (même règle que les autres routes /api/cm/admin : `memberships.require_admin("cm")`,
second facteur en production), ou la routine Claude avec `Authorization: Bearer <CM_SERVICE_TOKEN>` quand le compte
du jeton (CM_SERVICE_USER_EMAIL) est superadmin ou admin de cm, comme les tickets /api/cm/routine/user-stories.
Un Bearer présent est toujours lu comme le jeton de service (jamais de repli sur le cookie).
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.security import get_current_user
from src.models.user import User
from src.routers import cm as cm_router
from src.services import cm_analytics, memberships

router = APIRouter(prefix="/api/cm/admin", tags=["cm-admin"])


async def require_lecteur_analytics(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    """Jeton de service (compte de service ou admin de cm), ou session d'un admin de cm."""
    given = cm_router._bearer(request)
    if given is not None:
        user = await cm_router._service_user(db, given)
        # Comme les tickets de la routine (routers/cm.py, get_routine_superadmin) : admin de cm, ou le compte de service.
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
async def analytics(response: Response, jours: int = Query(1, ge=1, le=cm_analytics.JOURS_MAX),
                    user: User = Depends(require_lecteur_analytics)):
    response.headers["Cache-Control"] = "no-store"
    return await cm_analytics.analytics(jours)
