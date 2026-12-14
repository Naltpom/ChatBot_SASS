"""cm.chapote.fr — import des exports TikTok Studio (services/cm_exports.py).

  POST /api/cm/accounts/tiktok/{id}/export       fichiers (.zip de TikTok Studio, .xlsx ou .csv), multipart `files`
  GET  /api/cm/stats/funnel?days=30              vues → visites du profil → abonnés, des jours importés

L'import remplit les chiffres que l'API TikTok ne donne pas encore (abonnés, vues, vidéos) ; un relevé de l'API les
remplace ensuite. Mêmes droits que « Actualiser les chiffres » (rôle « modifier » sur le compte).
"""
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.time import utcnow
from src.models.user import User
from src.services.cm_account_stats import _latest_stats
from src.services.cm_tenant import tenant as _tenant
from src.services import cm_access
from src.services import cm_exports
from src.services import cm_service as cm
from src.services.cm_launch import gate as cm_launch_gate
from src.services.rate_limit import RateLimiter
from src.services.cm_deps import capture_account_scope, get_cm_user, tenant_index

router = APIRouter(prefix="/api/cm", tags=["cm"], dependencies=[Depends(cm_launch_gate), Depends(capture_account_scope)])

import_limiter = RateLimiter("rl:cmexport:", 30, 3600)


# Littéral « tiktok » gardé (contrat du registre, routers/cm_exports:30) : import des exports TikTok Studio seulement.
@router.post("/accounts/tiktok/{account_id}/export")
async def import_export(account_id: int, files: list[UploadFile] = File(...), org_id: Optional[int] = Query(None),
                        db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    acc = await cm.get_account(db, tenant, "tiktok", account_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, "tiktok", acc.id, "edit")
    if not await import_limiter.check(f"{acc.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop d'imports pour ce compte : réessayez dans une heure.")
    if len(files) > cm_exports.MAX_FILES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{cm_exports.MAX_FILES} fichiers au plus à la fois.")
    data = []
    for f in files:
        body = await f.read(cm_exports.MAX_FILE_BYTES + 1)
        data.append((f.filename or "export", body))
    try:
        summary = await cm_exports.import_files(db, "tiktok", acc.id, data)
    except cm_exports.ExportError as e:
        await db.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    return {**summary, "account": cm.account_view("tiktok", acc, *await _latest_stats(db, "tiktok", acc.id, 7))}


@router.get("/stats/funnel")
async def funnel(org_id: Optional[int] = Query(None), group_id: Optional[int] = Query(None),
                 days: int = Query(30, ge=7, le=365),
                 db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Entonnoir des comptes TikTok du périmètre, sur les jours importés de la période."""
    tenant = await _tenant(db, user, org_id)
    accounts, names = await tenant_index(db, tenant, group_id)
    since = utcnow().date() - timedelta(days=days - 1)
    out = await cm_exports.funnel(db, [(p, a.id) for p, a in accounts], since)
    for a in out["accounts"]:
        a["name"] = names.get(("tiktok", a["id"]))
    return {"days": days, **out}
