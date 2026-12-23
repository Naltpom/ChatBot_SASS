from typing import Optional

from fastapi import Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.models.user import User
from src.cm.apps.content.widgets import service
from src.cm.core.deps import cm_router, get_cm_user, tenant_index
from src.cm.core.tenant import tenant as _tenant

router = cm_router()


@router.get("/widgets")
async def widgets(org_id: Optional[int] = Query(None), group_id: Optional[int] = Query(None),
                  accounts: Optional[str] = Query(None, max_length=2000),
                  db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Ce qu'affichent les widgets de l'app : `accounts` (« plateforme:id,… ») restreint aux comptes choisis pour un
    widget, pris dans le périmètre demandé ; un compte hors du périmètre est ignoré."""
    tenant = await _tenant(db, user, org_id)
    found, names = await tenant_index(db, tenant, group_id)
    return await service.data(db, tenant, found, names, service.parse_keys(accounts))
