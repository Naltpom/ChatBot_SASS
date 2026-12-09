"""Administration du stockage des médias de cm (cm.chapote.fr/admin), mêmes droits que routers/cm_admin.py
(`require_cm_admin` : admins de cm, second facteur en production). Règles : services/cm_media_admin.py ;
contrat : docs/STOCKAGE_MEDIAS.md « Administration ».

- `GET /api/cm/admin/storage` : état global.
- `PUT /api/cm/admin/storage/default-quota {quota_bytes}` : quota par défaut (null ou 0 = sans limite).
- `GET /api/cm/admin/storage/quota-impact?quota_bytes=[&user_id=]` : tiroirs au-delà de ce quota et octets en trop
  (quota par défaut, ou exception d'une personne).
- `GET /api/cm/admin/storage/quotas[?q=&offset=]` : exceptions par personne (50 par page) ;
  `PUT /api/cm/admin/storage/quotas/{user_id} {quota_bytes, note}` (0 = sans limite) ;
  `DELETE /api/cm/admin/storage/quotas/{user_id}` (retour au défaut).
- `GET /api/cm/admin/storage/series[?days=|start=&end=][&user_id=]` : journal par jour de Paris (90 jours par défaut).
- `GET /api/cm/admin/storage/monthly[?months=&user_id=]` : dépôts par mois et par type de média.
"""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.models.user import User
from src.services import cm_media_admin, memberships

router = APIRouter(prefix="/api/cm/admin/storage", tags=["cm-admin"])

require_cm_admin = memberships.require_admin("cm")

MAX_QUOTA_BYTES = 100 * 1024 ** 4


class DefaultQuotaIn(BaseModel):
    quota_bytes: Optional[int] = Field(None, ge=0, le=MAX_QUOTA_BYTES)


class UserQuotaIn(BaseModel):
    quota_bytes: int = Field(ge=0, le=MAX_QUOTA_BYTES)
    note: Optional[str] = Field(None, max_length=300)


@router.get("")
async def storage_overview(db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    return await cm_media_admin.overview(db)


@router.put("/default-quota")
async def storage_default_quota(body: DefaultQuotaIn, db: AsyncSession = Depends(get_db),
                                user: User = Depends(require_cm_admin)):
    return await cm_media_admin.set_default_quota(db, body.quota_bytes, user)


@router.get("/quota-impact")
async def storage_quota_impact(quota_bytes: int = Query(ge=0, le=MAX_QUOTA_BYTES),
                               user_id: Optional[int] = Query(None, ge=1),
                               db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    return await cm_media_admin.quota_impact(db, quota_bytes, user_id)


@router.get("/quotas")
async def storage_quotas(q: Optional[str] = Query(None, max_length=100), offset: int = Query(0, ge=0, le=100_000),
                         db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    return await cm_media_admin.list_quotas(db, q, offset)


@router.put("/quotas/{user_id}")
async def storage_set_quota(user_id: int, body: UserQuotaIn, db: AsyncSession = Depends(get_db),
                            user: User = Depends(require_cm_admin)):
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable.")
    return await cm_media_admin.set_user_quota(db, target, body.quota_bytes, body.note, user)


@router.delete("/quotas/{user_id}")
async def storage_delete_quota(user_id: int, db: AsyncSession = Depends(get_db),
                               user: User = Depends(require_cm_admin)):
    if not await cm_media_admin.delete_user_quota(db, user_id, user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucune exception de quota pour ce compte.")
    return {"deleted": True}


@router.get("/series")
async def storage_series(days: Optional[int] = Query(None, ge=1, le=cm_media_admin.SERIES_MAX_DAYS),
                         start: Optional[date] = None, end: Optional[date] = None,
                         user_id: Optional[int] = Query(None, ge=1),
                         db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    try:
        first, last = cm_media_admin.period(days, start, end)
    except cm_media_admin.PeriodError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    return await cm_media_admin.series(db, first, last, user_id)


@router.get("/monthly")
async def storage_monthly(months: int = Query(cm_media_admin.MONTHLY_DEFAULT, ge=1, le=cm_media_admin.MONTHLY_MAX),
                          user_id: Optional[int] = Query(None, ge=1),
                          db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    return await cm_media_admin.monthly(db, months, user_id)
